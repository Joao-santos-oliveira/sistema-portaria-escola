import asyncio
from contextlib import asynccontextmanager
import json
import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request

from gateway.parser import (
    parse_hikvision_json_payload,
    parse_hikvision_xml_or_isup_frame,
)
from gateway.service import (
    GatewayForwarder,
    GatewaySettings,
    handle_isup_tcp_client,
)

logger = logging.getLogger(__name__)


def create_gateway_app(
    settings: GatewaySettings | None = None,
    forwarder: GatewayForwarder | None = None,
) -> FastAPI:
    cfg = settings or GatewaySettings()
    fwd = forwarder or GatewayForwarder(cfg)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        poll_task: asyncio.Task | None = None
        tcp_server: asyncio.AbstractServer | None = None

        if cfg.HIKVISION_ISAPI_ENABLED and cfg.HIKVISION_ISAPI_HOST:
            async def _poller() -> None:
                while True:
                    try:
                        await fwd.pull_from_hikvision_isapi()
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Falha no ciclo ISAPI Pull DS-K1T804BEF: %s", exc)
                    await asyncio.sleep(max(5, cfg.HIKVISION_POLL_INTERVAL_SECONDS))

            poll_task = asyncio.create_task(_poller())

        if cfg.HIKVISION_ISUP_TCP_PORT > 0:
            tcp_server = await asyncio.start_server(
                lambda r, w: handle_isup_tcp_client(r, w, fwd),
                host="0.0.0.0",
                port=cfg.HIKVISION_ISUP_TCP_PORT,
            )

        yield

        if poll_task:
            poll_task.cancel()
        if tcp_server:
            tcp_server.close()
            await tcp_server.wait_closed()

    application = FastAPI(
        title="CES Sarom — Portaria Gateway (Hikvision DS-K1T804BEF)",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.forwarder = fwd
    application.state.settings = cfg

    @application.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "healthy",
            "service": "portaria-gateway",
            "target_model": "Hikvision DS-K1T804BEF",
            "isapi_pull_enabled": cfg.HIKVISION_ISAPI_ENABLED,
            "isup_tcp_port": cfg.HIKVISION_ISUP_TCP_PORT,
            "total_forwarded": fwd.total_forwarded,
            "last_forward_at": fwd.last_forward_at,
        }

    @application.post("/hikvision/events")
    async def receive_hikvision_event(request: Request) -> dict[str, Any]:
        """
        Recebe eventos enviados pelo terminal Hikvision DS-K1T804BEF via:
        - `multipart/form-data` (HTTP Listening padrão do firmware Hikvision, campo `event_log` / `AccessControllerEvent`);
        - `application/json`;
        - `application/xml` ou texto ISUP/EHome 5.0.
        """
        content_type = (request.headers.get("content-type") or "").lower()
        events: list[dict[str, Any]] = []

        try:
            if "multipart/form-data" in content_type:
                form = await request.form()
                for key, val in form.multi_items():
                    if hasattr(val, "read"):
                        raw_part = await val.read()  # type: ignore[union-attr]
                    else:
                        raw_part = str(val).encode("utf-8")
                    if key in ("event_log", "AccessControllerEvent") or raw_part.strip().startswith(
                        (b"{", b"<")
                    ):
                        events.extend(
                            parse_hikvision_xml_or_isup_frame(
                                raw_part,
                                default_device_serial=cfg.HIKVISION_DEVICE_SERIAL,
                                tz_name=cfg.SCHOOL_TIMEZONE,
                            )
                        )
            elif "json" in content_type:
                body_json = await request.json()
                events = parse_hikvision_json_payload(
                    body_json,
                    default_device_serial=cfg.HIKVISION_DEVICE_SERIAL,
                    tz_name=cfg.SCHOOL_TIMEZONE,
                )
            else:
                raw_body = await request.body()
                if raw_body.strip().startswith((b"{", b"[")):
                    events = parse_hikvision_json_payload(
                        json.loads(raw_body.decode("utf-8")),
                        default_device_serial=cfg.HIKVISION_DEVICE_SERIAL,
                        tz_name=cfg.SCHOOL_TIMEZONE,
                    )
                else:
                    events = parse_hikvision_xml_or_isup_frame(
                        raw_body,
                        default_device_serial=cfg.HIKVISION_DEVICE_SERIAL,
                        tz_name=cfg.SCHOOL_TIMEZONE,
                    )
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=400, detail=f"Payload Hikvision inválido: {exc}"
            ) from exc

        if not events:
            # Heartbeats de status de porta retornam 200 OK para o terminal não acumular fila
            return {"status": "ignored_non_card_event", "accepted": 0, "forwarded": 0}

        summary = await fwd.forward_events(events)
        return {"status": "ok", **summary}

    @application.post("/hikvision/pull-now")
    async def trigger_isapi_pull_now() -> dict[str, Any]:
        return await fwd.pull_from_hikvision_isapi()

    return application


app = create_gateway_app()
