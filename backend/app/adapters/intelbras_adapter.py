from typing import Any

from app.adapters.base import BaseDeviceAdapter, CanonicalReadEvent


class IntelbrasStyleAdapter(BaseDeviceAdapter):
    """
    Adaptador compatível com eventos de controladoras estilo Intelbras / CGI / ISAPI
    (ex.: `Events` / `AccessControlEvent` com `CardNo`, `CreateTime` / `DateTime`, `RecNo`).
    """

    adapter_name = "intelbras_push"
    description = "Compatível com eventos CGI/Push estilo Intelbras / Wiegand 125 kHz"

    def parse_push_payload(
        self, payload: dict[str, Any] | list[dict[str, Any]], device_code: str
    ) -> list[CanonicalReadEvent]:
        raw_items: list[dict[str, Any]] = []
        if isinstance(payload, list):
            raw_items = payload
        elif isinstance(payload, dict):
            if "Events" in payload and isinstance(payload["Events"], list):
                raw_items = payload["Events"]
            elif "AccessControlEvent" in payload and isinstance(
                payload["AccessControlEvent"], dict
            ):
                raw_items = [payload["AccessControlEvent"]]
            else:
                raw_items = [payload]

        events: list[CanonicalReadEvent] = []
        for item in raw_items:
            data_block = item.get("Data") if isinstance(item.get("Data"), dict) else item
            raw_uid = (
                data_block.get("CardNo")
                or data_block.get("cardNo")
                or item.get("CardNo")
                or item.get("card_uid")
            )
            if not raw_uid:
                raise ValueError("Campo 'CardNo' não encontrado no payload Intelbras.")

            occurred_raw = (
                data_block.get("CreateTime")
                or data_block.get("UTC")
                or item.get("DateTime")
                or item.get("CreateTime")
                or item.get("occurred_at")
            )
            rec_no = (
                data_block.get("RecNo")
                or item.get("RecNo")
                or item.get("serialNo")
                or item.get("event_id")
            )

            events.append(
                self.build_event(
                    device_code=device_code,
                    raw_card_uid=str(raw_uid),
                    occurred_at_raw=occurred_raw,
                    external_event_id=f"itb-{rec_no}" if rec_no is not None else None,
                    is_offline_sync=bool(item.get("is_offline_sync", False)),
                    raw_payload=item,
                )
            )
        return events
