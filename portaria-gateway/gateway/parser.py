from datetime import UTC, datetime
import hashlib
import json
import re
from typing import Any
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

# Eventos major=5 (Access Control) no Hikvision DS-K1T804BEF referentes a leitura válida de cartão EM 125 kHz:
# 1 = Card pass, 38 = Card & Fingerprint, 39 = Card & Password, 75 = Authenticated via Card/Employee
CARD_AUTH_SUB_EVENTS = {1, 38, 39, 75}

JSON_FRAGMENT_RE = re.compile(r"(\{.*\"(?:AccessControllerEvent|AcsEvent|cardNo)\".*\})", re.DOTALL)
XML_FRAGMENT_RE = re.compile(
    r"(<\?xml.*?</(?:EventNotificationAlert|ISUPAlarm)>|<(?:EventNotificationAlert|ISUPAlarm)\b.*?</(?:EventNotificationAlert|ISUPAlarm)>|<AccessControllerEvent\b.*?</AccessControllerEvent>)",
    re.DOTALL,
)


def normalize_timestamp_iso(raw_ts: str | int | float | None, tz_name: str = "America/Sao_Paulo") -> str:
    local_tz = ZoneInfo(tz_name)
    if raw_ts is None or raw_ts == "":
        return datetime.now(local_tz).isoformat()
    if isinstance(raw_ts, (int, float)):
        return datetime.fromtimestamp(float(raw_ts), tz=UTC).astimezone(local_tz).isoformat()

    cleaned = str(raw_ts).strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=local_tz)
    return dt.isoformat()


def build_hikvision_event_id(
    device_serial: str,
    serial_no: str | int | None,
    card_no: str,
    occurred_iso: str,
) -> str:
    if serial_no is not None and str(serial_no).strip() != "":
        return f"hik-{device_serial}-{str(serial_no).strip()}"
    digest = hashlib.sha256(f"{device_serial}|{card_no}|{occurred_iso}".encode("utf-8")).hexdigest()[:24]
    return f"hik-{device_serial}-{digest}"


def parse_hikvision_json_payload(
    payload: dict[str, Any] | list[dict[str, Any]],
    *,
    default_device_serial: str = "DS-K1T804BEF",
    tz_name: str = "America/Sao_Paulo",
    is_offline_sync: bool = False,
) -> list[dict[str, Any]]:
    """
    Extrai leituras de cartão RFID 125 kHz de payloads JSON do Hikvision DS-K1T804BEF
    (tanto `AccessControllerEvent` do HTTP Listening/ISUP quanto `AcsEvent.InfoList` do Pull ISAPI),
    descartando batimentos de porta/heartbeats que não possuem cartão válido.
    """
    candidates: list[tuple[dict[str, Any], str | None, str | None]] = []

    if isinstance(payload, list):
        for obj in payload:
            if isinstance(obj, dict):
                candidates.append((obj, None, None))
    elif isinstance(payload, dict):
        envelope_dt = payload.get("dateTime")
        envelope_sn = (
            payload.get("deviceID")
            or payload.get("macAddress")
            or payload.get("ipAddress")
        )
        if "AccessControllerEvent" in payload and isinstance(
            payload["AccessControllerEvent"], dict
        ):
            candidates.append((payload["AccessControllerEvent"], envelope_dt, envelope_sn))
        elif "AcsEvent" in payload and isinstance(payload["AcsEvent"], dict):
            info_list = payload["AcsEvent"].get("InfoList") or []
            if isinstance(info_list, list):
                for info in info_list:
                    if isinstance(info, dict):
                        candidates.append((info, envelope_dt, envelope_sn))
        else:
            candidates.append((payload, envelope_dt, envelope_sn))

    normalized_events: list[dict[str, Any]] = []
    for item, env_dt, env_sn in candidates:
        major = item.get("majorEventType") if "majorEventType" in item else item.get("major")
        sub = item.get("subEventType") if "subEventType" in item else item.get("minor")

        if major is not None and int(major) != 5:
            continue
        if sub is not None and int(sub) not in CARD_AUTH_SUB_EVENTS:
            continue

        card_no = item.get("cardNo") or item.get("cardNumber")
        if not card_no or not str(card_no).strip():
            continue

        card_str = str(card_no).strip()
        raw_time = item.get("time") or item.get("dateTime") or env_dt
        occ_iso = normalize_timestamp_iso(raw_time, tz_name=tz_name)
        serial_no = item.get("serialNo") or item.get("frontSerialNo")
        dev_serial = (
            str(item.get("deviceSN") or env_sn or default_device_serial)
            .strip()
            .replace(":", "")
        )

        ext_id = build_hikvision_event_id(dev_serial, serial_no, card_str, occ_iso)
        normalized_events.append(
            {
                "event_id": ext_id,
                "card_uid": card_str,
                "occurred_at": occ_iso,
                "is_offline_sync": bool(is_offline_sync or item.get("is_offline_sync", False)),
                "metadata": {
                    "source": "portaria-gateway-hikvision",
                    "model": "DS-K1T804BEF",
                    "serialNo": serial_no,
                    "employeeNoString": item.get("employeeNoString"),
                    "subEventType": sub,
                },
            }
        )
    return normalized_events


