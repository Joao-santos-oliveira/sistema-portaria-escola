from typing import Any

from app.adapters.base import BaseDeviceAdapter, CanonicalReadEvent


class HikvisionIsapiAdapter(BaseDeviceAdapter):
    """
    Adaptador compatível com eventos normalizados do terminal Hikvision DS-K1T804BEF
    (125 kHz EM card — `AccessControllerEvent` / `AcsEvent.InfoList`).
    Mantém o backend agnóstico e livre de SDK proprietário.
    """

    adapter_name = "hikvision_isapi"
    description = "Compatível com eventos Hikvision DS-K1T804BEF (ISAPI / portaria-gateway)"

    # Subeventos Hikvision major=5 de autenticação válida por cartão (ex.: 1, 38, 75)
    VALID_CARD_SUB_EVENTS = {1, 38, 39, 75}

    def parse_push_payload(
        self, payload: dict[str, Any] | list[dict[str, Any]], device_code: str
    ) -> list[CanonicalReadEvent]:
        raw_items: list[dict[str, Any]] = []

        if isinstance(payload, list):
            raw_items = payload
        elif isinstance(payload, dict):
            if "AcsEvent" in payload and isinstance(payload["AcsEvent"], dict):
                info_list = payload["AcsEvent"].get("InfoList")
                if isinstance(info_list, list):
                    raw_items = info_list
            elif "AccessControllerEvent" in payload and isinstance(
                payload["AccessControllerEvent"], dict
            ):
                ev_obj = dict(payload["AccessControllerEvent"])
                if "dateTime" in payload and "dateTime" not in ev_obj:
                    ev_obj["dateTime"] = payload["dateTime"]
                raw_items = [ev_obj]
            elif "events" in payload and isinstance(payload["events"], list):
                raw_items = payload["events"]
            else:
                raw_items = [payload]

        events: list[CanonicalReadEvent] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue

            major = item.get("majorEventType") if "majorEventType" in item else item.get("major")
            sub = item.get("subEventType") if "subEventType" in item else item.get("minor")
            if major is not None and int(major) != 5:
                continue
            if sub is not None and int(sub) not in self.VALID_CARD_SUB_EVENTS:
                # Se não houver cardNo explícito num subevento de status de porta/heartbeat, ignora
                if not item.get("cardNo"):
                    continue

            raw_uid = item.get("cardNo") or item.get("card_uid") or item.get("employeeNoString")
            if not raw_uid:
                continue

            occurred_raw = item.get("time") or item.get("dateTime") or item.get("occurred_at")
            serial_no = item.get("serialNo") or item.get("frontSerialNo") or item.get("event_id")
            dev_sn = item.get("deviceSN") or item.get("macAddress") or device_code

            ext_id = f"hik-{dev_sn}-{serial_no}" if serial_no is not None else None

            events.append(
                self.build_event(
                    device_code=device_code,
                    raw_card_uid=str(raw_uid),
                    occurred_at_raw=occurred_raw,
                    external_event_id=ext_id,
                    is_offline_sync=bool(item.get("is_offline_sync", False)),
                    raw_payload=item,
                )
            )
        return events
