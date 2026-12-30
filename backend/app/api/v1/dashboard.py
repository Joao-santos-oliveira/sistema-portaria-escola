import calendar
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.adapters.base import CanonicalReadEvent
from app.api.deps import require_admin_user
from app.api.v1.devices import serialize_device
from app.core.config import get_settings
from app.core.database import get_db
from app.core.school_classes import pedagogical_sort_key
from app.core.security import derive_bi_readonly_key, verify_bi_readonly_key
from app.models import (
    AccessEvent,
    AccessEventType,
    DailyClosingReport,
    Device,
    PresencaAula,
    PresencaAulaOrigem,
    Student,
    UnknownCardRead,
    User,
)
from app.schemas import (
    AccessEventRead,
    BatchIngestResponse,
    ClassAttendanceItem,
    DailyAttendancePoint,
    DashboardSummary,
    EventOperatorActionRequest,
    ForgotCardStudentLookup,
    FrequentForgotCardItem,
    HourlyFlowPoint,
    ManualAccessRecordRequest,
    OperationalObservationItem,
    PaginatedEventsResponse,
    PeriodAnalyticsResponse,
    PeriodClassSummaryItem,
    PeriodSeriesPoint,
    PeriodStudentHighlightItem,
    PresentStudentItem,
    UnknownCardReadSchema,
)
from app.services.access_engine import (
    auto_close_open_school_day_entries,
    compute_school_date,
    get_or_create_system_settings,
    ingest_canonical_events,
    recalculate_student_day,
)
from app.services.bi_dashboard_service import (
    build_and_store_daily_closing_report,
    generate_eod_executive_pdf,
    generate_eod_executive_xlsx,
    generate_period_executive_pdf,
    generate_period_executive_xlsx,
    generate_powerbi_pbids,
)
from app.services.export_service import (
    export_events_and_attendance_to_xlsx,
    export_events_to_csv,
)
from app.workers.tasks import enqueue_notification_safe

router = APIRouter(tags=["Dashboard, Movimentações & Relatórios"])


def serialize_access_event(ev: AccessEvent) -> AccessEventRead:
    return AccessEventRead(
        id=ev.id,
        device_id=ev.device_id,
        device_code=ev.device.device_code if ev.device else "unknown",
        device_name=ev.device.name if ev.device else "Leitor",
        external_event_id=ev.external_event_id,
        student_id=ev.student_id,
        student_name=ev.student.full_name if ev.student else None,
        enrollment_code=ev.student.enrollment_code if ev.student else None,
        grade_class=ev.student.grade_class if ev.student else None,
        card_uid=ev.card_uid,
        raw_card_uid=ev.raw_card_uid,
        occurred_at=ev.occurred_at,
        ingested_at=ev.ingested_at,
        school_date=ev.school_date,
        event_type=ev.event_type,
        forced_direction=ev.forced_direction,
        is_manual_entry=ev.is_manual_entry,
        is_ignored=ev.is_ignored,
        observation=ev.observation,
        operator_name=ev.operator_name,
        is_offline_sync=ev.is_offline_sync,
        recalculated=ev.recalculated,
        rapid_turnaround=ev.rapid_turnaround,
        auto_closed=bool(getattr(ev, "auto_closed", False)),
        authorized_by=getattr(ev, "authorized_by", None),
    )