def parse_hikvision_xml_or_isup_frame(
    raw_bytes: bytes,
    *,
    default_device_serial: str = "DS-K1T804BEF",
    tz_name: str = "America/Sao_Paulo",
    is_offline_sync: bool = False,
) -> list[dict[str, Any]]:
    """
    Suporta pacotes XML `EventNotificationAlert` e frames binários/texto `ISUP/EHome 5.0`
    que trazem um bloco JSON ou XML de evento de acesso do DS-K1T804BEF.
    """
    text = raw_bytes.decode("utf-8", errors="ignore").strip()
    if not text:
        return []

    # Caso 1: JSON puro ou fragmento JSON dentro de frame ISUP 5.0
    if text.startswith("{") or text.startswith("["):
        return parse_hikvision_json_payload(
            json.loads(text),
            default_device_serial=default_device_serial,
            tz_name=tz_name,
            is_offline_sync=is_offline_sync,
        )

    json_match = JSON_FRAGMENT_RE.search(text)
    if json_match:
        try:
            parsed = json.loads(json_match.group(1))
            return parse_hikvision_json_payload(
                parsed,
                default_device_serial=default_device_serial,
                tz_name=tz_name,
                is_offline_sync=is_offline_sync,
            )
        except json.JSONDecodeError:
            pass

    # Caso 2: XML EventNotificationAlert / ISUPAlarm
    xml_str = text
    if not xml_str.startswith("<"):
        xml_match = XML_FRAGMENT_RE.search(text)
        if not xml_match:
            return []
        xml_str = xml_match.group(1)

    root = ET.fromstring(xml_str)

    def _find_tag(parent: ET.Element, local_name: str) -> str | None:
        for elem in parent.iter():
            tag_clean = elem.tag.split("}")[-1]
            if tag_clean.lower() == local_name.lower() and elem.text:
                return elem.text.strip()
        return None

    card_no = _find_tag(root, "cardNo") or _find_tag(root, "cardNumber")
    major_str = _find_tag(root, "majorEventType") or _find_tag(root, "major")
    sub_str = _find_tag(root, "subEventType") or _find_tag(root, "minor")
    dt_str = _find_tag(root, "dateTime") or _find_tag(root, "time")
    serial_str = _find_tag(root, "serialNo")
    dev_id = _find_tag(root, "deviceID") or _find_tag(root, "macAddress") or default_device_serial

    synthetic: dict[str, Any] = {
        "deviceID": dev_id,
        "dateTime": dt_str,
        "AccessControllerEvent": {
            "cardNo": card_no,
            "majorEventType": int(major_str) if major_str and major_str.isdigit() else 5,
            "subEventType": int(sub_str) if sub_str and sub_str.isdigit() else 1,
            "serialNo": int(serial_str) if serial_str and serial_str.isdigit() else serial_str,
            "employeeNoString": _find_tag(root, "employeeNoString"),
        },
    }
    return parse_hikvision_json_payload(
        synthetic,
        default_device_serial=default_device_serial,
        tz_name=tz_name,
        is_offline_sync=is_offline_sync,
    )
