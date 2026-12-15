from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
import hashlib
from typing import Any
from zoneinfo import ZoneInfo

from app.core.card_utils import normalize_card_uid
from app.core.config import get_settings


def ensure_utc_datetime(value: datetime | str | int | float | None) -> datetime:
    """Converte timestamps variados de leitores RFID para datetime UTC timezone-aware."""
    settings = get_settings()
    school_tz: ZoneInfo = settings.school_tz

    if value is None:
        return datetime.now(UTC)

    if isinstance(value, (int, float)):
        # Suporta segundos Unix ou milissegundos Unix
        ts = value / 1000.0 if value > 1e11 else float(value)
        return datetime.fromtimestamp(ts, tz=UTC)

    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.isdigit():
            num = int(cleaned)
            ts = num / 1000.0 if num > 1e11 else float(num)
            return datetime.fromtimestamp(ts, tz=UTC)
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
    elif isinstance(value, datetime):
        dt = value
    else:
        raise ValueError(f"Formato de data/hora não suportado: {value!r}")

    if dt.tzinfo is None:
        # Leitores embarcados frequentemente enviam hora local sem offset
        dt = dt.replace(tzinfo=school_tz)

    return dt.astimezone(UTC)


def build_deterministic_event_id(
    device_code: str, normalized_uid: str, occurred_at_utc: datetime
) -> str:
    """
    Gera um ID determinístico quando o hardware não envia um ID único próprio,
    garantindo idempotência no reenvio do mesmo buffer offline.
    """
    iso_key = occurred_at_utc.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    seed = f"{device_code}|{normalized_uid}|{iso_key}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:28]
    return f"auto-{digest}"


@dataclass(slots=True)
class CanonicalReadEvent:
    """Contrato interno canônico independente de fabricante/modelo de leitor RFID."""

    external_event_id: str
    device_code: str
    raw_card_uid: str
    normalized_card_uid: str
    occurred_at: datetime
    is_offline_sync: bool = False
    forced_direction: str | None = None
    raw_payload: dict[str, Any] = field(default_factory=dict)


class BaseDeviceAdapter(ABC):
    """Interface base para adaptadores de terminais RFID 125 kHz (EM4100)."""

    adapter_name: str = "base"
    description: str = "Abstract RFID reader adapter"

    @abstractmethod
    def parse_push_payload(
        self, payload: dict[str, Any] | list[dict[str, Any]], device_code: str
    ) -> list[CanonicalReadEvent]:
        """Converte payload bruto de webhook/push em lista de CanonicalReadEvent."""

    def parse_pull_response(
        self, payload: dict[str, Any] | list[dict[str, Any]], device_code: str
    ) -> list[CanonicalReadEvent]:
        """Converte resposta HTTP de sincronização ativa (Pull) em CanonicalReadEvent."""
        events = self.parse_push_payload(payload, device_code)
        for ev in events:
            ev.is_offline_sync = True
        return events

    @staticmethod
    def build_event(
        *,
        device_code: str,
        raw_card_uid: str,
        occurred_at_raw: datetime | str | int | float | None,
        external_event_id: str | None = None,
        is_offline_sync: bool = False,
        forced_direction: str | None = None,
        raw_payload: dict[str, Any] | None = None,
    ) -> CanonicalReadEvent:
        normalized_uid = normalize_card_uid(str(raw_card_uid))
        occurred_at_utc = ensure_utc_datetime(occurred_at_raw)
        event_id = (
            str(external_event_id).strip()
            if external_event_id and str(external_event_id).strip()
            else build_deterministic_event_id(device_code, normalized_uid, occurred_at_utc)
        )
        direction = forced_direction.upper().strip() if forced_direction else None
        if direction not in (None, "ENTRY", "EXIT"):
            direction = None
        return CanonicalReadEvent(
            external_event_id=event_id,
            device_code=device_code,
            raw_card_uid=str(raw_card_uid).strip(),
            normalized_card_uid=normalized_uid,
            occurred_at=occurred_at_utc,
            is_offline_sync=bool(is_offline_sync),
            forced_direction=direction,
            raw_payload=raw_payload or {},
        )