@router.get("/dashboard/today", response_model=DashboardSummary)
async def get_today_dashboard(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    target_date: date | None = Query(default=None, description="Data escolar (padrão: hoje)"),
) -> DashboardSummary:
    settings = get_settings()
    sys_settings = await get_or_create_system_settings(db)
    now_utc = datetime.now(UTC)
    school_today = target_date or compute_school_date(now_utc)

    active_students_res = await db.execute(
        select(Student).where(Student.is_active.is_(True)).order_by(Student.grade_class, Student.full_name)
    )
    active_students = list(active_students_res.scalars().all())
    total_active_students = len(active_students)

    # Carregar todos os eventos da data escolar em ordem cronológica
    events_stmt = (
        select(AccessEvent)
        .options(selectinload(AccessEvent.student), selectinload(AccessEvent.device))
        .where(AccessEvent.school_date == school_today)
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.ingested_at.asc(), AccessEvent.id.asc())
    )
    events_res = await db.execute(events_stmt)
    day_events = list(events_res.scalars().all())

    entries_today = 0
    exits_today = 0
    duplicates_today = 0
    blocked_early_exits_today = 0
    ignored_by_operator_today = 0
    manual_forgot_card_today = 0
    unknown_cards_today = 0
    offline_synced_today = 0
    attended_student_ids: set[int] = set()

    # Mapa de alunos dentro da escola agora + cálculo de tempo de permanência concluído
    current_inside_map: dict[int, AccessEvent] = {}
    completed_dwell_minutes: list[int] = []

    # Buckets horários (06h às 19h)
    hourly_entries: dict[int, int] = defaultdict(int)
    hourly_exits: dict[int, int] = defaultdict(int)

    observations: list[OperationalObservationItem] = []

    for ev in day_events:
        occ_utc = ev.occurred_at if ev.occurred_at.tzinfo else ev.occurred_at.replace(tzinfo=UTC)
        occ_local = occ_utc.astimezone(settings.school_tz)

        if ev.is_offline_sync:
            offline_synced_today += 1
        if ev.is_manual_entry and not ev.is_ignored:
            manual_forgot_card_today += 1

        if ev.event_type == AccessEventType.ENTRY:
            entries_today += 1
            hourly_entries[occ_local.hour] += 1
            if ev.student_id and ev.student and ev.student.is_active:
                attended_student_ids.add(ev.student_id)
                current_inside_map[ev.student_id] = ev
        elif ev.event_type == AccessEventType.EXIT:
            exits_today += 1
            hourly_exits[occ_local.hour] += 1
            if ev.student_id:
                attended_student_ids.add(ev.student_id)
                prev_entry = current_inside_map.pop(ev.student_id, None)
                if prev_entry is not None:
                    prev_utc = (
                        prev_entry.occurred_at
                        if prev_entry.occurred_at.tzinfo
                        else prev_entry.occurred_at.replace(tzinfo=UTC)
                    )
                    dwell = max(1, int((occ_utc - prev_utc).total_seconds() // 60))
                    completed_dwell_minutes.append(dwell)
        elif ev.event_type == AccessEventType.DUPLICATE:
            duplicates_today += 1
        elif ev.event_type == AccessEventType.BLOCKED_EARLY_EXIT:
            blocked_early_exits_today += 1
            st_label = ev.student.full_name if ev.student else ev.card_uid
            observations.append(
                OperationalObservationItem(
                    severity="warning",
                    category="Proteção Anti-Engano",
                    title=f"Saída precoce bloqueada: {st_label}",
                    detail=(
                        f"Cartão lido às {occ_local.strftime('%H:%M')} dentro da janela de bloqueio "
                        f"({sys_settings.entry_exit_lock_minutes} min após entrada). Mantido como PRESENTE."
                    ),
                    occurred_at=occ_utc,
                )
            )
        elif ev.event_type == AccessEventType.IGNORED_BY_OPERATOR:
            ignored_by_operator_today += 1
        elif ev.event_type == AccessEventType.UNKNOWN_CARD:
            unknown_cards_today += 1

        # Observações explícitas registradas pela portaria (esquecimento de cartão, recados, etc.)
        if ev.observation and not ev.is_ignored:
            st_label = ev.student.full_name if ev.student else ev.card_uid
            cat = "Sem Cartão (Portaria)" if ev.is_manual_entry else "Observação da Portaria"
            observations.append(
                OperationalObservationItem(
                    severity="info",
                    category=cat,
                    title=f"{st_label} ({ev.student.grade_class if ev.student else 'Avulso'})",
                    detail=f"{ev.observation}"
                    + (f" — por {ev.operator_name}" if ev.operator_name else ""),
                    occurred_at=occ_utc,
                )
            )

    present_students: list[PresentStudentItem] = []
    active_dwell_samples: list[int] = list(completed_dwell_minutes)
    for st_id, last_entry_ev in current_inside_map.items():
        st = last_entry_ev.student
        if st is None:
            continue
        occ_utc = (
            last_entry_ev.occurred_at
            if last_entry_ev.occurred_at.tzinfo
            else last_entry_ev.occurred_at.replace(tzinfo=UTC)
        )
        dwell_mins = max(0, int((now_utc - occ_utc).total_seconds() // 60))
        if school_today == compute_school_date(now_utc) and dwell_mins > 0:
            active_dwell_samples.append(dwell_mins)
        present_students.append(
            PresentStudentItem(
                student_id=st_id,
                full_name=st.full_name,
                enrollment_code=st.enrollment_code,
                grade_class=st.grade_class,
                card_uid=st.card_uid,
                entered_at=occ_utc,
                dwell_minutes=dwell_mins,
            )
        )

    present_students.sort(
        key=lambda item: (pedagogical_sort_key(item.grade_class), item.full_name.lower())
    )

    avg_dwell_minutes_today = (
        int(round(sum(active_dwell_samples) / len(active_dwell_samples)))
        if active_dwell_samples
        else 0
    )

    attendance_rate_today = (
        round((len(attended_student_ids) / total_active_students) * 100.0, 1)
        if total_active_students > 0
        else 0.0
    )

    # Fluxo Horário (06:00 até 19:00, expandindo caso existam eventos fora dessa faixa)
    min_hour = min([6, *hourly_entries.keys(), *hourly_exits.keys()])
    max_hour = max([18, *hourly_entries.keys(), *hourly_exits.keys()])
    hourly_flow = [
        HourlyFlowPoint(
            hour_label=f"{h:02d}h",
            entries=hourly_entries.get(h, 0),
            exits=hourly_exits.get(h, 0),
        )
        for h in range(min_hour, max_hour + 1)
    ]

    peak_entry_hour: str | None = None
    if hourly_entries:
        best_h = max(hourly_entries.items(), key=lambda pair: pair[1])[0]
        peak_entry_hour = f"{best_h:02d}:00 - {best_h:02d}:59"

    # Presença por Turma
    students_by_class: dict[str, list[Student]] = defaultdict(list)
    for st in active_students:
        students_by_class[st.grade_class].append(st)

    inside_ids = set(current_inside_map.keys())
    class_attendance: list[ClassAttendanceItem] = []
    for cls_name in sorted(students_by_class.keys(), key=pedagogical_sort_key):
        cls_students = students_by_class[cls_name]
        cls_total = len(cls_students)
        cls_attended = sum(1 for s in cls_students if s.id in attended_student_ids)
        cls_inside = sum(1 for s in cls_students if s.id in inside_ids)
        cls_rate = round((cls_attended / cls_total) * 100.0, 1) if cls_total else 0.0
        class_attendance.append(
            ClassAttendanceItem(
                grade_class=cls_name,
                total_students=cls_total,
                attended_today=cls_attended,
                currently_inside=cls_inside,
                attendance_rate=cls_rate,
            )
        )

    # Tendência e Média de Presença dos últimos 7 dias com movimentação (incluindo hoje)
    start_window = school_today - timedelta(days=6)
    hist_stmt = select(
        AccessEvent.school_date,
        AccessEvent.student_id,
        AccessEvent.event_type,
        AccessEvent.is_manual_entry,
        AccessEvent.is_ignored,
    ).where(
        AccessEvent.school_date >= start_window,
        AccessEvent.school_date <= school_today,
    )
    hist_rows = (await db.execute(hist_stmt)).all()
    present_by_day: dict[date, set[int]] = defaultdict(set)
    forgot_by_day: dict[date, int] = defaultdict(int)

    for s_date, st_id, ev_type, is_man, is_ign in hist_rows:
        if st_id and ev_type in (AccessEventType.ENTRY, AccessEventType.EXIT):
            present_by_day[s_date].add(st_id)
        if is_man and not is_ign:
            forgot_by_day[s_date] += 1

    daily_trend: list[DailyAttendancePoint] = []
    active_day_rates: list[float] = []
    for offset in range(6, -1, -1):
        d = school_today - timedelta(days=offset)
        p_count = len(present_by_day.get(d, set()))
        rate = (
            round((p_count / total_active_students) * 100.0, 1)
            if total_active_students > 0
            else 0.0
        )
        if p_count > 0 or d == school_today:
            active_day_rates.append(rate)
        daily_trend.append(
            DailyAttendancePoint(
                school_date=d,
                label=d.strftime("%d/%m"),
                present_count=p_count,
                attendance_rate=rate,
                forgot_card_count=forgot_by_day.get(d, 0),
            )
        )

    avg_attendance_rate_7d = (
        round(sum(active_day_rates) / len(active_day_rates), 1)
        if active_day_rates
        else 0.0
    )

    # Verificar se no dia anterior houve alunos com ENTRADA sem SAÍDA registrada (insight de auditoria)
    yesterday = school_today - timedelta(days=1)
    y_events_res = await db.execute(
        select(AccessEvent)
        .options(selectinload(AccessEvent.student))
        .where(
            AccessEvent.school_date == yesterday,
            AccessEvent.event_type.in_([AccessEventType.ENTRY, AccessEventType.EXIT]),
        )
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
    )
    y_inside: dict[int, str] = {}
    for y_ev in y_events_res.scalars().all():
        if not y_ev.student_id:
            continue
        if y_ev.event_type == AccessEventType.ENTRY:
            y_inside[y_ev.student_id] = (
                y_ev.student.full_name if y_ev.student else f"Aluno #{y_ev.student_id}"
            )
        elif y_ev.event_type == AccessEventType.EXIT:
            y_inside.pop(y_ev.student_id, None)

    if y_inside:
        names_preview = ", ".join(list(y_inside.values())[:3])
        extra = f" e mais {len(y_inside) - 3}" if len(y_inside) > 3 else ""
        observations.append(
            OperationalObservationItem(
                severity="highlight",
                category="Auditoria Dia Anterior",
                title=f"{len(y_inside)} aluno(s) sem leitura de saída ontem ({yesterday.strftime('%d/%m')})",
                detail=(
                    f"{names_preview}{extra}. O reset diário garantiu que a chegada de hoje "
                    "fosse registrada normalmente como ENTRADA."
                ),
                occurred_at=None,
            )
        )

    # Alunos ativos sem cartão RFID vinculado
    without_card = [s for s in active_students if not s.card_uid]
    if without_card:
        observations.append(
            OperationalObservationItem(
                severity="info",
                category="Cadastro de Cartões",
                title=f"{len(without_card)} aluno(s) ativo(s) ainda sem cartão RFID vinculado",
                detail=(
                    "Eles podem registrar entrada/saída pela busca nominal 'Esqueceu o Cartão' "
                    "enquanto o crachá definitivo não é associado."
                ),
                occurred_at=None,
            )
        )

    observations.sort(
        key=lambda o: o.occurred_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )

    # Últimos 40 eventos do dia em ordem reversa para o feed ao vivo
    recent_events = [serialize_access_event(ev) for ev in reversed(day_events[-40:])]

    devices_res = await db.execute(select(Device).order_by(Device.id.asc()))
    devices_list = [serialize_device(d) for d in devices_res.scalars().all()]

    unknown_res = await db.execute(
        select(UnknownCardRead)
        .where(UnknownCardRead.resolved_student_id.is_(None))
        .order_by(UnknownCardRead.last_seen_at.desc())
        .limit(10)
    )
    unresolved_unknown = [
        UnknownCardReadSchema.model_validate(u) for u in unknown_res.scalars().all()
    ]

    return DashboardSummary(
        school_date=school_today,
        school_timezone=settings.SCHOOL_TIMEZONE,
        total_active_students=total_active_students,
        currently_inside_count=len(present_students),
        unique_students_attended_today=len(attended_student_ids),
        attendance_rate_today=attendance_rate_today,
        avg_attendance_rate_7d=avg_attendance_rate_7d,
        avg_dwell_minutes_today=avg_dwell_minutes_today,
        peak_entry_hour=peak_entry_hour,
        entries_today=entries_today,
        exits_today=exits_today,
        duplicates_today=duplicates_today,
        blocked_early_exits_today=blocked_early_exits_today,
        ignored_by_operator_today=ignored_by_operator_today,
        manual_forgot_card_today=manual_forgot_card_today,
        unknown_cards_today=unknown_cards_today,
        offline_synced_today=offline_synced_today,
        entry_exit_lock_minutes=sys_settings.entry_exit_lock_minutes,
        hourly_flow=hourly_flow,
        class_attendance=class_attendance,
        daily_trend=daily_trend,
        observations=observations[:15],
        present_students=present_students,
        recent_events=recent_events,
        devices=devices_list,
        unresolved_unknown_cards=unresolved_unknown,
    )


@router.get("/portaria/quick-lookup", response_model=list[ForgotCardStudentLookup])
async def quick_lookup_student_without_card(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    q: str = Query(default="", description="Nome, matrícula ou turma do aluno que esqueceu o cartão"),
    limit: int = Query(default=10, ge=1, le=30),
) -> list[ForgotCardStudentLookup]:
    """
    Busca ultrarrápida para o porteiro registrar o aluno pelo nome/matrícula quando
    ele esquece o cartão RFID em casa. Já devolve se o aluno está DENTRO ou FORA hoje,
    qual o botão sugerido (Registrar ENTRADA ou Registrar SAÍDA) e quantas vezes ele
    esqueceu o cartão nos últimos 30 dias.
    """
    now_utc = datetime.now(UTC)
    school_today = compute_school_date(now_utc)

    stmt = select(Student).where(Student.is_active.is_(True))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Student.full_name.ilike(like),
                Student.enrollment_code.ilike(like),
                Student.grade_class.ilike(like),
            )
        )
    stmt = stmt.order_by(Student.full_name.asc()).limit(limit)
    students = list((await db.execute(stmt)).scalars().all())
    if not students:
        return []

    st_ids = [s.id for s in students]

    # Eventos válidos de hoje para saber estado atual de cada aluno retornado
    today_ev_res = await db.execute(
        select(AccessEvent)
        .where(
            AccessEvent.school_date == school_today,
            AccessEvent.student_id.in_(st_ids),
            AccessEvent.event_type.in_([AccessEventType.ENTRY, AccessEventType.EXIT]),
        )
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
    )
    inside_state: dict[int, bool] = defaultdict(bool)
    last_ev_time: dict[int, datetime] = {}
    for ev in today_ev_res.scalars().all():
        if ev.student_id is None:
            continue
        inside_state[ev.student_id] = ev.event_type == AccessEventType.ENTRY
        last_ev_time[ev.student_id] = ev.occurred_at

    # Contagem de esquecimentos (lançamentos manuais) nos últimos 30 dias
    since_30d = school_today - timedelta(days=30)
    forgot_counts_res = await db.execute(
        select(AccessEvent.student_id, func.count(AccessEvent.id))
        .where(
            AccessEvent.student_id.in_(st_ids),
            AccessEvent.school_date >= since_30d,
            AccessEvent.is_manual_entry.is_(True),
            AccessEvent.is_ignored.is_(False),
        )
        .group_by(AccessEvent.student_id)
    )
    forgot_map = {st_id: cnt for st_id, cnt in forgot_counts_res.all() if st_id is not None}

    items: list[ForgotCardStudentLookup] = []
    for st in students:
        is_inside = inside_state.get(st.id, False)
        items.append(
            ForgotCardStudentLookup(
                student_id=st.id,
                full_name=st.full_name,
                enrollment_code=st.enrollment_code,
                grade_class=st.grade_class,
                has_card=bool(st.card_uid),
                currently_inside=is_inside,
                suggested_action="EXIT" if is_inside else "ENTRY",
                last_event_at=last_ev_time.get(st.id),
                forgot_card_count_30d=forgot_map.get(st.id, 0),
            )
        )
    return items


@router.patch("/events/{event_id}/operator-action", response_model=AccessEventRead)
async def apply_operator_action_on_event(
    event_id: int,
    payload: EventOperatorActionRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_admin_user)],
) -> AccessEventRead:
    """
    Permite em 1 clique no Dashboard:
    - Ignorar/desfazer uma leitura por engano (`is_ignored=True`) ou restaurá-la (`is_ignored=False`);
    - Converter explicitamente uma leitura bloqueada/ambígua em `ENTRY` ou `EXIT` (ex.: pai buscou
      emergencialmente 5 min após a entrada) ou devolver ao modo `AUTO`;
    - Adicionar/editar uma observação auditada no evento.
    Recalcula imediatamente todos os eventos subsequentes do aluno naquele dia escolar!
    """
    stmt = (
        select(AccessEvent)
        .options(selectinload(AccessEvent.student), selectinload(AccessEvent.device))
        .where(AccessEvent.id == event_id)
    )
    ev = (await db.execute(stmt)).scalar_one_or_none()
    if ev is None:
        raise HTTPException(status_code=404, detail="Registro de movimentação não encontrado.")

    if payload.is_ignored is not None:
        ev.is_ignored = payload.is_ignored
        if payload.is_ignored and not ev.observation:
            ev.observation = "Leitura ignorada pela portaria (passagem por engano)"

    if payload.forced_direction is not None:
        direction = payload.forced_direction.upper().strip()
        if direction == "AUTO" or direction == "":
            ev.forced_direction = None
        elif direction in ("ENTRY", "EXIT"):
            ev.forced_direction = direction
            ev.is_ignored = False
        else:
            raise HTTPException(
                status_code=400,
                detail="forced_direction deve ser 'AUTO', 'ENTRY' ou 'EXIT'.",
            )

    if payload.observation is not None:
        ev.observation = payload.observation.strip() or None

    if payload.authorized_by is not None:
        auth_clean = payload.authorized_by.strip() or None
        ev.authorized_by = auth_clean
        if auth_clean:
            ev.forced_direction = "EXIT"
            ev.is_ignored = False
            base_note = (payload.observation or ev.observation or "Saída antecipada liberada").strip()
            if f"Autorizado por: {auth_clean}" not in base_note:
                ev.observation = f"{base_note} | Autorizado por: {auth_clean}"

    ev.operator_name = current_user.full_name

    sys_settings = await get_or_create_system_settings(db)
    if ev.student is not None:
        await recalculate_student_day(
            db,
            student=ev.student,
            school_date=ev.school_date,
            debounce_seconds=sys_settings.debounce_seconds,
            entry_exit_lock_minutes=sys_settings.entry_exit_lock_minutes,
            min_dwell_warning_minutes=sys_settings.min_dwell_warning_minutes,
        )
    elif ev.is_ignored:
        ev.event_type = AccessEventType.IGNORED_BY_OPERATOR

    await db.commit()
    await db.refresh(ev)
    return serialize_access_event(ev)


