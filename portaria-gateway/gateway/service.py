import asyncio
from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
from typing import Any
import uuid
from zoneinfo import ZoneInfo

import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict

from gateway.parser import (
    parse_hikvision_json_payload,
    parse_hikvision_xml_or_isup_frame,
)

logger = logging.getLogger(__name__)


class GatewaySettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env", "../.env.example"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    SCHOOL_TIMEZONE: str = "America/Sao_Paulo"
    BACKEND_API_URL: str = "http://backend:8000"
    PORTARIA_DEVICE_CODE: str = "portaria-principal-01"
    PORTARIA_DEVICE_TOKEN: str = "ces-device-token-portaria-01"
    HIKVISION_DEVICE_SERIAL: str = "DS-K1T804BEF"

    # Coleta ativa opcional via ISAPI na LAN/VPN (drena buffer offline de até 100.000 eventos)
    HIKVISION_ISAPI_ENABLED: bool = False
    HIKVISION_ISAPI_HOST: str = ""  # Ex: http://192.168.1.64
    HIKVISION_ISAPI_USER: str = "admin"
    HIKVISION_ISAPI_PASSWORD: str = ""
    HIKVISION_POLL_INTERVAL_SECONDS: int = 20

    # Listener TCP opcional para frames ISUP / EHome 5.0 (desativado se 0)
    HIKVISION_ISUP_TCP_PORT: int = 0

    GATEWAY_BUFFER_FILE: str = "/tmp/portaria_gateway_buffer.json"
    GATEWAY_CHECKPOINT_FILE: str = "/tmp/portaria_gateway_checkpoint.json"


