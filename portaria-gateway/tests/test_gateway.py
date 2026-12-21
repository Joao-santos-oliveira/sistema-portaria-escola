import json

import httpx
from httpx import ASGITransport, AsyncClient
import pytest

from gateway.app import create_gateway_app
from gateway.service import GatewayForwarder, GatewaySettings


@pytest.mark.asyncio
async def test_gateway_multipart_xml_isup_filtering_and_offline_buffering(tmp_path):
    """
    Valida a Entrega A (`portaria-gateway/` desacoplado para o Hikvision DS-K1T804BEF):
    1. Recebe `multipart/form-data` (`event_log` JSON, formato nativo HTTP Listening Hikvision)
       e encaminha `POST /api/v1/ingest/events` com `X-Device-Token` e `hik-{sn}-{serialNo}`.
    2. Ignora batimentos de porta sem cartão (`subEventType=21`), retornando `200 OK` ao terminal.
    3. Recebe frame XML `EventNotificationAlert` / `ISUP 5.0` e extrai o cartão 125 kHz.
    4. Se o backend estiver temporariamente offline (HTTP 502), persiste em disco no buffer local
       e descarrega tudo automaticamente na leitura seguinte quando o backend volta!
    """
    forwarded_batches: list[dict] = []
    backend_online = True

    def _mock_backend(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Device-Token"] == "tok-hik-test"
        assert request.headers["X-Device-Code"] == "portaria-hik-01"
        if not backend_online:
            return httpx.Response(502, text="Bad Gateway")
        body = json.loads(request.content.decode("utf-8"))
        forwarded_batches.append(body)
        return httpx.Response(200, json={"processed": len(body["events"])})

    cfg = GatewaySettings(
        BACKEND_API_URL="http://backend:8000",
        PORTARIA_DEVICE_CODE="portaria-hik-01",
        PORTARIA_DEVICE_TOKEN="tok-hik-test",
        HIKVISION_DEVICE_SERIAL="K1T804BEF01",
        GATEWAY_BUFFER_FILE=str(tmp_path / "gw_buf.json"),
        GATEWAY_CHECKPOINT_FILE=str(tmp_path / "gw_chk.json"),
    )
    fwd = GatewayForwarder(cfg, backend_transport=httpx.MockTransport(_mock_backend))
    app = create_gateway_app(settings=cfg, forwarder=fwd)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://gw") as ac:
        # 1. Multipart event_log com leitura válida de cartão 125 kHz
        hik_event_json = json.dumps(
            {
                "ipAddress": "192.168.1.64",
                "dateTime": "2026-08-26T07:02:10-03:00",
                "eventType": "AccessControllerEvent",
                "AccessControllerEvent": {
                    "deviceName": "Portaria CES",
                    "majorEventType": 5,
                    "subEventType": 1,
                    "cardNo": "0005432101",
                    "serialNo": 1055,
                },
            }
        )
        r1 = await ac.post(
            "/hikvision/events",
            files={"event_log": ("event_log.json", hik_event_json.encode("utf-8"), "application/json")},
        )
        assert r1.status_code == 200
        assert r1.json()["forwarded"] == 1
        assert forwarded_batches[0]["events"][0]["event_id"] == "hik-192.168.1.64-1055"
        assert forwarded_batches[0]["events"][0]["card_uid"] == "0005432101"

        # 2. Evento de porta aberta sem cartão -> ignorado com HTTP 200
        heartbeat_json = {
            "AccessControllerEvent": {
                "majorEventType": 5,
                "subEventType": 21,
                "serialNo": 1056,
            }
        }
        r_hb = await ac.post("/hikvision/events", json=heartbeat_json)
        assert r_hb.status_code == 200
        assert r_hb.json()["status"] == "ignored_non_card_event"

        # 3. Queda temporária do backend durante frame XML/ISUP 5.0 -> salva no buffer em disco
        backend_online = False
        isup_xml = b"""--boundary\r\nContent-Type: application/xml\r\n\r\n<?xml version="1.0" encoding="UTF-8"?>
        <EventNotificationAlert>
            <deviceID>K1T804BEF01</deviceID>
            <dateTime>2026-08-26T07:05:00-03:00</dateTime>
            <AccessControllerEvent>
                <majorEventType>5</majorEventType>
                <subEventType>75</subEventType>
                <cardNo>0005432102</cardNo>
                <serialNo>1057</serialNo>
            </AccessControllerEvent>
        </EventNotificationAlert>"""
        r_buf = await ac.post(
            "/hikvision/events",
            content=isup_xml,
            headers={"Content-Type": "application/xml"},
        )
        assert r_buf.status_code == 200
        assert r_buf.json()["buffered"] == 1

        # 4. Backend volta -> próxima leitura descarrega os 2 eventos juntos
        backend_online = True
        r_recover = await ac.post(
            "/hikvision/events",
            json={
                "dateTime": "2026-08-26T07:06:00-03:00",
                "AccessControllerEvent": {
                    "majorEventType": 5,
                    "subEventType": 1,
                    "cardNo": "0005432103",
                    "serialNo": 1058,
                },
            },
        )
        assert r_recover.status_code == 200
        assert r_recover.json()["forwarded"] == 2
        assert r_recover.json()["buffered"] == 0
        assert len(forwarded_batches[-1]["events"]) == 2


@pytest.mark.asyncio
async def test_gateway_paginated_isapi_pull_drains_offline_buffer(tmp_path):
    """
    Valida a coleta paginada via ISAPI (`/ISAPI/AccessControl/AcsEvent?format=json`)
    drenando múltiplas páginas (`MORE` -> `OK`) da memória flash do DS-K1T804BEF.
    """
    forwarded: list[dict] = []

    def _mock_backend(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        forwarded.extend(body["events"])
        return httpx.Response(200, json={"processed": len(body["events"])})

    def _mock_hikvision_isapi(request: httpx.Request) -> httpx.Response:
        cond = json.loads(request.content.decode("utf-8"))["AcsEventCond"]
        pos = cond["searchResultPosition"]
        if pos == 0:
            return httpx.Response(
                200,
                json={
                    "AcsEvent": {
                        "responseStatusStrg": "MORE",
                        "numOfMatches": 2,
                        "InfoList": [
                            {
                                "major": 5,
                                "minor": 1,
                                "cardNo": "0005432101",
                                "time": "2026-08-26T07:00:00-03:00",
                                "serialNo": 501,
                            },
                            {
                                "major": 5,
                                "minor": 22,  # Door closed -> filtrado
                                "time": "2026-08-26T07:00:03-03:00",
                                "serialNo": 502,
                            },
                        ],
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "AcsEvent": {
                    "responseStatusStrg": "OK",
                    "numOfMatches": 1,
                    "InfoList": [
                        {
                            "major": 5,
                            "minor": 75,
                            "cardNo": "0005432102",
                            "time": "2026-08-26T07:01:00-03:00",
                            "serialNo": 503,
                        }
                    ],
                }
            },
        )

    cfg = GatewaySettings(
        BACKEND_API_URL="http://backend:8000",
        PORTARIA_DEVICE_CODE="portaria-principal-01",
        PORTARIA_DEVICE_TOKEN="tok-test",
        HIKVISION_DEVICE_SERIAL="K1T804BEF",
        HIKVISION_ISAPI_ENABLED=True,
        HIKVISION_ISAPI_HOST="http://192.168.1.64",
        HIKVISION_ISAPI_USER="admin",
        HIKVISION_ISAPI_PASSWORD="hik-password",
        GATEWAY_BUFFER_FILE=str(tmp_path / "pull_buf.json"),
        GATEWAY_CHECKPOINT_FILE=str(tmp_path / "pull_chk.json"),
    )
    fwd = GatewayForwarder(
        cfg,
        backend_transport=httpx.MockTransport(_mock_backend),
        hikvision_transport=httpx.MockTransport(_mock_hikvision_isapi),
    )

    result = await fwd.pull_from_hikvision_isapi()
    assert result["pulled"] == 2
    assert len(forwarded) == 2
    assert [e["event_id"] for e in forwarded] == ["hik-K1T804BEF-501", "hik-K1T804BEF-503"]
    assert all(e["is_offline_sync"] is True for e in forwarded)