def _apply_report_filters(
    stmt,
    *,
    start_date: date | None,
    end_date: date | None,
    grade_class: str | None,
    student_id: int | None,
    event_type: AccessEventType | None,
    search: str | None,
):
    if start_date:
        stmt = stmt.where(AccessEvent.school_date >= start_date)
    if end_date:
        stmt = stmt.where(AccessEvent.school_date <= end_date)
    if student_id:
        stmt = stmt.where(AccessEvent.student_id == student_id)
    if event_type:
        stmt = stmt.where(AccessEvent.event_type == event_type)
    if grade_class and grade_class.strip():
        stmt = stmt.join(Student, AccessEvent.student_id == Student.id).where(
            Student.grade_class == grade_class.strip()
        )
    elif search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.outerjoin(Student, AccessEvent.student_id == Student.id).where(
            (Student.full_name.ilike(q))
            | (Student.enrollment_code.ilike(q))
            | (AccessEvent.card_uid.ilike(q))
            | (AccessEvent.observation.ilike(q))
        )
    return stmt


@router.get("/reports/events", response_model=PaginatedEventsResponse)
async def list_report_events(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    grade_class: str | None = Query(default=None),
    student_id: int | None = Query(default=None),
    event_type: AccessEventType | None = Query(default=None),
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> PaginatedEventsResponse:
    count_stmt = _apply_report_filters(
        select(func.count(AccessEvent.id)),
        start_date=start_date,
        end_date=end_date,
        grade_class=grade_class,
        student_id=student_id,
        event_type=event_type,
        search=search,
    )
    total = (await db.scalar(count_stmt)) or 0

    items_stmt = _apply_report_filters(
        select(AccessEvent).options(
            selectinload(AccessEvent.student),
            selectinload(AccessEvent.device),
        ),
        start_date=start_date,
        end_date=end_date,
        grade_class=grade_class,
        student_id=student_id,
        event_type=event_type,
        search=search,
    )
    items_stmt = (
        items_stmt.order_by(AccessEvent.occurred_at.desc(), AccessEvent.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    res = await db.execute(items_stmt)
    items = [serialize_access_event(ev) for ev in res.scalars().all()]

    return PaginatedEventsResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=items,
    )


@router.get("/reports/export")
async def export_report_spreadsheet(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    format: str = Query(default="xlsx", pattern="^(csv|xlsx)$"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    grade_class: str | None = Query(default=None),
    student_id: int | None = Query(default=None),
    event_type: AccessEventType | None = Query(default=None),
    search: str | None = Query(default=None),
) -> StreamingResponse:
    today = compute_school_date(datetime.now(UTC))
    eff_start = start_date or today
    eff_end = end_date or today

    stmt = _apply_report_filters(
        select(AccessEvent).options(
            selectinload(AccessEvent.student),
            selectinload(AccessEvent.device),
        ),
        start_date=eff_start,
        end_date=eff_end,
        grade_class=grade_class,
        student_id=student_id,
        event_type=event_type,
        search=search,
    ).order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())

    events = list((await db.execute(stmt)).scalars().all())

    if format == "csv":
        csv_bytes = export_events_to_csv(events)
        filename = f"portaria_sarom_{eff_start}_{eff_end}.csv"
        return StreamingResponse(
            iter([csv_bytes]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    st_stmt = select(Student).where(Student.is_active.is_(True))
    if grade_class and grade_class.strip():
        st_stmt = st_stmt.where(Student.grade_class == grade_class.strip())
    if student_id:
        st_stmt = st_stmt.where(Student.id == student_id)
    active_students = list((await db.execute(st_stmt)).scalars().all())

    xlsx_bytes = export_events_and_attendance_to_xlsx(
        events=events,
        active_students=active_students,
        start_date=eff_start,
        end_date=eff_end,
    )
    filename = f"relatorio_portaria_sarom_{eff_start}_{eff_end}.xlsx"
    return StreamingResponse(
        iter([xlsx_bytes]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/reports/eod-dashboard")
async def download_end_of_day_dashboard(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_admin_user)],
    format: str = Query(default="pdf", pattern="^(pdf|xlsx)$"),
    target_date: date | None = Query(default=None),
) -> StreamingResponse:
    """
    Gera o Dashboard Executivo de Fechamento do Dia para download em 1 clique:
    - `format=pdf`: Relatório Executivo A4 Paisagem com logo CES, KPIs e gráficos vetoriais.
    - `format=xlsx`: Pasta Excel com gráficos nativos embutidos na aba 'Dashboard Executivo'
      + tabelas Star-Schema ('Fato_Movimentacoes', 'Dim_Alunos', 'Resumo_Turmas') prontas
      para abrir ou importar direto no Microsoft Power BI Desktop.
    """
    eff_date = target_date or compute_school_date(datetime.now(UTC))
    summary = await get_today_dashboard(db=db, _=current_user, target_date=eff_date)

    if format == "pdf":
        pdf_bytes = generate_eod_executive_pdf(summary)
        filename = f"dashboard_fechamento_ces_{eff_date}.pdf"
        return StreamingResponse(
            iter([pdf_bytes]),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    ev_stmt = (
        select(AccessEvent)
        .options(selectinload(AccessEvent.student), selectinload(AccessEvent.device))
        .where(AccessEvent.school_date == eff_date)
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
    )
    day_events = list((await db.execute(ev_stmt)).scalars().all())
    all_students = list(
        (await db.execute(select(Student).order_by(Student.grade_class, Student.full_name)))
        .scalars()
        .all()
    )
    xlsx_bytes = generate_eod_executive_xlsx(
        summary=summary,
        events=day_events,
        students=all_students,
    )
    filename = f"dashboard_bi_ces_{eff_date}.xlsx"
    return StreamingResponse(
        iter([xlsx_bytes]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/bi/connection-info")
async def get_powerbi_connection_info(
    request: Request,
    _: Annotated[User, Depends(require_admin_user)],
    days: int = Query(default=30, ge=1, le=365),
) -> dict[str, str | int]:
    """
    Retorna as informações prontas de conexão ao vivo para Microsoft Power BI Desktop
    e Excel Power Query (Obtendo Dados -> Da Web).
    """
    bi_key = derive_bi_readonly_key()
    base = str(request.base_url).rstrip("/")
    feed_xlsx_url = f"{base}/api/v1/bi/feed.xlsx?days={days}&bi_key={bi_key}"
    return {
        "bi_readonly_key": bi_key,
        "days_window": days,
        "powerbi_web_xlsx_url": feed_xlsx_url,
    }


@router.get("/bi/powerbi.pbids")
async def download_powerbi_pbids_connector(
    request: Request,
    _: Annotated[User, Depends(require_admin_user)],
    days: int = Query(default=30, ge=1, le=365),
    public_origin: str | None = Query(default=None),
) -> StreamingResponse:
    """
    Baixa o arquivo oficial `.pbids` (Microsoft Power BI Data Source).
    Basta dar 2 cliques no Windows para o Power BI Desktop abrir já conectado às
    tabelas Fato_Movimentacoes, Dim_Alunos e Resumo_Turmas da escola!
    """
    bi_key = derive_bi_readonly_key()
    origin = (public_origin.strip().rstrip("/") if public_origin else str(request.base_url).rstrip("/"))
    feed_url = f"{origin}/api/v1/bi/feed.xlsx?days={days}&bi_key={bi_key}"
    pbids_bytes = generate_powerbi_pbids(feed_url)
    return StreamingResponse(
        iter([pbids_bytes]),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": 'attachment; filename="Portaria_CES_Sarom.pbids"'
        },
    )


@router.get("/bi/feed.xlsx")
async def powerbi_live_star_schema_feed(
    db: Annotated[AsyncSession, Depends(get_db)],
    bi_key: str = Query(..., description="Chave somente-leitura para Power BI / Power Query"),
    days: int = Query(default=30, ge=1, le=365),
) -> StreamingResponse:
    """
    Feed Star-Schema ao vivo para Microsoft Power BI Desktop ('Obter Dados -> Da Web')
    contendo o histórico consolidado dos últimos N dias + Dashboard Executivo de hoje.
    """
    if not verify_bi_readonly_key(bi_key):
        raise HTTPException(status_code=401, detail="Chave de integração Power BI inválida.")

    today = compute_school_date(datetime.now(UTC))
    start_dt = today - timedelta(days=days - 1)

    dummy_admin = User(id=0, email="bi@sarom", full_name="Power BI Feed", hashed_password="", role="bi")
    summary = await get_today_dashboard(db=db, _=dummy_admin, target_date=today)

    ev_stmt = (
        select(AccessEvent)
        .options(selectinload(AccessEvent.student), selectinload(AccessEvent.device))
        .where(AccessEvent.school_date >= start_dt, AccessEvent.school_date <= today)
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
    )
    period_events = list((await db.execute(ev_stmt)).scalars().all())
    all_students = list(
        (await db.execute(select(Student).order_by(Student.grade_class, Student.full_name)))
        .scalars()
        .all()
    )
    xlsx_bytes = generate_eod_executive_xlsx(
        summary=summary,
        events=period_events,
        students=all_students,
    )
    return StreamingResponse(
        iter([xlsx_bytes]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="feed_powerbi_ces_{start_dt}_{today}.xlsx"'
        },
    )


MONTHS_PT = [
    "",
    "Jan",
    "Fev",
    "Mar",
    "Abr",
    "Mai",
    "Jun",
    "Jul",
    "Ago",
    "Set",
    "Out",
    "Nov",
    "Dez",
]
MONTHS_FULL_PT = [
    "",
    "Janeiro",
    "Fevereiro",
    "Março",
    "Abril",
    "Maio",
    "Junho",
    "Julho",
    "Agosto",
    "Setembro",
    "Outubro",
    "Novembro",
    "Dezembro",
]
WEEKDAYS_PT = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]


def _resolve_period_bounds(granularity: str, ref: date) -> tuple[date, date, str]:
    if granularity == "daily":
        return ref, ref, f"Dia {ref.strftime('%d/%m/%Y')}"
    if granularity == "weekly":
        monday = ref - timedelta(days=ref.weekday())
        saturday = monday + timedelta(days=5)
        return (
            monday,
            saturday,
            f"Semana {monday.strftime('%d/%m')} a {saturday.strftime('%d/%m/%Y')}",
        )
    if granularity == "monthly":
        first_day = ref.replace(day=1)
        last_num = calendar.monthrange(ref.year, ref.month)[1]
        last_day = ref.replace(day=last_num)
        return first_day, last_day, f"{MONTHS_FULL_PT[ref.month]} de {ref.year}"
    if granularity == "annual":
        return date(ref.year, 1, 1), date(ref.year, 12, 31), f"Ano Letivo {ref.year}"
    raise ValueError("Granularidade inválida.")


@router.get("/analytics/period", response_model=PeriodAnalyticsResponse)
async def get_period_analytics(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    granularity: str = Query(default="weekly", pattern="^(daily|weekly|monthly|annual)$"),
    reference_date: date | None = Query(default=None),
    grade_class: str | None = Query(default=None),
) -> PeriodAnalyticsResponse:
    """
    Consolida métricas, série gráfica, ranking por turma e destaques operacionais
    para os recortes Diário, Semanal, Mensal e Anual.
    """
    settings = get_settings()
    ref_dt = reference_date or compute_school_date(datetime.now(UTC))
    start_dt, end_dt, period_label = _resolve_period_bounds(granularity, ref_dt)

    st_stmt = select(Student).where(Student.is_active.is_(True))
    if grade_class and grade_class.strip():
        st_stmt = st_stmt.where(Student.grade_class == grade_class.strip())
    active_students = list((await db.execute(st_stmt)).scalars().all())
    total_active = len(active_students)
    active_ids = {s.id for s in active_students}

    ev_stmt = (
        select(AccessEvent)
        .options(selectinload(AccessEvent.student), selectinload(AccessEvent.device))
        .where(
            AccessEvent.school_date >= start_dt,
            AccessEvent.school_date <= end_dt,
        )
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
    )
    if grade_class and grade_class.strip():
        ev_stmt = ev_stmt.join(Student, AccessEvent.student_id == Student.id).where(
            Student.grade_class == grade_class.strip()
        )
    period_events = list((await db.execute(ev_stmt)).scalars().all())

    total_entries = 0
    total_exits = 0
    total_manual_forgot = 0
    total_blocked_early = 0
    total_offline = 0

    # Presenças por dia: date -> set(student_id)
    present_by_date: dict[date, set[int]] = defaultdict(set)
    # Presenças por (turma, dia) e esquecimentos por turma / aluno
    class_student_days: dict[str, set[tuple[date, int]]] = defaultdict(set)
    class_forgot_counts: dict[str, int] = defaultdict(int)
    student_days_map: dict[int, set[date]] = defaultdict(set)
    student_forgot_map: dict[int, int] = defaultdict(int)
    observations: list[OperationalObservationItem] = []

    # Auxiliares para a série gráfica conforme a granularidade
    hourly_e: dict[int, int] = defaultdict(int)
    hourly_x: dict[int, int] = defaultdict(int)
    hourly_u: dict[int, set[int]] = defaultdict(set)

    daily_e: dict[date, int] = defaultdict(int)
    daily_x: dict[date, int] = defaultdict(int)

    monthly_e: dict[int, int] = defaultdict(int)
    monthly_x: dict[int, int] = defaultdict(int)
    monthly_days_active: dict[int, set[date]] = defaultdict(set)
    monthly_att_pairs: dict[int, set[tuple[date, int]]] = defaultdict(set)

    for ev in period_events:
        occ_utc = ev.occurred_at if ev.occurred_at.tzinfo else ev.occurred_at.replace(tzinfo=UTC)
        occ_loc = occ_utc.astimezone(settings.school_tz)
        s_dt = ev.school_date
        cls_name = ev.student.grade_class if ev.student else None

        if ev.is_offline_sync:
            total_offline += 1
        if ev.is_manual_entry and not ev.is_ignored:
            total_manual_forgot += 1
            if cls_name:
                class_forgot_counts[cls_name] += 1
            if ev.student_id:
                student_forgot_map[ev.student_id] += 1

        if ev.event_type == AccessEventType.ENTRY:
            total_entries += 1
            hourly_e[occ_loc.hour] += 1
            daily_e[s_dt] += 1
            monthly_e[s_dt.month] += 1
            if ev.student_id and ev.student_id in active_ids:
                present_by_date[s_dt].add(ev.student_id)
                student_days_map[ev.student_id].add(s_dt)
                hourly_u[occ_loc.hour].add(ev.student_id)
                monthly_days_active[s_dt.month].add(s_dt)
                monthly_att_pairs[s_dt.month].add((s_dt, ev.student_id))
                if cls_name:
                    class_student_days[cls_name].add((s_dt, ev.student_id))
        elif ev.event_type == AccessEventType.EXIT:
            total_exits += 1
            hourly_x[occ_loc.hour] += 1
            daily_x[s_dt] += 1
            monthly_x[s_dt.month] += 1
            if ev.student_id and ev.student_id in active_ids:
                present_by_date[s_dt].add(ev.student_id)
                student_days_map[ev.student_id].add(s_dt)
                monthly_days_active[s_dt.month].add(s_dt)
                monthly_att_pairs[s_dt.month].add((s_dt, ev.student_id))
                if cls_name:
                    class_student_days[cls_name].add((s_dt, ev.student_id))
        elif ev.event_type == AccessEventType.BLOCKED_EARLY_EXIT:
            total_blocked_early += 1

        if ev.observation and not ev.is_ignored:
            st_lbl = ev.student.full_name if ev.student else ev.card_uid
            observations.append(
                OperationalObservationItem(
                    severity="info",
                    category="Sem Cartão" if ev.is_manual_entry else "Observação",
                    title=f"{st_lbl} ({s_dt.strftime('%d/%m')})",
                    detail=ev.observation,
                    occurred_at=occ_utc,
                )
            )

    active_school_dates = sorted(d for d, st_set in present_by_date.items() if len(st_set) > 0)
    school_days_count = len(active_school_dates)

    if school_days_count > 0 and total_active > 0:
        daily_rates = [
            (len(present_by_date[d]) / total_active) * 100.0 for d in active_school_dates
        ]
        avg_attendance_rate = round(sum(daily_rates) / len(daily_rates), 1)
    else:
        avg_attendance_rate = 0.0

    # Construir série temporal para o gráfico principal
    series: list[PeriodSeriesPoint] = []
    if granularity == "daily":
        min_h = min([6, *hourly_e.keys(), *hourly_x.keys()])
        max_h = max([18, *hourly_e.keys(), *hourly_x.keys()])
        for h in range(min_h, max_h + 1):
            u_cnt = len(hourly_u.get(h, set()))
            rate = round((u_cnt / total_active) * 100.0, 1) if total_active else 0.0
            series.append(
                PeriodSeriesPoint(
                    label=f"{h:02d}h",
                    entries=hourly_e.get(h, 0),
                    exits=hourly_x.get(h, 0),
                    unique_students=u_cnt,
                    attendance_rate=rate,
                )
            )
    elif granularity == "weekly":
        for i in range(6):
            d = start_dt + timedelta(days=i)
            u_cnt = len(present_by_date.get(d, set()))
            rate = round((u_cnt / total_active) * 100.0, 1) if total_active else 0.0
            series.append(
                PeriodSeriesPoint(
                    label=f"{WEEKDAYS_PT[d.weekday()]} {d.strftime('%d/%m')}",
                    entries=daily_e.get(d, 0),
                    exits=daily_x.get(d, 0),
                    unique_students=u_cnt,
                    attendance_rate=rate,
                )
            )
    elif granularity == "monthly":
        total_days_month = (end_dt - start_dt).days + 1
        for offset in range(total_days_month):
            d = start_dt + timedelta(days=offset)
            # Pula domingos sem movimento para manter o gráfico mensal limpo
            if d.weekday() == 6 and daily_e.get(d, 0) == 0 and daily_x.get(d, 0) == 0:
                continue
            u_cnt = len(present_by_date.get(d, set()))
            rate = round((u_cnt / total_active) * 100.0, 1) if total_active else 0.0
            series.append(
                PeriodSeriesPoint(
                    label=d.strftime("%d"),
                    entries=daily_e.get(d, 0),
                    exits=daily_x.get(d, 0),
                    unique_students=u_cnt,
                    attendance_rate=rate,
                )
            )
    else:  # annual
        for m in range(1, 13):
            m_days = len(monthly_days_active.get(m, set()))
            att_pairs = len(monthly_att_pairs.get(m, set()))
            m_rate = (
                round((att_pairs / (m_days * total_active)) * 100.0, 1)
                if m_days > 0 and total_active > 0
                else 0.0
            )
            series.append(
                PeriodSeriesPoint(
                    label=MONTHS_PT[m],
                    entries=monthly_e.get(m, 0),
                    exits=monthly_x.get(m, 0),
                    unique_students=att_pairs,
                    attendance_rate=m_rate,
                )
            )

    # Consolidado por Turma (Ed. Infantil -> 3º EM)
    students_by_cls: dict[str, list[Student]] = defaultdict(list)
    for s in active_students:
        students_by_cls[s.grade_class].append(s)

    class_breakdown: list[PeriodClassSummaryItem] = []
    eff_days = max(1, school_days_count)
    for cls_name in sorted(students_by_cls.keys(), key=pedagogical_sort_key):
        cls_list = students_by_cls[cls_name]
        c_total = len(cls_list)
        c_att = len(class_student_days.get(cls_name, set()))
        c_rate = (
            round((c_att / (c_total * eff_days)) * 100.0, 1)
            if school_days_count > 0 and c_total > 0
            else 0.0
        )
        class_breakdown.append(
            PeriodClassSummaryItem(
                grade_class=cls_name,
                total_students=c_total,
                school_days_count=school_days_count,
                total_attendances=c_att,
                avg_attendance_rate=min(100.0, c_rate),
                manual_forgot_card_count=class_forgot_counts.get(cls_name, 0),
            )
        )

    # Top alunos que mais precisaram de registro sem cartão no período
    st_by_id = {s.id: s for s in active_students}
    top_forgot: list[PeriodStudentHighlightItem] = []
    for st_id, f_cnt in sorted(student_forgot_map.items(), key=lambda x: x[1], reverse=True)[:8]:
        st_obj = st_by_id.get(st_id)
        if not st_obj or f_cnt <= 0:
            continue
        d_pres = len(student_days_map.get(st_id, set()))
        s_rate = round((d_pres / eff_days) * 100.0, 1) if school_days_count > 0 else 0.0
        top_forgot.append(
            PeriodStudentHighlightItem(
                student_id=st_id,
                full_name=st_obj.full_name,
                grade_class=st_obj.grade_class,
                days_present=d_pres,
                attendance_rate=min(100.0, s_rate),
                forgot_card_count=f_cnt,
            )
        )

    observations.sort(
        key=lambda o: o.occurred_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )

    return PeriodAnalyticsResponse(
        granularity=granularity,
        period_label=period_label,
        start_date=start_dt,
        end_date=end_dt,
        school_days_in_period=school_days_count,
        total_active_students=total_active,
        avg_attendance_rate=avg_attendance_rate,
        total_entries=total_entries,
        total_exits=total_exits,
        total_manual_forgot_card=total_manual_forgot,
        total_blocked_early_exits=total_blocked_early,
        total_offline_synced=total_offline,
        series=series,
        class_breakdown=class_breakdown,
        top_forgot_card_students=top_forgot,
        observations=observations[:20],
    )


@router.get("/reports/period-dashboard")
async def download_period_executive_dashboard(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_admin_user)],
    granularity: str = Query(default="weekly", pattern="^(daily|weekly|monthly|annual)$"),
    format: str = Query(default="pdf", pattern="^(pdf|xlsx)$"),
    reference_date: date | None = Query(default=None),
    grade_class: str | None = Query(default=None),
) -> StreamingResponse:
    """
    Baixa o Dashboard Executivo (PDF Vetorial A4 ou Excel com Gráficos + Power BI)
    para qualquer período: Diário, Semanal, Mensal ou Anual!
    """
    analytics = await get_period_analytics(
        db=db,
        _=current_user,
        granularity=granularity,
        reference_date=reference_date,
        grade_class=grade_class,
    )

    if format == "pdf":
        pdf_bytes = generate_period_executive_pdf(analytics)
        fname = f"dashboard_{granularity}_ces_{analytics.start_date}_{analytics.end_date}.pdf"
        return StreamingResponse(
            iter([pdf_bytes]),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    ev_stmt = (
        select(AccessEvent)
        .options(selectinload(AccessEvent.student), selectinload(AccessEvent.device))
        .where(
            AccessEvent.school_date >= analytics.start_date,
            AccessEvent.school_date <= analytics.end_date,
        )
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
    )
    if grade_class and grade_class.strip():
        ev_stmt = ev_stmt.join(Student, AccessEvent.student_id == Student.id).where(
            Student.grade_class == grade_class.strip()
        )
    events = list((await db.execute(ev_stmt)).scalars().all())
    students = list((await db.execute(select(Student))).scalars().all())

    xlsx_bytes = generate_period_executive_xlsx(
        analytics=analytics,
        events=events,
        students=students,
    )
    fname = f"dashboard_{granularity}_bi_ces_{analytics.start_date}_{analytics.end_date}.xlsx"
    return StreamingResponse(
        iter([xlsx_bytes]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/events/manual", response_model=BatchIngestResponse)
async def create_manual_access_record(
    payload: ManualAccessRecordRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_admin_user)],
) -> BatchIngestResponse:
    """
    Registra a entrada ou saída nominal quando o aluno esquece o cartão RFID em casa
    (ou ainda não recebeu o crachá físico), mantendo auditoria completa com nome do
    operador da portaria, motivo/observação e recálculo cronológico do dia.
    """
    st_res = await db.execute(select(Student).where(Student.id == payload.student_id))
    student = st_res.scalar_one_or_none()
    if student is None:
        raise HTTPException(status_code=404, detail="Aluno não encontrado.")

    dev_res = await db.execute(select(Device).order_by(Device.id.asc()).limit(1))
    device = dev_res.scalar_one_or_none()
    if device is None:
        raise HTTPException(status_code=400, detail="Nenhum dispositivo cadastrado.")

    occ = payload.occurred_at or datetime.now(UTC)
    occ_utc = occ if occ.tzinfo else occ.replace(tzinfo=get_settings().school_tz).astimezone(UTC)

    card_uid = student.card_uid or f"SEMCARTAO-{student.id:04d}"
    forced_dir = (
        payload.forced_direction.upper().strip()
        if payload.forced_direction and payload.forced_direction.upper().strip() in ("ENTRY", "EXIT")
        else None
    )
    auth_by_clean = (
        payload.authorized_by.strip()
        if payload.authorized_by and payload.authorized_by.strip()
        else None
    )
    if auth_by_clean and forced_dir is None:
        forced_dir = "EXIT"

    reason_clean = (
        payload.reason.strip()
        if payload.reason and payload.reason.strip()
        else (
            "Saída antecipada autorizada"
            if auth_by_clean
            else "Esqueceu o cartão RFID em casa"
        )
    )
    if auth_by_clean and f"Autorizado por: {auth_by_clean}" not in reason_clean:
        reason_clean = f"{reason_clean} | Autorizado por: {auth_by_clean}"

    canonical = CanonicalReadEvent(
        external_event_id=f"manual-{uuid.uuid4().hex[:16]}",
        device_code=device.device_code,
        raw_card_uid=card_uid,
        normalized_card_uid=card_uid,
        occurred_at=occ_utc,
        is_offline_sync=False,
        forced_direction=forced_dir,
        raw_payload={
            "manual_entry": True,
            "operator_email": current_user.email,
            "operator_name": current_user.full_name,
            "reason": reason_clean,
            "authorized_by": auth_by_clean,
        },
    )

    if not student.card_uid:
        temp_uid = f"SEMCARTAO-{student.id:04d}"
        student.card_uid = temp_uid
        await db.flush()
        result = await ingest_canonical_events(
            db,
            device=device,
            events=[canonical],
            notification_dispatcher=enqueue_notification_safe,
        )
        student.card_uid = None
        await db.commit()
        return result

    return await ingest_canonical_events(
        db,
        device=device,
        events=[canonical],
        notification_dispatcher=enqueue_notification_safe,
    )


@router.post("/portaria/close-day")
async def trigger_manual_or_scheduled_day_close(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_admin_user)],
    target_date: date | None = Query(default=None),
) -> dict[str, int | str]:
    """
    Item 1: Fecha todas as entradas em aberto do dia (`target_date`, padrão hoje)
    marcando 'Saída não registrada no leitor'.
    """
    return await auto_close_open_school_day_entries(
        db,
        target_date=target_date,
        operator_label=f"Fechamento Portaria ({current_user.full_name})",
    )


@router.get("/reports/closing-pdf")
async def download_daily_closing_report_by_class(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    target_date: date | None = Query(default=None),
    regenerate: bool = Query(default=False),
) -> StreamingResponse:
    """
    Item 15: Retorna o PDF de Fechamento do Dia por Turma (faltas, atrasos,
    presenças sem cartão, saídas autorizadas e saídas não registradas).
    Se já tiver sido gerado às 18h e `regenerate=False`, serve instantaneamente;
    caso contrário, gera/atualiza na hora.
    """
    eff_date = target_date or compute_school_date(datetime.now(UTC))
    if not regenerate:
        cached = (
            await db.execute(
                select(DailyClosingReport).where(
                    DailyClosingReport.school_date == eff_date
                )
            )
        ).scalar_one_or_none()
        if cached is not None and cached.pdf_content:
            fname = f"fechamento_diario_turmas_ces_{eff_date}.pdf"
            return StreamingResponse(
                iter([cached.pdf_content]),
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{fname}"'},
            )

    pdf_bytes, _ = await build_and_store_daily_closing_report(db, eff_date)
    fname = f"fechamento_diario_turmas_ces_{eff_date}.pdf"
    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/analytics/frequent-forgot-cards", response_model=list[FrequentForgotCardItem])
async def list_frequent_forgot_card_students(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    days: int = Query(default=30, ge=1, le=365),
    min_occurrences: int = Query(default=3, ge=1, le=30),
    reference_date: date | None = Query(default=None),
    grade_class: str | None = Query(default=None),
) -> list[FrequentForgotCardItem]:
    """
    Item 17: Lista os alunos que esqueceram o cartão RFID em `min_occurrences` (padrão: 3)
    ou mais dias distintos na janela (`days`, padrão: 30 dias — tanto na portaria quanto
    na chamada nominal das salas), incluindo contatos dos responsáveis para aviso rápido.
    """
    ref_dt = reference_date or compute_school_date(datetime.now(UTC))
    start_dt = ref_dt - timedelta(days=max(0, days - 1))

    gate_stmt = select(AccessEvent.student_id, AccessEvent.school_date).where(
        AccessEvent.school_date >= start_dt,
        AccessEvent.school_date <= ref_dt,
        AccessEvent.is_manual_entry.is_(True),
        AccessEvent.is_ignored.is_(False),
        AccessEvent.auto_closed.is_(False),
        AccessEvent.student_id.is_not(None),
    )
    class_stmt = select(PresencaAula.student_id, PresencaAula.school_date).where(
        PresencaAula.school_date >= start_dt,
        PresencaAula.school_date <= ref_dt,
        PresencaAula.origem == PresencaAulaOrigem.MANUAL_COORDENACAO,
        PresencaAula.student_id.is_not(None),
    )

    dates_by_student: dict[int, set[date]] = defaultdict(set)
    for st_id, s_dt in (await db.execute(gate_stmt)).all():
        if st_id:
            dates_by_student[st_id].add(s_dt)
    for st_id, s_dt in (await db.execute(class_stmt)).all():
        if st_id:
            dates_by_student[st_id].add(s_dt)

    qualifying_ids = [
        sid for sid, dset in dates_by_student.items() if len(dset) >= min_occurrences
    ]
    if not qualifying_ids:
        return []

    st_stmt = (
        select(Student)
        .options(selectinload(Student.guardians))
        .where(Student.id.in_(qualifying_ids), Student.is_active.is_(True))
    )
    if grade_class and grade_class.strip():
        st_stmt = st_stmt.where(Student.grade_class == grade_class.strip())

    students = list((await db.execute(st_stmt)).scalars().all())
    out: list[FrequentForgotCardItem] = []
    for st in students:
        ordered_dates = sorted(dates_by_student[st.id], reverse=True)
        out.append(
            FrequentForgotCardItem(
                student_id=st.id,
                full_name=st.full_name,
                enrollment_code=st.enrollment_code,
                grade_class=st.grade_class,
                days_count=len(ordered_dates),
                dates=ordered_dates,
                guardians=[
                    {
                        "name": g.full_name,
                        "relationship": g.relationship_type,
                        "phone": g.phone,
                    }
                    for g in st.guardians
                ],
            )
        )

    out.sort(key=lambda item: (-item.days_count, pedagogical_sort_key(item.grade_class), item.full_name))
    return out
