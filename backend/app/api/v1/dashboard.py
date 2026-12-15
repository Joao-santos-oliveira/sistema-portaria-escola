from datetime import UTC, date, datetime
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.adapters.base import CanonicalReadEvent
from app.api.deps import get_current_user
from app.api.v1.devices import serialize_device
from app.core.config import get_settings
from app.core.database import get_db
from app.models import (
    AccessEvent,
    AccessEventType,
    Device,
    Student,
    UnknownCardRead,
    User,
)
from app.schemas import (
    AccessEventRead,
    BatchIngestResponse,
    DashboardSummary,
    ManualAccessRecordRequest,
    PaginatedEventsResponse,
    PresentStudentItem,
    UnknownCardReadSchema,
)
from app.services.access_engine import compute_school_date, ingest_canonical_events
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
        is_offline_sync=ev.is_offline_sync,
        recalculated=ev.recalculated,
        rapid_turnaround=ev.rapid_turnaround,
    )


@router.get("/dashboard/today", response_model=DashboardSummary)
async def get_today_dashboard(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    target_date: date | None = Query(default=None, description="Data escolar (padrão: hoje)"),
) -> DashboardSummary:
    settings = get_settings()
    now_utc = datetime.now(UTC)
    school_today = target_date or compute_school_date(now_utc)

    total_active_students = (
        await db.scalar(
            select(func.count()).select_from(Student).where(Student.is_active.is_(True))
        )
        or 0
    )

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
    unknown_cards_today = 0
    offline_synced_today = 0
    attended_student_ids: set[int] = set()

    # Determinar quem está dentro da escola neste exato momento (último evento válido == ENTRY)
    current_inside_map: dict[int, AccessEvent] = {}

    for ev in day_events:
        if ev.is_offline_sync:
            offline_synced_today += 1

        if ev.event_type == AccessEventType.ENTRY:
            entries_today += 1
            if ev.student_id and ev.student and ev.student.is_active:
                attended_student_ids.add(ev.student_id)
                current_inside_map[ev.student_id] = ev
        elif ev.event_type == AccessEventType.EXIT:
            exits_today += 1
            if ev.student_id:
                attended_student_ids.add(ev.student_id)
                current_inside_map.pop(ev.student_id, None)
        elif ev.event_type == AccessEventType.DUPLICATE:
            duplicates_today += 1
        elif ev.event_type == AccessEventType.UNKNOWN_CARD:
            unknown_cards_today += 1

    present_students: list[PresentStudentItem] = []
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

    present_students.sort(key=lambda item: (item.grade_class, item.full_name))

    # Últimos 35 eventos do dia em ordem reversa para o feed ao vivo
    recent_events = [serialize_access_event(ev) for ev in reversed(day_events[-35:])]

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
        entries_today=entries_today,
        exits_today=exits_today,
        duplicates_today=duplicates_today,
        unknown_cards_today=unknown_cards_today,
        offline_synced_today=offline_synced_today,
        present_students=present_students,
        recent_events=recent_events,
        devices=devices_list,
        unresolved_unknown_cards=unresolved_unknown,
    )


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
        )
    return stmt


@router.get("/reports/events", response_model=PaginatedEventsResponse)
async def list_report_events(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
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
    _: Annotated[User, Depends(get_current_user)],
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


@router.post("/events/manual", response_model=BatchIngestResponse)
async def create_manual_access_record(
    payload: ManualAccessRecordRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> BatchIngestResponse:
    """
    Permite ao operador da portaria registrar uma passagem manual auditada
    (ex.: aluno esqueceu o cartão RFID em casa) usando o mesmo motor cronológico.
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

    card_uid = student.card_uid or f"MANUAL{student.id:04d}"
    forced_dir = (
        payload.forced_direction.upper().strip()
        if payload.forced_direction and payload.forced_direction.upper().strip() in ("ENTRY", "EXIT")
        else None
    )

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
            "reason": payload.reason or "Registro manual na portaria",
        },
    )

    # Caso o aluno não tenha cartão vinculado, associamos temporariamente apenas no evento
    if not student.card_uid:
        # Ingestão direta vinculando ao aluno sem exigir card_uid permanente
        student_temp_card = f"MANUAL{student.id:04d}"
        student.card_uid = student_temp_card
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
