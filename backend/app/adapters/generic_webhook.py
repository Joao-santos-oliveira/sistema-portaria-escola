from typing import Any

from app.adapters.base import BaseDeviceAdapter, CanonicalReadEvent


class GenericWebhookAdapter(BaseDeviceAdapter):
    """
    Adaptador universal JSON REST para leitores RFID 125 kHz com firmware HTTP,
    pontes locais (Raspberry Pi / ESP32 / Mini-PC USB-HID) e o Simulador CLI.

    Aceita tanto um único objeto JSON quanto `{"events": [...]}` ou `[...]`.
    """

    adapter_name = "generic_webhook"
    description = "JSON REST Universal (Push unitário, Lote Offline ou Gateway Local USB/ESP32)"

    def parse_push_payload(
        self, payload: dict[str, Any] | list[dict[str, Any]], device_code: str
    ) -> list[CanonicalReadEvent]:
        if isinstance(payload, list):
            raw_items = payload
        elif isinstance(payload, dict):
            if "events" in payload and isinstance(payload["events"], list):
                raw_items = payload["events"]
            else:
                raw_items = [payload]
        else:
            raise ValueError("Payload JSON inválido para generic_webhook.")

        events: list[CanonicalReadEvent] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            raw_uid = (
                item.get("card_uid")
                or item.get("uid")
                or item.get("rfid")
                or item.get("tag")
                or item.get("card")
            )
            if not raw_uid:
                raise ValueError("Campo 'card_uid' ausente no evento recebido.")

            occurred_raw = (
                item.get("occurred_at")
                or item.get("timestamp")
                or item.get("read_at")
                or item.get("time")
            )
            ext_id = item.get("event_id") or item.get("id") or item.get("external_event_id")
            is_offline = bool(item.get("is_offline_sync", False))
            forced_dir = item.get("forced_direction")

            events.append(
                self.build_event(
                    device_code=device_code,
                    raw_card_uid=str(raw_uid),
                    occurred_at_raw=occurred_raw,
                    external_event_id=str(ext_id) if ext_id is not None else None,
                    is_offline_sync=is_offline,
                    forced_direction=forced_dir,
                    raw_payload=item,
                )
            )
        return events
