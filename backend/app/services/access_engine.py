from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
import logging
from typing import Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.adapters.base import CanonicalReadEvent
from app.core.config import get_settings
from app.models import (
    AccessEvent,
    AccessEventType,
    Device,
    Student,
    SystemSetting,
    UnknownCardRead,
)
from app.schemas import BatchIngestResponse, IngestedEventResult

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class TimelineNode:
    """Representação leve de um evento na linha do tempo diária de um aluno."""

    key: str  # external_event_id
    occurred_at: datetime
    ingested_at: datetime
    forced_direction: str | None = None
    is_ignored: bool = False
    computed_type: AccessEventType = AccessEventType.ENTRY
    rapid_turnaround: bool = False


def compute_school_date(occurred_at_utc: datetime) -> date:
    """Calcula a data letiva local no fuso horário da escola (ex.: America/Sao_Paulo)."""
    settings = get_settings()
    aware = occurred_at_utc if occurred_at_utc.tzinfo else occurred_at_utc.replace(tzinfo=UTC)
    return aware.astimezone(settings.school_tz).date()


def evaluate_daily_timeline(
    nodes: list[TimelineNode],
    *,
    student_is_active: bool,
    debounce_seconds: int = 45,
    entry_exit_lock_minutes: int = 20,
    min_dwell_warning_minutes: int = 30,
) -> list[TimelineNode]:
    """
    Função pura e determinística que infere ENTRY / EXIT / DUPLICATE /
    BLOCKED_EARLY_EXIT / IGNORED_BY_OPERATOR / IGNORED_INACTIVE em uma linha do tempo
    diária ordenada cronologicamente.

    Propriedades garantidas:
    - Todo dia escolar inicia com o aluno no estado `OUTSIDE`.
    - Leituras marcadas manualmente pelo operador com `is_ignored=True` recebem
      `IGNORED_BY_OPERATOR` e não alteram o estado atual nem os timers.
    - Leituras consecutivas dentro de `debounce_seconds` da última transição válida
      são classificadas como `DUPLICATE` (ruído de proximidade 125 kHz) sem inverter estado.
    - Quando o aluno está `INSIDE`, leituras automáticas ocorridas antes de completar
      `entry_exit_lock_minutes` desde a última `ENTRY` (ex.: passou às 07:00 e encostou
      por engano às 07:05) são bloqueadas como `BLOCKED_EARLY_EXIT`, mantendo o aluno `INSIDE`!
    - Caso um pai realmente precise retirar o aluno dentro da janela de bloqueio, basta
      a portaria registrar ou converter o evento com `forced_direction="EXIT"`.
    - Suporta múltiplos ciclos no mesmo dia (ex.: turno manhã + contraturno tarde).
    - Sinaliza `rapid_turnaround=True` quando uma saída legítima (> lock) ocorre
      em menos de `min_dwell_warning_minutes` após a entrada.
    """
    ordered = sorted(
        nodes,
        key=lambda n: (
            n.occurred_at if n.occurred_at.tzinfo else n.occurred_at.replace(tzinfo=UTC),
            n.ingested_at if n.ingested_at.tzinfo else n.ingested_at.replace(tzinfo=UTC),
            n.key,
        ),
    )

    if not student_is_active:
        for node in ordered:
            node.computed_type = AccessEventType.IGNORED_INACTIVE
            node.rapid_turnaround = False
        return ordered

    state = "OUTSIDE"
    last_effective_at: datetime | None = None
    last_entry_at: datetime | None = None
    debounce_delta = timedelta(seconds=max(0, debounce_seconds))
    early_exit_lock_delta = timedelta(minutes=max(0, entry_exit_lock_minutes))
    min_dwell_delta = timedelta(minutes=max(0, min_dwell_warning_minutes))

    for node in ordered:
        occ = (
            node.occurred_at
            if node.occurred_at.tzinfo
            else node.occurred_at.replace(tzinfo=UTC)
        )

        if node.is_ignored:
            node.computed_type = AccessEventType.IGNORED_BY_OPERATOR
            node.rapid_turnaround = False
            continue

        if node.forced_direction in ("ENTRY", "EXIT"):
            if node.forced_direction == "ENTRY":
                node.computed_type = AccessEventType.ENTRY
                node.rapid_turnaround = False
                state = "INSIDE"
                last_entry_at = occ
            else:
                node.computed_type = AccessEventType.EXIT
                node.rapid_turnaround = bool(
                    last_entry_at and (occ - last_entry_at) < min_dwell_delta
                )
                state = "OUTSIDE"
            last_effective_at = occ
            continue

        if last_effective_at is not None and (occ - last_effective_at) <= debounce_delta:
            node.computed_type = AccessEventType.DUPLICATE
            node.rapid_turnaround = False
            continue

        if state == "OUTSIDE":
            node.computed_type = AccessEventType.ENTRY
            node.rapid_turnaround = False
            state = "INSIDE"
            last_entry_at = occ
            last_effective_at = occ
        else:
            # Aluno está INSIDE: verificar bloqueio anti-engano de saída precoce (ex.: 07:00 -> 07:05)
            if (
                early_exit_lock_delta.total_seconds() > 0
                and last_entry_at is not None
                and (occ - last_entry_at) <= early_exit_lock_delta
            ):
                node.computed_type = AccessEventType.BLOCKED_EARLY_EXIT
                node.rapid_turnaround = False
                continue

            node.computed_type = AccessEventType.EXIT
            node.rapid_turnaround = bool(
                last_entry_at and (occ - last_entry_at) < min_dwell_delta
            )
            state = "OUTSIDE"
            last_effective_at = occ

    return ordered


