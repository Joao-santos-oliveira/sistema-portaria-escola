from typing import Any

from app.adapters.base import BaseDeviceAdapter, CanonicalReadEvent


class ControlIdStyleAdapter(BaseDeviceAdapter):
    """
    Adaptador compatível com notificações estilo Control iD / DAO notifications
    (ex.: `dao_notifications` ou `access_logs` com campos `card_value`, `time`, `id`).
    """

    adapter_name = "controlid_push"
    description = "Compatível com formato Push/Monitor estilo Control iD (125 kHz ASK/EM4100)"

    def parse_push_payload(
        self, payload: dict[str, Any] | list[dict[str, Any]], device_code: str
    ) -> list[CanonicalReadEvent]:
        raw_items: list[dict[str, Any]] = []
        if isinstance(payload, list):
            raw_items = payload
        elif isinstance(payload, dict):
            if "object_changes" in payload and isinstance(payload["object_changes"], list):
                for change in payload["object_changes"]:
                    if isinstance(change, dict) and isinstance(change.get("values"), dict):
                        raw_items.append(change["values"])
            elif "access_logs" in payload and isinstance(payload["access_logs"], list):
                raw_items = payload["access_logs"]
            else:
                raw_items = [payload]

        events: list[CanonicalReadEvent] = []
        for item in raw_items:
            raw_uid = (
                item.get("card_value")
                or item.get("uhf_tag")
                or item.get("card_uid")
                or item.get("qrcode_value")
            )
            if not raw_uid:
                raise ValueError("Campo 'card_value' não encontrado no payload Control iD.")

            occurred_raw = item.get("time") or item.get("timestamp") or item.get("occurred_at")
            ext_id = item.get("id") or item.get("log_id") or item.get("event_id")

            events.append(
                self.build_event(
                    device_code=device_code,
                    raw_card_uid=str(raw_uid),
                    occurred_at_raw=occurred_raw,
                    external_event_id=f"cid-{ext_id}" if ext_id is not None else None,
                    is_offline_sync=bool(item.get("is_offline_sync", False)),
                    raw_payload=item,
                )
            )
        return events