class GatewayForwarder:
    """
    Encaminha leituras normalizadas do Hikvision DS-K1T804BEF para `/api/v1/ingest/events`
    no backend FastAPI, mantendo buffer local de contingência caso a API esteja indisponível.
    """

    def __init__(
        self,
        settings: GatewaySettings,
        backend_transport: httpx.AsyncBaseTransport | None = None,
        hikvision_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.backend_transport = backend_transport
        self.hikvision_transport = hikvision_transport
        self.buffer_path = Path(settings.GATEWAY_BUFFER_FILE)
        self.checkpoint_path = Path(settings.GATEWAY_CHECKPOINT_FILE)
        self._lock = asyncio.Lock()
        self.total_forwarded = 0
        self.last_forward_at: str | None = None

    def _load_buffer(self) -> list[dict[str, Any]]:
        if not self.buffer_path.exists():
            return []
        try:
            return json.loads(self.buffer_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []

    def _save_buffer(self, items: list[dict[str, Any]]) -> None:
        if not items:
            self.buffer_path.unlink(missing_ok=True)
            return
        tmp = self.buffer_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.buffer_path)

    async def forward_events(self, events: list[dict[str, Any]]) -> dict[str, Any]:
        if not events:
            return {"accepted": 0, "forwarded": 0, "buffered": len(self._load_buffer())}

        async with self._lock:
            pending = self._load_buffer()
            combined = pending + events

            url = f"{self.settings.BACKEND_API_URL.rstrip('/')}/api/v1/ingest/events"
            headers = {
                "X-Device-Token": self.settings.PORTARIA_DEVICE_TOKEN,
                "X-Device-Code": self.settings.PORTARIA_DEVICE_CODE,
                "Content-Type": "application/json",
            }

            try:
                async with httpx.AsyncClient(
                    timeout=10.0, transport=self.backend_transport
                ) as client:
                    resp = await client.post(
                        url,
                        headers=headers,
                        json={
                            "device_code": self.settings.PORTARIA_DEVICE_CODE,
                            "events": combined,
                        },
                    )
                    resp.raise_for_status()
                    backend_data = resp.json()

                self._save_buffer([])
                self.total_forwarded += len(combined)
                self.last_forward_at = datetime.now(
                    ZoneInfo(self.settings.SCHOOL_TIMEZONE)
                ).isoformat()
                return {
                    "accepted": len(events),
                    "forwarded": len(combined),
                    "buffered": 0,
                    "backend_response": backend_data,
                }
            except httpx.HTTPError as exc:
                logger.warning("Backend indisponível no portaria-gateway (%s). Bufferizando %s eventos.", exc, len(combined))
                for ev in combined:
                    ev["is_offline_sync"] = True
                self._save_buffer(combined)
                return {
                    "accepted": len(events),
                    "forwarded": 0,
                    "buffered": len(combined),
                    "error": str(exc),
                }

    def _load_checkpoint_time(self) -> str:
        tz = ZoneInfo(self.settings.SCHOOL_TIMEZONE)
        if self.checkpoint_path.exists():
            try:
                data = json.loads(self.checkpoint_path.read_text(encoding="utf-8"))
                if data.get("last_time"):
                    return str(data["last_time"])
            except json.JSONDecodeError:
                pass
        return (datetime.now(tz) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%S%z")

    def _save_checkpoint_time(self, iso_time: str) -> None:
        self.checkpoint_path.write_text(
            json.dumps({"last_time": iso_time}, indent=2), encoding="utf-8"
        )

    async def pull_from_hikvision_isapi(self) -> dict[str, Any]:
        """
        Drena de forma paginada o buffer interno (até ~100.000 eventos) do Hikvision
        DS-K1T804BEF via ISAPI (`/ISAPI/AccessControl/AcsEvent?format=json`) com Digest Auth.
        """
        if not self.settings.HIKVISION_ISAPI_HOST:
            return {"pulled": 0, "detail": "HIKVISION_ISAPI_HOST não configurado."}

        tz = ZoneInfo(self.settings.SCHOOL_TIMEZONE)
        start_time = self._load_checkpoint_time()
        # Formato ISO com dois-pontos no offset exigido pelo ISAPI Hikvision
        now_dt = datetime.now(tz)
        end_time = now_dt.isoformat(timespec="seconds")
        if len(start_time) >= 22 and start_time[-5] in ("+", "-") and ":" not in start_time[-5:]:
            start_time = f"{start_time[:-2]}:{start_time[-2:]}"

        url = f"{self.settings.HIKVISION_ISAPI_HOST.rstrip('/')}/ISAPI/AccessControl/AcsEvent?format=json"
        auth = httpx.DigestAuth(
            self.settings.HIKVISION_ISAPI_USER,
            self.settings.HIKVISION_ISAPI_PASSWORD,
        )

        search_id = str(uuid.uuid4())
        position = 0
        max_batch = 30
        collected: list[dict[str, Any]] = []

        async with httpx.AsyncClient(
            timeout=12.0, auth=auth, transport=self.hikvision_transport
        ) as client:
            while True:
                query_body = {
                    "AcsEventCond": {
                        "searchID": search_id,
                        "searchResultPosition": position,
                        "maxResults": max_batch,
                        "major": 5,
                        "minor": 0,
                        "startTime": start_time,
                        "endTime": end_time,
                    }
                }
                resp = await client.post(url, json=query_body)
                resp.raise_for_status()
                payload = resp.json()

                parsed = parse_hikvision_json_payload(
                    payload,
                    default_device_serial=self.settings.HIKVISION_DEVICE_SERIAL,
                    tz_name=self.settings.SCHOOL_TIMEZONE,
                    is_offline_sync=True,
                )
                collected.extend(parsed)

                acs_block = payload.get("AcsEvent") or {}
                status_str = str(acs_block.get("responseStatusStrg", "")).upper()
                num_matches = int(acs_block.get("numOfMatches") or 0)
                if status_str != "MORE" or num_matches == 0:
                    break
                position += num_matches

        forward_summary = await self.forward_events(collected)
        if forward_summary.get("forwarded", 0) >= len(collected):
            self._save_checkpoint_time(end_time)

        return {
            "pulled": len(collected),
            "window": {"start": start_time, "end": end_time},
            "forward": forward_summary,
        }


async def handle_isup_tcp_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    forwarder: GatewayForwarder,
) -> None:
    """
    Listener TCP assíncrono leve para recepção de quadros ISUP / EHome 5.0 contendo
    eventos XML/JSON de controle de acesso do DS-K1T804BEF.
    """
    try:
        while True:
            chunk = await reader.read(65536)
            if not chunk:
                break
            events = parse_hikvision_xml_or_isup_frame(
                chunk,
                default_device_serial=forwarder.settings.HIKVISION_DEVICE_SERIAL,
                tz_name=forwarder.settings.SCHOOL_TIMEZONE,
            )
            if events:
                await forwarder.forward_events(events)
            # Resposta ACK mínima para manter sessão ativa quando exigido pelo cliente
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nOK")
            await writer.drain()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Conexão TCP ISUP encerrada: %s", exc)
    finally:
        writer.close()