async def get_or_create_system_settings(db: AsyncSession) -> SystemSetting:
    settings_cfg = get_settings()
    result = await db.execute(select(SystemSetting).where(SystemSetting.id == 1))
    sys_setting = result.scalar_one_or_none()
    if sys_setting is None:
        sys_setting = SystemSetting(
            id=1,
            notifications_enabled=settings_cfg.NOTIFICATIONS_ENABLED_DEFAULT,
            webhook_url=settings_cfg.NOTIFICATION_WEBHOOK_URL,
            webhook_secret=settings_cfg.NOTIFICATION_WEBHOOK_SECRET,
            debounce_seconds=settings_cfg.ACCESS_DEBOUNCE_SECONDS,
            entry_exit_lock_minutes=settings_cfg.ENTRY_EXIT_LOCK_MINUTES,
            min_dwell_warning_minutes=settings_cfg.MIN_DWELL_WARNING_MINUTES,
            notify_on_entry=True,
            notify_on_exit=True,
        )
        db.add(sys_setting)
        await db.flush()
    return sys_setting


async def recalculate_student_day(
    db: AsyncSession,
    *,
    student: Student,
    school_date: date,
    debounce_seconds: int,
    entry_exit_lock_minutes: int,
    min_dwell_warning_minutes: int,
    newly_inserted_ids: set[str] | None = None,
) -> bool:
    """
    Recalcula cronologicamente todos os eventos de um aluno em uma data escolar.
    Retorna `True` se algum evento preexistente teve sua classificação alterada
    (ex.: chegada de lote offline atrasado ou ação de ignorar leitura por engano).
    """
    stmt = (
        select(AccessEvent)
        .where(
            AccessEvent.student_id == student.id,
            AccessEvent.school_date == school_date,
        )
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.ingested_at.asc(), AccessEvent.id.asc())
    )
    result = await db.execute(stmt)
    day_events = list(result.scalars().all())
    if not day_events:
        return False

    nodes = [
        TimelineNode(
            key=f"{ev.device_id}:{ev.external_event_id}",
            occurred_at=ev.occurred_at,
            ingested_at=ev.ingested_at,
            forced_direction=ev.forced_direction,
            is_ignored=ev.is_ignored,
        )
        for ev in day_events
    ]

    evaluated = evaluate_daily_timeline(
        nodes,
        student_is_active=student.is_active,
        debounce_seconds=debounce_seconds,
        entry_exit_lock_minutes=entry_exit_lock_minutes,
        min_dwell_warning_minutes=min_dwell_warning_minutes,
    )
    eval_map = {n.key: n for n in evaluated}

    any_existing_changed = False
    new_keys = newly_inserted_ids or set()

    for ev in day_events:
        key = f"{ev.device_id}:{ev.external_event_id}"
        node = eval_map[key]
        is_existing = key not in new_keys
        type_changed = ev.event_type != node.computed_type

        ev.event_type = node.computed_type
        ev.rapid_turnaround = node.rapid_turnaround
        if is_existing and type_changed:
            ev.recalculated = True
            any_existing_changed = True

    await db.flush()
    return any_existing_changed


