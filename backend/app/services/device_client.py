from datetime import UTC, datetime
import logging
from typing import Any

import httpx

from app.adapters import get_device_adapter
from app.adapters.base import CanonicalReadEvent
from app.models import Device

logger = logging.getLogger(__name__)


class DeviceClient:
    """
    Cliente HTTPX agnóstico para comunicação ativa (Pull Sync & Healthcheck)
    com leitores RFID ou gateways locais na portaria (via LAN/VPN/Tailscale).

    Quando o leitor opera puramente em modo Push (enviando eventos para a nuvem
    sem IP acessível de fora), `device.endpoint_url` fica vazio e o método retorna
    graciosamente indicando modo Push-only.
    """

    def __init__(self, timeout_seconds: float = 8.0) -> None:
        self.timeout_seconds = timeout_seconds

    async def check_device_reachability(self, device: Device) -> dict[str, Any]:
        if not device.endpoint_url:
            is_recently_seen = False
            if device.last_seen_at:
                seen_utc = (
                    device.last_seen_at
                    if device.last_seen_at.tzinfo
                    else device.last_seen_at.replace(tzinfo=UTC)
                )
                is_recently_seen = (datetime.now(UTC) - seen_utc).total_seconds() <= 300
            return {
                "device_code": device.device_code,
                "mode": "push_only",
                "reachable": is_recently_seen,
                "detail": (
                    "Dispositivo opera em modo Push (sem endpoint_url configurado). "
                    "Status inferido pelo último heartbeat/leitura."
                ),
            }

        headers: dict[str, str] = {}
        if device.pull_auth_token:
            headers["Authorization"] = f"Bearer {device.pull_auth_token}"
            headers["X-Device-Token"] = device.pull_auth_token

        health_url = f"{device.endpoint_url.rstrip('/')}/health"
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.get(health_url, headers=headers)
                return {
                    "device_code": device.device_code,
                    "mode": "pull_capable",
                    "reachable": resp.status_code < 500,
                    "http_status": resp.status_code,
                    "detail": "Conexão direta com o terminal/gateway bem-sucedida.",
                }
        except httpx.HTTPError as exc:
            logger.warning("Device %s unreachable at %s: %s", device.device_code, health_url, exc)
            return {
                "device_code": device.device_code,
                "mode": "pull_capable",
                "reachable": False,
                "detail": f"Falha ao contatar leitor: {exc}",
            }

    async def fetch_pending_events(
        self,
        device: Device,
        since: datetime | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> list[CanonicalReadEvent]:
        """
        Realiza busca ativa (Pull) de eventos armazenados localmente no leitor/gateway
        desde `since` (ou `device.last_synced_at`) e traduz via Adapter configurado.
        """
        if not device.endpoint_url:
            return []

        adapter = get_device_adapter(device.adapter_type)
        sync_ts = since or device.last_synced_at
        params: dict[str, str] = {}
        if sync_ts:
            ts_utc = sync_ts if sync_ts.tzinfo else sync_ts.replace(tzinfo=UTC)
            params["since"] = ts_utc.isoformat()

        headers: dict[str, str] = {"Accept": "application/json"}
        if device.pull_auth_token:
            headers["Authorization"] = f"Bearer {device.pull_auth_token}"
            headers["X-Device-Token"] = device.pull_auth_token

        events_url = f"{device.endpoint_url.rstrip('/')}/events"
        async with httpx.AsyncClient(
            timeout=self.timeout_seconds, transport=transport
        ) as client:
            response = await client.get(events_url, params=params, headers=headers)
            response.raise_for_status()
            payload = response.json()

        return adapter.parse_pull_response(payload, device.device_code)
