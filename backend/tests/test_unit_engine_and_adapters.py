from datetime import UTC, datetime, timedelta

import pytest

from app.adapters import get_device_adapter
from app.core.card_utils import normalize_card_uid
from app.models import AccessEventType
from app.services.access_engine import TimelineNode, evaluate_daily_timeline


def test_normalize_card_uid_converges_decimal_and_hex_formats():
    # Cartão EM4100 decimal de 10 dígitos '0005432198' == 5432198 == 0x0052E386
    assert normalize_card_uid("0005432198") == "0052E386"
    assert normalize_card_uid("5432198") == "0052E386"
    assert normalize_card_uid("0x0052e386") == "0052E386"
    assert normalize_card_uid("00:52:e3:86") == "0052E386"
    assert normalize_card_uid("00-52-E3-86") == "0052E386"
    assert normalize_card_uid("UID: 00 00 52 E3 86") == "0052E386"


def test_normalize_card_uid_rejects_empty_or_zero_or_invalid():
    with pytest.raises(ValueError):
        normalize_card_uid("   ")
    with pytest.raises(ValueError):
        normalize_card_uid("0000000000")
    with pytest.raises(ValueError):
        normalize_card_uid("0x00000000")
    with pytest.raises(ValueError):
        normalize_card_uid("ZZ-INVALID-UID")


def test_evaluate_daily_timeline_entry_early_lock_debounce_exit_and_second_shift():
    base = datetime(2026, 5, 14, 10, 0, 0, tzinfo=UTC)  # 07:00 BRT
    nodes = [
        TimelineNode(key="e1", occurred_at=base, ingested_at=base),
        # 12 segundos depois: criança encostou o crachá de novo -> DUPLICATE (debounce 45s)
        TimelineNode(
            key="e2",
            occurred_at=base + timedelta(seconds=12),
            ingested_at=base + timedelta(seconds=12),
        ),
        # 5 minutos depois (07:05): criança passou novamente por engano -> BLOCKED_EARLY_EXIT (janela 20 min)
        TimelineNode(
            key="e2_mistake_5min",
            occurred_at=base + timedelta(minutes=5),
            ingested_at=base + timedelta(minutes=5),
        ),
        # 4h30 depois (11:30): saída real do turno manhã -> continua sendo EXIT normalmente!
        TimelineNode(
            key="e3",
            occurred_at=base + timedelta(hours=4, minutes=30),
            ingested_at=base + timedelta(hours=4, minutes=30),
        ),
        # Contraturno tarde (13:00): nova entrada -> ENTRY
        TimelineNode(
            key="e4",
            occurred_at=base + timedelta(hours=6),
            ingested_at=base + timedelta(hours=6),
        ),
        # Saída contraturno 25 minutos depois (>20min lock, <30min min_dwell) -> EXIT + rapid_turnaround
        TimelineNode(
            key="e5",
            occurred_at=base + timedelta(hours=6, minutes=25),
            ingested_at=base + timedelta(hours=6, minutes=25),
        ),
    ]

    result = evaluate_daily_timeline(
        nodes,
        student_is_active=True,
        debounce_seconds=45,
        entry_exit_lock_minutes=20,
        min_dwell_warning_minutes=30,
    )
    types = [n.computed_type for n in result]
    assert types == [
        AccessEventType.ENTRY,
        AccessEventType.DUPLICATE,
        AccessEventType.BLOCKED_EARLY_EXIT,
        AccessEventType.EXIT,
        AccessEventType.ENTRY,
        AccessEventType.EXIT,
    ]
    assert result[5].rapid_turnaround is True
    assert result[3].rapid_turnaround is False


def test_adapters_translate_vendor_payloads_to_canonical_contract():
    cid = get_device_adapter("controlid_push")
    cid_events = cid.parse_push_payload(
        {
            "access_logs": [
                {"id": 991, "card_value": "0005432198", "time": "2026-05-14T07:12:00-03:00"}
            ]
        },
        device_code="totem-01",
    )
    assert len(cid_events) == 1
    assert cid_events[0].external_event_id == "cid-991"
    assert cid_events[0].normalized_card_uid == "0052E386"

    itb = get_device_adapter("intelbras_push")
    itb_events = itb.parse_push_payload(
        {
            "Events": [
                {
                    "RecNo": 402,
                    "Data": {"CardNo": "00:52:E3:86", "CreateTime": 1778753520},
                }
            ]
        },
        device_code="totem-01",
    )
    assert len(itb_events) == 1
    assert itb_events[0].external_event_id == "itb-402"
    assert itb_events[0].normalized_card_uid == "0052E386"