async def _record_unknown_card(
    db: AsyncSession,
    *,
    normalized_uid: str,
    raw_uid: str,
    device_code: str,
    occurred_at: datetime,
) -> None:
    stmt = select(UnknownCardRead).where(UnknownCardRead.card_uid == normalized_uid)
    res = await db.execute(stmt)
    record = res.scalar_one_or_none()
    if record is None:
        record = UnknownCardRead(
            card_uid=normalized_uid,
            raw_card_uid=raw_uid,
            device_code=device_code,
            read_count=1,
            first_seen_at=occurred_at,
            last_seen_at=occurred_at,
            resolved_student_id=None,
        )
        db.add(record)
    else:
        record.read_count += 1
        record.raw_card_uid = raw_uid
        record.device_code = device_code
        occ_utc = occurred_at if occurred_at.tzinfo else occurred_at.replace(tzinfo=UTC)
        last_utc = (
            record.last_seen_at
            if record.last_seen_at.tzinfo
            else record.last_seen_at.replace(tzinfo=UTC)
        )
        if occ_utc >= last_utc:
            record.last_seen_at = occ_utc
        record.resolved_student_id = None
    await db.flush()


async def ingest_canonical_events(
    db: AsyncSession,
    *,
    device: Device,
    events: list[CanonicalReadEvent],
    notification_dispatcher: Callable[[int], None] | None = None,
) -> BatchIngestResponse:
    """
    Pipeline principal de ingestão de eventos RFID:
    1. Garante ordenação cronológica do lote recebido (`occurred_at ASC`).
    2. Verifica idempotência por `(device.id, external_event_id)`.
    3. Resolve aluno pelo `normalized_card_uid` (ou registra em `unknown_card_reads`).
    4. Persiste os novos eventos preservando `occurred_at` original.
    5. Executa `recalculate_student_day` para cada par `(student_id, school_date)` afetado,
       garantindo consistência total mesmo quando eventos offline chegam fora de ordem!
    6. Atualiza `device.last_seen_at` (e `last_synced_at` quando `is_offline_sync`).
    7. Enfileira notificações opcionais para eventos válidos (`ENTRY` / `EXIT`).
    """
    now_utc = datetime.now(UTC)
    sys_settings = await get_or_create_system_settings(db)

    # Ordenamos o lote de entrada por occurred_at para processamento limpo
    ordered_input = sorted(events, key=lambda e: e.occurred_at)

    # Pré-carregar external_event_ids já existentes desse device no lote
    incoming_ext_ids = list({e.external_event_id for e in ordered_input})
    existing_stmt = select(AccessEvent).where(
        AccessEvent.device_id == device.id,
        AccessEvent.external_event_id.in_(incoming_ext_ids),
    )
    existing_res = await db.execute(existing_stmt)
    existing_by_ext_id: dict[str, AccessEvent] = {
        ev.external_event_id: ev for ev in existing_res.scalars().all()
    }

    # Pré-carregar alunos correspondentes aos cartões do lote
    incoming_uids = list({e.normalized_card_uid for e in ordered_input})
    students_stmt = (
        select(Student)
        .options(selectinload(Student.guardians))
        .where(Student.card_uid.in_(incoming_uids))
    )
    students_res = await db.execute(students_stmt)
    students_by_uid: dict[str, Student] = {
        st.card_uid: st for st in students_res.scalars().all() if st.card_uid
    }

    # Também mapear alunos já existentes nos eventos idempotentes para retorno amigável
    existing_student_ids = {
        ev.student_id for ev in existing_by_ext_id.values() if ev.student_id is not None
    }
    students_by_id: dict[int, Student] = {st.id: st for st in students_by_uid.values()}
    missing_ids = existing_student_ids - set(students_by_id.keys())
    if missing_ids:
        extra_res = await db.execute(select(Student).where(Student.id.in_(missing_ids)))
        for st in extra_res.scalars().all():
            students_by_id[st.id] = st

    seen_in_batch: set[str] = set()
    created_events_by_ext: dict[str, AccessEvent] = {}
    affected_student_days: dict[tuple[int, date], Student] = {}
    newly_inserted_keys: set[str] = set()
    any_offline_flag = False

    duplicates_idempotent = 0
    processed_count = 0

    for item in ordered_input:
        if item.external_event_id in existing_by_ext_id or item.external_event_id in seen_in_batch:
            duplicates_idempotent += 1
            continue

        seen_in_batch.add(item.external_event_id)
        school_dt = compute_school_date(item.occurred_at)
        student = students_by_uid.get(item.normalized_card_uid)

        # Se o evento ocorreu há mais de 2 minutos em relação ao momento da ingestão,
        # marcamos automaticamente como sincronização atrasada/offline para transparência.
        lag_seconds = (now_utc - item.occurred_at).total_seconds()
        is_offline = item.is_offline_sync or (lag_seconds > 120)
        if is_offline:
            any_offline_flag = True

        initial_type = (
            AccessEventType.UNKNOWN_CARD
            if student is None
            else (
                AccessEventType.IGNORED_INACTIVE
                if not student.is_active
                else AccessEventType.ENTRY
            )
        )

        raw_meta = item.raw_payload or {}
        is_manual = bool(raw_meta.get("manual_entry", False))
        is_auto_closed = bool(raw_meta.get("auto_closed", False))
        auth_by_raw = raw_meta.get("authorized_by")
        auth_by = str(auth_by_raw).strip()[:160] if auth_by_raw else None
        obs_text = raw_meta.get("reason") if (is_manual or is_auto_closed) else None
        op_name = raw_meta.get("operator_name") if (is_manual or is_auto_closed) else None

        db_event = AccessEvent(
            device_id=device.id,
            external_event_id=item.external_event_id,
            student_id=student.id if student else None,
            raw_card_uid=item.raw_card_uid,
            card_uid=item.normalized_card_uid,
            occurred_at=item.occurred_at,
            ingested_at=now_utc,
            school_date=school_dt,
            event_type=initial_type,
            forced_direction=item.forced_direction,
            is_manual_entry=is_manual,
            is_ignored=False,
            observation=obs_text,
            operator_name=op_name,
            is_offline_sync=is_offline,
            recalculated=False,
            rapid_turnaround=False,
            auto_closed=is_auto_closed,
            authorized_by=auth_by,
            raw_payload=item.raw_payload,
        )
        db.add(db_event)
        created_events_by_ext[item.external_event_id] = db_event
        processed_count += 1

        if student is None:
            await _record_unknown_card(
                db,
                normalized_uid=item.normalized_card_uid,
                raw_uid=item.raw_card_uid,
                device_code=device.device_code,
                occurred_at=item.occurred_at,
            )
        else:
            students_by_id[student.id] = student
            affected_student_days[(student.id, school_dt)] = student
            newly_inserted_keys.add(f"{device.id}:{item.external_event_id}")

    await db.flush()

    # Recalcular linha do tempo cronológica de cada (aluno, dia) afetado
    recalculated_days_count = 0
    recalculated_day_pairs: set[tuple[int, date]] = set()
    for (student_id, school_dt), student in affected_student_days.items():
        changed_existing = await recalculate_student_day(
            db,
            student=student,
            school_date=school_dt,
            debounce_seconds=sys_settings.debounce_seconds,
            entry_exit_lock_minutes=sys_settings.entry_exit_lock_minutes,
            min_dwell_warning_minutes=sys_settings.min_dwell_warning_minutes,
            newly_inserted_ids=newly_inserted_keys,
        )
        if changed_existing:
            recalculated_days_count += 1
            recalculated_day_pairs.add((student_id, school_dt))

    # Atualizar telemetria do dispositivo
    device.last_seen_at = now_utc
    if any_offline_flag:
        device.last_synced_at = now_utc

    await db.commit()

    # Montar resposta na mesma ordem dos eventos enviados e disparar notificações se ativo
    results: list[IngestedEventResult] = []
    dispatched_event_ids: set[int] = set()

    for item in events:
        if item.external_event_id in created_events_by_ext:
            ev = created_events_by_ext[item.external_event_id]
            st = students_by_id.get(ev.student_id) if ev.student_id else None
            was_day_recalc = bool(
                ev.student_id and (ev.student_id, ev.school_date) in recalculated_day_pairs
            )
            results.append(
                IngestedEventResult(
                    external_event_id=ev.external_event_id,
                    card_uid=ev.card_uid,
                    status="processed",
                    event_type=ev.event_type,
                    student_id=ev.student_id,
                    student_name=st.full_name if st else None,
                    grade_class=st.grade_class if st else None,
                    occurred_at=ev.occurred_at,
                    recalculated_day=was_day_recalc,
                )
            )
            # Notificações opcionais: apenas para eventos novos ENTRY ou EXIT de alunos com chave ativa
            if (
                ev.id not in dispatched_event_ids
                and st is not None
                and st.notify_guardians
                and sys_settings.notifications_enabled
                and sys_settings.webhook_url
                and (
                    (ev.event_type == AccessEventType.ENTRY and sys_settings.notify_on_entry)
                    or (ev.event_type == AccessEventType.EXIT and sys_settings.notify_on_exit)
                )
            ):
                dispatched_event_ids.add(ev.id)
                if notification_dispatcher is not None:
                    notification_dispatcher(ev.id)
        else:
            existing_ev = existing_by_ext_id.get(item.external_event_id) or created_events_by_ext.get(
                item.external_event_id
            )
            st = (
                students_by_id.get(existing_ev.student_id)
                if existing_ev and existing_ev.student_id
                else None
            )
            results.append(
                IngestedEventResult(
                    external_event_id=item.external_event_id,
                    card_uid=item.normalized_card_uid,
                    status="already_processed",
                    event_type=existing_ev.event_type if existing_ev else None,
                    student_id=existing_ev.student_id if existing_ev else None,
                    student_name=st.full_name if st else None,
                    grade_class=st.grade_class if st else None,
                    occurred_at=existing_ev.occurred_at if existing_ev else item.occurred_at,
                    recalculated_day=False,
                    detail="Evento já processado anteriormente (idempotente).",
                )
            )

    return BatchIngestResponse(
        device_code=device.device_code,
        total_received=len(events),
        processed=processed_count,
        duplicates_idempotent=duplicates_idempotent,
        recalculated_days=recalculated_days_count,
        results=results,
    )


async def auto_close_open_school_day_entries(
    db: AsyncSession,
    *,
    target_date: date | None = None,
    closing_hour: int = 23,
    closing_minute: int = 59,
    operator_label: str = "Fechamento Automático 23:59",
) -> dict[str, int | str]:
    """
    Item 1: Fecha automaticamente no fim do dia (23:59) os alunos que registraram ENTRADA no dia,
    mas esqueceram de passar o cartão na saída, gravando um evento `EXIT` auditável
    com `auto_closed=True` e observação `"Saída não registrada (fechamento automático às 23:59)"`.
    Totalmente idempotente por `(student_id, target_date)`.
    """
    from datetime import time as dt_time

    settings = get_settings()
    now_utc = datetime.now(UTC)
    eff_date = target_date or compute_school_date(now_utc)

    device = (
        await db.execute(select(Device).order_by(Device.id.asc()).limit(1))
    ).scalar_one_or_none()
    if device is None:
        return {"school_date": eff_date.isoformat(), "closed_count": 0}

    ev_stmt = (
        select(AccessEvent)
        .options(selectinload(AccessEvent.student))
        .where(
            AccessEvent.school_date == eff_date,
            AccessEvent.is_ignored.is_(False),
            AccessEvent.event_type.in_([AccessEventType.ENTRY, AccessEventType.EXIT]),
        )
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
    )
    events = list((await db.execute(ev_stmt)).scalars().all())

    still_inside: dict[int, AccessEvent] = {}
    for ev in events:
        if ev.student_id is None:
            continue
        if ev.event_type == AccessEventType.ENTRY:
            still_inside[ev.student_id] = ev
        elif ev.event_type == AccessEventType.EXIT:
            still_inside.pop(ev.student_id, None)

    if not still_inside:
        return {"school_date": eff_date.isoformat(), "closed_count": 0}

    close_local = datetime.combine(
        eff_date, dt_time(closing_hour, closing_minute), tzinfo=settings.school_tz
    )
    close_utc = close_local.astimezone(UTC)

    sys_settings = await get_or_create_system_settings(db)
    closed_count = 0

    for st_id, last_entry in still_inside.items():
        ext_id = f"autoclose-{eff_date.isoformat()}-s{st_id}"
        existing_close = (
            await db.execute(
                select(AccessEvent).where(
                    AccessEvent.device_id == device.id,
                    AccessEvent.external_event_id == ext_id,
                )
            )
        ).scalar_one_or_none()
        if existing_close is not None:
            continue

        last_occ_utc = (
            last_entry.occurred_at
            if last_entry.occurred_at.tzinfo
            else last_entry.occurred_at.replace(tzinfo=UTC)
        )
        eff_close_utc = (
            close_utc if close_utc > last_occ_utc else last_occ_utc + timedelta(minutes=1)
        )

        close_ev = AccessEvent(
            device_id=device.id,
            external_event_id=ext_id,
            student_id=st_id,
            raw_card_uid=last_entry.raw_card_uid,
            card_uid=last_entry.card_uid,
            occurred_at=eff_close_utc,
            ingested_at=now_utc,
            school_date=eff_date,
            event_type=AccessEventType.EXIT,
            forced_direction="EXIT",
            is_manual_entry=False,
            is_ignored=False,
            observation="Saída não registrada no leitor (fechamento automático às 23:59)",
            operator_name=operator_label,
            is_offline_sync=False,
            recalculated=False,
            rapid_turnaround=False,
            auto_closed=True,
            authorized_by=None,
            raw_payload={"auto_closed": True, "closing_hour": closing_hour},
        )
        db.add(close_ev)
        await db.flush()

        if last_entry.student is not None:
            await recalculate_student_day(
                db,
                student=last_entry.student,
                school_date=eff_date,
                debounce_seconds=sys_settings.debounce_seconds,
                entry_exit_lock_minutes=sys_settings.entry_exit_lock_minutes,
                min_dwell_warning_minutes=sys_settings.min_dwell_warning_minutes,
            )
        closed_count += 1

    await db.commit()
    return {"school_date": eff_date.isoformat(), "closed_count": closed_count}
