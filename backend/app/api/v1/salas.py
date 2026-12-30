from datetime import UTC, date, datetime
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import (
    get_authenticated_classroom_source,
    get_current_user,
    require_admin_user,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.school_classes import pedagogical_sort_key
from app.models import (
    Device,
    GradeHoraria,
    PresencaAula,
    PresencaAulaOrigem,
    PresencaAulaStatus,
    ProfessorDisciplina,
    Sala,
    SigaSyncStatus,
    Student,
    SyncSigaLog,
    User,
)
from app.schemas import (
    ClassroomSummaryResponse,
    GradeHorariaCreate,
    GradeHorariaRead,
    GradeHorariaUpdate,
    ManualClassroomAttendanceRequest,
    PresencaAulaRead,
    ProfessorDisciplinaItem,
    ProfessorDisciplinaUpsert,
    SalaBatchReadingInput,
    SalaCreate,
    SalaRead,
    SalaReadingInput,
    SalaReadingResponse,
    SalaUpdate,
    SyncSigaLogRead,
)
from app.services.access_engine import compute_school_date
from app.services.classroom_engine import (
    SPECIAL_SPACES,
    build_siga_idempotency_key,
    find_overdue_classes_without_attendance,
    find_students_at_gate_but_missing_in_classrooms,
    get_or_create_special_sala,
    ingest_classroom_readings,
    normalize_local_code,
    replicate_presence_to_following_slots,
    resolve_titular_professor,
    seed_default_14_salas,
    seed_demo_classroom_schedules,
    space_for_discipline,
)
from app.services.export_service import (
    export_class_frequency_summary_to_xlsx,
    export_classroom_attendance_to_xlsx,
    export_siga_contingency_to_xlsx,
)
from app.workers.siga_sync import enqueue_siga_sync_safe, process_siga_sync_log

router = APIRouter(tags=["14 Salas de Aula, Grade Horária & SIGA Activesoft"])


def _serialize_presenca(p: PresencaAula) -> PresencaAulaRead:
    gr = p.grade_horaria
    effective_disc = p.disciplina_efetiva or (gr.disciplina if gr else None)
    effective_turma = p.turma_efetiva or (
        gr.turma if gr else (p.student.grade_class if p.student else None)
    )
    if gr is not None:
        horario_str = f"{gr.hora_inicio.strftime('%H:%M')}–{gr.hora_fim.strftime('%H:%M')}"
    elif effective_disc:
        local_dt = p.occurred_at.astimezone(get_settings().school_tz)
        horario_str = f"Extra ({local_dt.strftime('%H:%M')})"
    else:
        horario_str = None

    return PresencaAulaRead(
        id=p.id,
        sala_id=p.sala_id,
        sala_codigo=p.sala.codigo if p.sala else "sala",
        sala_nome=p.sala.nome if p.sala else "Sala",
        grade_horaria_id=p.grade_horaria_id,
        disciplina=effective_disc,
        turma_aula=effective_turma,
        horario_aula=horario_str,
        student_id=p.student_id,
        student_name=p.student.full_name if p.student else None,
        enrollment_code=p.student.enrollment_code if p.student else None,
        student_grade_class=p.student.grade_class if p.student else None,
        card_uid=p.card_uid,
        school_date=p.school_date,
        occurred_at=p.occurred_at,
        ingested_at=p.ingested_at,
        status=p.status,
        origem=p.origem,
        siga_sync_status=p.siga_sync_status,
        observacao=p.observacao,
        local_aula=getattr(p, "local_aula", None),
        professor_substituto=getattr(p, "professor_substituto", None),
        professor_titular=gr.professor_nome if gr else None,
    )


# ==============================================================================
# 1. Coleta Passiva de Leitores USB HID 125 kHz nas 14 Salas (X-Device-Token)
# ==============================================================================
@router.post("/salas/leitura", response_model=SalaReadingResponse)
async def ingest_sala_leitura(
    payload: SalaReadingInput | SalaBatchReadingInput,
    device: Annotated[Device, Depends(get_authenticated_classroom_source)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SalaReadingResponse:
    """
    Endpoint passivo acionado pelos 14 agentes `kiosk-sala/` (emuladores USB HID 125 kHz)
    sem exigir login de professor. Aceita leitura individual ou lote de recuperação offline.
    """
    if isinstance(payload, SalaReadingInput):
        readings = [payload]
    else:
        readings = []
        for ev in payload.events:
            resolved_sala = ev.sala_id if ev.sala_id is not None else payload.sala_id
            if resolved_sala is None:
                raise HTTPException(
                    status_code=422,
                    detail="Informe 'sala_id' no envelope do lote ou em cada item de 'events'.",
                )
            readings.append(
                SalaReadingInput(
                    sala_id=resolved_sala,
                    card_uid=ev.card_uid,
                    timestamp=ev.timestamp,
                    event_id=ev.event_id,
                    is_offline_sync=ev.is_offline_sync,
                    active_turma=ev.active_turma,
                    override_disciplina=ev.override_disciplina,
                    override_id=ev.override_id,
                    allow_other_classes=ev.allow_other_classes,
                    repeat_slots=ev.repeat_slots,
                    local_aula=ev.local_aula,
                    substitute_teacher=ev.substitute_teacher,
                )
            )

    try:
        return await ingest_classroom_readings(
            db,
            device=device,
            readings=readings,
            siga_dispatcher=enqueue_siga_sync_safe,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ==============================================================================
# 2. Gestão das 14 Salas de Aula (JWT)
# ==============================================================================
@router.get("/salas", response_model=list[SalaRead])
async def list_salas(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> list[SalaRead]:
    today = compute_school_date(datetime.now(UTC))
    salas = list((await db.execute(select(Sala).order_by(Sala.codigo.asc()))).scalars().all())

    grades_cnt_rows = (
        await db.execute(
            select(GradeHoraria.sala_id, func.count(GradeHoraria.id))
            .where(GradeHoraria.is_active.is_(True))
            .group_by(GradeHoraria.sala_id)
        )
    ).all()
    grades_map = {sid: cnt for sid, cnt in grades_cnt_rows}

    pres_cnt_rows = (
        await db.execute(
            select(PresencaAula.sala_id, func.count(PresencaAula.id))
            .where(
                PresencaAula.school_date == today,
                PresencaAula.status.in_([PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE]),
            )
            .group_by(PresencaAula.sala_id)
        )
    ).all()
    pres_map = {sid: cnt for sid, cnt in pres_cnt_rows}

    out: list[SalaRead] = []
    for s in salas:
        item = SalaRead.model_validate(s)
        item.grades_count = grades_map.get(s.id, 0)
        item.presencas_hoje = pres_map.get(s.id, 0)
        out.append(item)
    return out


@router.post("/salas", response_model=SalaRead, status_code=status.HTTP_201_CREATED)
async def create_sala(
    payload: SalaCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> SalaRead:
    code = payload.codigo.strip().lower()
    dup = (await db.execute(select(Sala).where(Sala.codigo == code))).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(status_code=409, detail=f"Já existe uma sala com código '{code}'.")

    sala = Sala(
        codigo=code,
        nome=payload.nome.strip(),
        turma_padrao=payload.turma_padrao.strip() if payload.turma_padrao else None,
        capacidade=payload.capacidade,
        leitor_usb_label=payload.leitor_usb_label.strip() if payload.leitor_usb_label else None,
        device_id=payload.device_id,
        is_active=payload.is_active,
    )
    db.add(sala)
    await db.commit()
    await db.refresh(sala)
    return SalaRead.model_validate(sala)


@router.post("/salas/seed-14", response_model=list[SalaRead])
async def seed_14_salas_endpoint(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    include_sample_schedules: bool = Query(default=False),
) -> list[SalaRead]:
    cfg = get_settings()
    hub_dev = (
        await db.execute(
            select(Device).where(Device.device_code == cfg.DEFAULT_CLASSROOM_DEVICE_ID)
        )
    ).scalar_one_or_none()
    salas = await seed_default_14_salas(
        db, default_device_id=hub_dev.id if hub_dev else None
    )
    if include_sample_schedules:
        await seed_demo_classroom_schedules(db, salas)
    await db.commit()
    return await list_salas(db=db, _=_)


@router.patch("/salas/{sala_id}", response_model=SalaRead)
async def update_sala(
    sala_id: int,
    payload: SalaUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> SalaRead:
    sala = (await db.execute(select(Sala).where(Sala.id == sala_id))).scalar_one_or_none()
    if sala is None:
        raise HTTPException(status_code=404, detail="Sala não encontrada.")

    if payload.nome is not None:
        sala.nome = payload.nome.strip()
    if payload.turma_padrao is not None:
        sala.turma_padrao = payload.turma_padrao.strip() or None
    if payload.capacidade is not None:
        sala.capacidade = payload.capacidade
    if payload.leitor_usb_label is not None:
        sala.leitor_usb_label = payload.leitor_usb_label.strip() or None
    if payload.device_id is not None:
        sala.device_id = payload.device_id
    if payload.is_active is not None:
        sala.is_active = payload.is_active

    await db.commit()
    await db.refresh(sala)
    return SalaRead.model_validate(sala)


# ==============================================================================
# 3. Gestão de Grade Horária das Salas (JWT)
# ==============================================================================
@router.get("/salas/grades", response_model=list[GradeHorariaRead])
async def list_grades_horarias(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    sala_id: int | None = Query(default=None),
    turma: str | None = Query(default=None),
    dia_semana: int | None = Query(default=None, ge=0, le=6),
) -> list[GradeHorariaRead]:
    stmt = select(GradeHoraria).options(selectinload(GradeHoraria.sala))
    if sala_id is not None:
        stmt = stmt.where(GradeHoraria.sala_id == sala_id)
    if turma and turma.strip():
        stmt = stmt.where(GradeHoraria.turma == turma.strip())
    if dia_semana is not None:
        stmt = stmt.where(GradeHoraria.dia_semana == dia_semana)

    stmt = stmt.order_by(GradeHoraria.dia_semana.asc(), GradeHoraria.hora_inicio.asc())
    rows = list((await db.execute(stmt)).scalars().all())
    rows.sort(
        key=lambda g: (
            g.dia_semana,
            pedagogical_sort_key(g.turma),
            g.hora_inicio,
        )
    )

    out: list[GradeHorariaRead] = []
    for g in rows:
        item = GradeHorariaRead.model_validate(g)
        item.sala_codigo = g.sala.codigo if g.sala else None
        item.sala_nome = g.sala.nome if g.sala else None
        out.append(item)
    return out


@router.post("/salas/grades", response_model=GradeHorariaRead, status_code=status.HTTP_201_CREATED)
async def create_grade_horaria(
    payload: GradeHorariaCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> GradeHorariaRead:
    sala = (await db.execute(select(Sala).where(Sala.id == payload.sala_id))).scalar_one_or_none()
    if sala is None:
        raise HTTPException(status_code=404, detail="Sala informada não existe.")

    if payload.hora_fim <= payload.hora_inicio:
        raise HTTPException(
            status_code=400, detail="hora_fim deve ser posterior a hora_inicio."
        )

    # Item 9: Se a disciplina for Informática, Artes ou GoMaker e a sala selecionada for
    # uma sala comum de turma, direciona automaticamente para o espaço respectivo!
    auto_space = space_for_discipline(payload.disciplina)
    if auto_space and sala.turma_padrao is not None:
        all_salas_res = await db.execute(select(Sala))
        salas_by_code = {s.codigo.strip().lower(): s for s in all_salas_res.scalars().all()}
        sala = await get_or_create_special_sala(db, salas_by_code, auto_space)

    # Item 11: Se professor_nome não foi preenchido, busca associação titular da turma+disciplina
    prof_clean = payload.professor_nome.strip() if payload.professor_nome else None
    if not prof_clean:
        prof_clean = await resolve_titular_professor(
            db, payload.turma.strip(), payload.disciplina.strip(), None
        )
    else:
        assoc = (
            await db.execute(
                select(ProfessorDisciplina).where(
                    ProfessorDisciplina.turma == payload.turma.strip(),
                    ProfessorDisciplina.disciplina == payload.disciplina.strip(),
                )
            )
        ).scalar_one_or_none()
        if assoc is None:
            db.add(
                ProfessorDisciplina(
                    turma=payload.turma.strip(),
                    disciplina=payload.disciplina.strip(),
                    professor_nome=prof_clean,
                )
            )

    grade = GradeHoraria(
        sala_id=sala.id,
        turma=payload.turma.strip(),
        disciplina=payload.disciplina.strip(),
        professor_nome=prof_clean,
        dia_semana=payload.dia_semana,
        hora_inicio=payload.hora_inicio,
        hora_fim=payload.hora_fim,
        tolerancia_antes_min=payload.tolerancia_antes_min,
        tolerancia_atraso_min=payload.tolerancia_atraso_min,
        siga_diario_id=payload.siga_diario_id.strip() if payload.siga_diario_id else None,
        siga_turma_id=payload.siga_turma_id.strip() if payload.siga_turma_id else None,
        is_active=payload.is_active,
    )
    db.add(grade)
    await db.commit()
    await db.refresh(grade)

    item = GradeHorariaRead.model_validate(grade)
    item.sala_codigo = sala.codigo
    item.sala_nome = sala.nome
    return item


@router.patch("/salas/grades/{grade_id}", response_model=GradeHorariaRead)
async def update_grade_horaria(
    grade_id: int,
    payload: GradeHorariaUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> GradeHorariaRead:
    grade = (
        await db.execute(
            select(GradeHoraria)
            .options(selectinload(GradeHoraria.sala))
            .where(GradeHoraria.id == grade_id)
        )
    ).scalar_one_or_none()
    if grade is None:
        raise HTTPException(status_code=404, detail="Horário de aula não encontrado.")

    for field_name in (
        "sala_id",
        "dia_semana",
        "hora_inicio",
        "hora_fim",
        "tolerancia_antes_min",
        "tolerancia_atraso_min",
        "is_active",
    ):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(grade, field_name, val)

    if payload.turma is not None:
        grade.turma = payload.turma.strip()
    if payload.disciplina is not None:
        grade.disciplina = payload.disciplina.strip()
    if payload.professor_nome is not None:
        grade.professor_nome = payload.professor_nome.strip() or None
    if payload.siga_diario_id is not None:
        grade.siga_diario_id = payload.siga_diario_id.strip() or None
    if payload.siga_turma_id is not None:
        grade.siga_turma_id = payload.siga_turma_id.strip() or None

    await db.commit()
    await db.refresh(grade)
    item = GradeHorariaRead.model_validate(grade)
    item.sala_codigo = grade.sala.codigo if grade.sala else None
    item.sala_nome = grade.sala.nome if grade.sala else None
    return item


@router.delete("/salas/grades/{grade_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_grade_horaria(
    grade_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> None:
    grade = (
        await db.execute(select(GradeHoraria).where(GradeHoraria.id == grade_id))
    ).scalar_one_or_none()
    if grade is None:
        raise HTTPException(status_code=404, detail="Horário de aula não encontrado.")
    await db.delete(grade)
    await db.commit()


# ==============================================================================
# 4. Auditoria de Presença por Aula & Cruzamento Portaria × Salas (JWT)
# ==============================================================================
@router.get("/salas/resumo", response_model=ClassroomSummaryResponse)
async def get_classroom_daily_summary(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    target_date: date | None = Query(default=None),
) -> ClassroomSummaryResponse:
    cfg = get_settings()
    eff_date = target_date or compute_school_date(datetime.now(UTC))
    # Dia da semana no calendário local
    weekday = eff_date.weekday()

    total_salas = (
        await db.scalar(select(func.count(Sala.id)).where(Sala.is_active.is_(True)))
    ) or 0
    total_grades_hoje = (
        await db.scalar(
            select(func.count(GradeHoraria.id)).where(
                GradeHoraria.dia_semana == weekday,
                GradeHoraria.is_active.is_(True),
            )
        )
    ) or 0

    pres_rows = list(
        (
            await db.execute(
                select(PresencaAula.status).where(PresencaAula.school_date == eff_date)
            )
        )
        .scalars()
        .all()
    )
    validas = sum(
        1 for st in pres_rows if st in (PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE)
    )
    atrasos = sum(1 for st in pres_rows if st == PresencaAulaStatus.LATE)
    sem_grade = sum(1 for st in pres_rows if st == PresencaAulaStatus.UNSCHEDULED_SLOT)

    siga_rows = list(
        (
            await db.execute(
                select(SyncSigaLog.status)
                .join(PresencaAula, SyncSigaLog.presenca_aula_id == PresencaAula.id)
                .where(PresencaAula.school_date == eff_date)
            )
        )
        .scalars()
        .all()
    )
    siga_pendentes = sum(
        1 for s in siga_rows if s in (SigaSyncStatus.PENDING, SigaSyncStatus.RETRYING)
    )
    siga_sincronizados = sum(
        1 for s in siga_rows if s in (SigaSyncStatus.SUCCESS, SigaSyncStatus.DRY_RUN)
    )
    siga_falhas = sum(1 for s in siga_rows if s == SigaSyncStatus.FAILED)

    missing_alerts = (
        await find_students_at_gate_but_missing_in_classrooms(db, eff_date)
        if current_user.role == "admin"
        else []
    )
    overdue_classes = (
        await find_overdue_classes_without_attendance(db, eff_date)
        if current_user.role == "admin"
        else []
    )

    return ClassroomSummaryResponse(
        school_date=eff_date,
        total_salas_ativas=total_salas,
        total_grades_hoje=total_grades_hoje,
        presencas_validas_hoje=validas,
        atrasos_hoje=atrasos,
        sem_grade_hoje=sem_grade,
        siga_pendentes=siga_pendentes,
        siga_sincronizados=siga_sincronizados,
        siga_falhas=siga_falhas,
        missing_in_classroom_alerts=missing_alerts,
        classes_without_attendance=overdue_classes,
    )


@router.get("/salas/presencas", response_model=list[PresencaAulaRead])
async def list_presencas_aula(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    school_date: date | None = Query(default=None),
    target_date: date | None = Query(default=None),
    sala_id: int | None = Query(default=None),
    turma: str | None = Query(default=None),
    grade_horaria_id: int | None = Query(default=None),
    status_filter: PresencaAulaStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[PresencaAulaRead]:
    eff_date = school_date or target_date or compute_school_date(datetime.now(UTC))
    stmt = (
        select(PresencaAula)
        .options(
            selectinload(PresencaAula.sala),
            selectinload(PresencaAula.grade_horaria),
            selectinload(PresencaAula.student),
        )
        .where(PresencaAula.school_date == eff_date)
    )
    if sala_id is not None:
        stmt = stmt.where(PresencaAula.sala_id == sala_id)
    if grade_horaria_id is not None:
        stmt = stmt.where(PresencaAula.grade_horaria_id == grade_horaria_id)
    if status_filter is not None:
        stmt = stmt.where(PresencaAula.status == status_filter)
    if turma and turma.strip():
        t_clean = turma.strip()
        stmt = stmt.outerjoin(Student, PresencaAula.student_id == Student.id).where(
            (Student.grade_class == t_clean) | (PresencaAula.turma_efetiva == t_clean)
        )

    stmt = stmt.order_by(PresencaAula.occurred_at.desc(), PresencaAula.id.desc()).limit(limit)
    rows = list((await db.execute(stmt)).scalars().all())
    return [_serialize_presenca(p) for p in rows]


@router.post(
    "/salas/presencas/manual",
    response_model=PresencaAulaRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_manual_classroom_attendance(
    payload: ManualClassroomAttendanceRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> PresencaAulaRead:
    sala = (await db.execute(select(Sala).where(Sala.id == payload.sala_id))).scalar_one_or_none()
    grade = (
        (
            await db.execute(
                select(GradeHoraria).where(GradeHoraria.id == payload.grade_horaria_id)
            )
        ).scalar_one_or_none()
        if payload.grade_horaria_id is not None
        else None
    )
    student = (
        await db.execute(select(Student).where(Student.id == payload.student_id))
    ).scalar_one_or_none()
    device = (await db.execute(select(Device).order_by(Device.id.asc()).limit(1))).scalar_one_or_none()

    if not sala or not student or not device:
        raise HTTPException(
            status_code=404,
            detail="Sala, Aluno ou Dispositivo não encontrado.",
        )
    if payload.grade_horaria_id is not None and grade is None:
        raise HTTPException(
            status_code=404,
            detail="Grade Horária informada não encontrada.",
        )

    override_clean = (
        payload.override_disciplina.strip()
        if payload.override_disciplina and payload.override_disciplina.strip()
        else None
    )
    local_code = normalize_local_code(payload.local_aula)
    gomaker_mode = local_code == "gomaker"
    if gomaker_mode:
        grade = None

    effective_disc = override_clean or (grade.disciplina if grade else None)
    if gomaker_mode and not effective_disc:
        effective_disc = "Atividade GoMaker"
    if grade is None and not effective_disc:
        raise HTTPException(
            status_code=400,
            detail="Horário fora da grade: selecione a disciplina da aula antes de registrar presença manual.",
        )

    effective_turma = (
        student.grade_class
        if gomaker_mode
        else (
            payload.active_turma.strip()
            if payload.active_turma and payload.active_turma.strip()
            else (grade.turma if grade else student.grade_class)
        )
    )

    # Resolver sala especial (Informática / Artes / GoMaker) e professor substituto
    presenca_sala = sala
    local_label: str | None = None
    obs_parts: list[str] = [payload.observacao.strip()] if payload.observacao and payload.observacao.strip() else []
    space_code = local_code or space_for_discipline(effective_disc)
    if space_code:
        all_salas_res = await db.execute(select(Sala))
        salas_by_code = {s.codigo.strip().lower(): s for s in all_salas_res.scalars().all()}
        space_sala = await get_or_create_special_sala(db, salas_by_code, space_code)
        local_label = SPECIAL_SPACES[space_code]
        if space_code == "gomaker" or space_for_discipline(effective_disc) == space_code:
            presenca_sala = space_sala
        else:
            obs_parts.append(f"Aula realizada na {local_label}")

    substitute = (payload.substitute_teacher or "").strip() or None
    if substitute:
        titular = await resolve_titular_professor(db, effective_turma, effective_disc, grade)
        if titular and titular.strip().lower() != substitute.lower():
            obs_parts.append(
                f"Professor(a) {titular} não estava presente; aula conduzida por {substitute}"
            )
        else:
            obs_parts.append(f"Aula conduzida pelo(a) professor(a) {substitute}")

    occ = payload.occurred_at or datetime.now(UTC)
    occ_utc = occ if occ.tzinfo else occ.replace(tzinfo=get_settings().school_tz).astimezone(UTC)
    school_dt = compute_school_date(occ_utc)

    dup_stmt = (
        select(PresencaAula)
        .options(
            selectinload(PresencaAula.sala),
            selectinload(PresencaAula.grade_horaria),
            selectinload(PresencaAula.student),
        )
        .where(
            PresencaAula.student_id == student.id,
            PresencaAula.school_date == school_dt,
            PresencaAula.status.in_([PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE]),
        )
    )
    if grade is not None:
        dup_stmt = dup_stmt.where(PresencaAula.grade_horaria_id == grade.id)
        if effective_disc:
            dup_stmt = dup_stmt.where(
                (PresencaAula.disciplina_efetiva == effective_disc)
                | (
                    PresencaAula.disciplina_efetiva.is_(None)
                    & (grade.disciplina == effective_disc)
                )
            )
    else:
        dup_stmt = dup_stmt.where(
            PresencaAula.grade_horaria_id.is_(None),
            PresencaAula.disciplina_efetiva == effective_disc,
        )

    existing = (await db.execute(dup_stmt.limit(1))).scalar_one_or_none()
    if existing is not None:
        return _serialize_presenca(existing)

    presenca = PresencaAula(
        sala_id=presenca_sala.id,
        grade_horaria_id=grade.id if grade else None,
        student_id=student.id,
        device_id=device.id,
        external_event_id=f"cls-manual-{uuid.uuid4().hex[:16]}",
        school_date=school_dt,
        raw_card_uid=student.card_uid or f"SEMCARTAO-{student.id:04d}",
        card_uid=student.card_uid or f"SEMCARTAO-{student.id:04d}",
        occurred_at=occ_utc,
        ingested_at=datetime.now(UTC),
        status=PresencaAulaStatus.PRESENT,
        origem=PresencaAulaOrigem.MANUAL_COORDENACAO,
        siga_sync_status=(
            SigaSyncStatus.PENDING if grade is not None else SigaSyncStatus.SKIPPED
        ),
        disciplina_efetiva=effective_disc,
        turma_efetiva=effective_turma,
        local_aula=local_label,
        professor_substituto=substitute,
        observacao=" | ".join(obs_parts) if obs_parts else None,
    )
    db.add(presenca)
    await db.flush()

    rep_log_ids: list[int] = []
    if payload.repeat_slots != 0 and grade is not None:
        _, rep_log_ids = await replicate_presence_to_following_slots(
            db,
            base=presenca,
            base_grade=grade,
            student=student,
            repeat_slots=payload.repeat_slots,
            effective_turma=effective_turma,
        )

    siga_log: SyncSigaLog | None = None
    if grade is not None:
        idem_key = build_siga_idempotency_key(
            school_dt,
            grade.id,
            student.id,
            effective_disciplina=effective_disc,
        )
        existing_siga = (
            await db.execute(
                select(SyncSigaLog).where(SyncSigaLog.idempotency_key == idem_key)
            )
        ).scalar_one_or_none()
        if existing_siga is None:
            siga_log = SyncSigaLog(
                idempotency_key=idem_key,
                presenca_aula_id=presenca.id,
                student_id=student.id,
                grade_horaria_id=grade.id,
                status=SigaSyncStatus.PENDING,
                attempts=0,
            )
            db.add(siga_log)

    await db.commit()

    if siga_log is not None:
        enqueue_siga_sync_safe(siga_log.id)
    for r_lid in rep_log_ids:
        enqueue_siga_sync_safe(r_lid)

    loaded = (
        await db.execute(
            select(PresencaAula)
            .options(
                selectinload(PresencaAula.sala),
                selectinload(PresencaAula.grade_horaria),
                selectinload(PresencaAula.student),
            )
            .where(PresencaAula.id == presenca.id)
        )
    ).scalar_one()
    return _serialize_presenca(loaded)


@router.delete(
    "/salas/presencas/{presenca_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def undo_classroom_attendance(
    presenca_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> Response:
    """
    Desfaz (remove) uma leitura/presença registrada por engano na chamada da sala,
    removendo também eventuais itens pendentes da fila SIGA vinculados a ela e
    liberando o aluno para nova leitura na aula correta.
    """
    presenca = (
        await db.execute(
            select(PresencaAula).where(PresencaAula.id == presenca_id)
        )
    ).scalar_one_or_none()
    if presenca is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Registro de presença não encontrado ou já desfeito.",
        )

    await db.delete(presenca)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ==============================================================================
# 5. Painel de Auditoria e Reenvio do SIGA Activesoft (JWT)
# ==============================================================================
@router.get("/siga/logs", response_model=list[SyncSigaLogRead])
async def list_siga_sync_logs(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    status_filter: SigaSyncStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=60, ge=1, le=300),
) -> list[SyncSigaLogRead]:
    stmt = (
        select(SyncSigaLog)
        .options(
            selectinload(SyncSigaLog.student),
            selectinload(SyncSigaLog.grade_horaria),
            selectinload(SyncSigaLog.presenca_aula),
        )
        .order_by(SyncSigaLog.created_at.desc(), SyncSigaLog.id.desc())
        .limit(limit)
    )
    if status_filter is not None:
        stmt = stmt.where(SyncSigaLog.status == status_filter)

    rows = list((await db.execute(stmt)).scalars().all())
    return [
        SyncSigaLogRead(
            id=row.id,
            idempotency_key=row.idempotency_key,
            presenca_aula_id=row.presenca_aula_id,
            student_id=row.student_id,
            student_name=row.student.full_name if row.student else "—",
            enrollment_code=row.student.enrollment_code if row.student else "—",
            grade_horaria_id=row.grade_horaria_id,
            turma=row.grade_horaria.turma if row.grade_horaria else "—",
            disciplina=row.grade_horaria.disciplina if row.grade_horaria else "—",
            school_date=row.presenca_aula.school_date,
            status=row.status,
            attempts=row.attempts,
            http_status=row.http_status,
            siga_endpoint=row.siga_endpoint,
            response_summary=row.response_summary,
            error_message=row.error_message,
            last_attempt_at=row.last_attempt_at,
            synced_at=row.synced_at,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.post("/siga/logs/{log_id}/retry", response_model=SyncSigaLogRead)
async def retry_siga_sync_log(
    log_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> SyncSigaLogRead:
    log_obj = await process_siga_sync_log(db, log_id, raise_on_retryable=False)
    if log_obj is None:
        raise HTTPException(status_code=404, detail="Log de sincronização SIGA não encontrado.")

    rows = await list_siga_sync_logs(db=db, _=_, status_filter=None, limit=300)
    matched = next((r for r in rows if r.id == log_id), None)
    if matched is None:
        raise HTTPException(status_code=404, detail="Log não encontrado após atualização.")
    return matched


# ==============================================================================
# 6. Exportação de Planilhas Formatadas (.XLSX) da Direção
# ==============================================================================
@router.get("/salas/export-chamada.xlsx")
async def export_chamada_salas_xlsx(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    target_date: date | None = Query(default=None),
    turma: str | None = Query(default=None),
) -> Response:
    eff_date = target_date or compute_school_date(datetime.now(UTC))
    stmt = (
        select(PresencaAula)
        .options(
            selectinload(PresencaAula.sala),
            selectinload(PresencaAula.grade_horaria),
            selectinload(PresencaAula.student),
        )
        .where(PresencaAula.school_date == eff_date)
    )
    if turma and turma.strip():
        t_clean = turma.strip()
        stmt = stmt.outerjoin(Student, PresencaAula.student_id == Student.id).where(
            (Student.grade_class == t_clean) | (PresencaAula.turma_efetiva == t_clean)
        )
    stmt = stmt.order_by(PresencaAula.occurred_at.asc(), PresencaAula.id.asc())
    rows = list((await db.execute(stmt)).scalars().all())

    xlsx_bytes = export_classroom_attendance_to_xlsx(
        rows, target_date=eff_date, turma_filter=turma.strip() if turma else None
    )
    filename = f"chamada_salas_ces_{eff_date.isoformat()}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/salas/export-turmas.xlsx")
async def export_frequencia_turmas_xlsx(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    target_date: date | None = Query(default=None),
) -> Response:
    eff_date = target_date or compute_school_date(datetime.now(UTC))
    presencas = list(
        (
            await db.execute(
                select(PresencaAula)
                .options(
                    selectinload(PresencaAula.grade_horaria),
                    selectinload(PresencaAula.student),
                )
                .where(PresencaAula.school_date == eff_date)
            )
        )
        .scalars()
        .all()
    )
    active_students = list(
        (await db.execute(select(Student).where(Student.is_active.is_(True)))).scalars().all()
    )
    salas = list((await db.execute(select(Sala))).scalars().all())
    missing_alerts = await find_students_at_gate_but_missing_in_classrooms(db, eff_date)
    missing_by_class: dict[str, int] = {}
    for al in missing_alerts:
        missing_by_class[al.grade_class] = missing_by_class.get(al.grade_class, 0) + 1

    xlsx_bytes = export_class_frequency_summary_to_xlsx(
        presencas=presencas,
        active_students=active_students,
        salas=salas,
        missing_alerts_by_class=missing_by_class,
        target_date=eff_date,
    )
    filename = f"frequencia_turmas_ces_{eff_date.isoformat()}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/siga/export-contingencia.xlsx")
async def export_siga_contingencia_xlsx(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    target_date: date | None = Query(default=None),
    turma: str | None = Query(default=None),
) -> Response:
    """
    Exporta planilha de contingência (.xlsx) com todas as presenças de sala salvas
    no banco que ainda não foram confirmadas no SIGA Activesoft, filtrável por dia e turma.
    """
    stmt = (
        select(SyncSigaLog)
        .options(
            selectinload(SyncSigaLog.student),
            selectinload(SyncSigaLog.grade_horaria),
            selectinload(SyncSigaLog.presenca_aula),
        )
        .where(
            SyncSigaLog.status.in_(
                [
                    SigaSyncStatus.PENDING,
                    SigaSyncStatus.RETRYING,
                    SigaSyncStatus.FAILED,
                    SigaSyncStatus.DRY_RUN,
                ]
            )
        )
        .order_by(SyncSigaLog.created_at.asc(), SyncSigaLog.id.asc())
    )
    if target_date is not None:
        stmt = stmt.join(PresencaAula, SyncSigaLog.presenca_aula_id == PresencaAula.id).where(
            PresencaAula.school_date == target_date
        )
    if turma and turma.strip():
        stmt = stmt.join(GradeHoraria, SyncSigaLog.grade_horaria_id == GradeHoraria.id).where(
            GradeHoraria.turma == turma.strip()
        )

    logs = list((await db.execute(stmt)).scalars().all())
    xlsx_bytes = export_siga_contingency_to_xlsx(
        logs,
        target_date=target_date,
        turma_filter=turma.strip() if turma and turma.strip() else None,
    )
    slug = target_date.isoformat() if target_date else "pendentes"
    filename = f"contingencia_siga_ces_{slug}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/siga/requeue-failed")
async def requeue_failed_siga_logs(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    target_date: date | None = Query(default=None),
    turma: str | None = Query(default=None),
) -> dict[str, int]:
    """
    Reenfileira em 1 clique as presenças com falha (`FAILED` / `RETRYING`)
    para nova tentativa automática no Celery (opcionalmente filtrado por dia e turma).
    """
    stmt = select(SyncSigaLog).where(
        SyncSigaLog.status.in_([SigaSyncStatus.FAILED, SigaSyncStatus.RETRYING])
    )
    if target_date is not None:
        stmt = stmt.join(PresencaAula, SyncSigaLog.presenca_aula_id == PresencaAula.id).where(
            PresencaAula.school_date == target_date
        )
    if turma and turma.strip():
        stmt = stmt.join(GradeHoraria, SyncSigaLog.grade_horaria_id == GradeHoraria.id).where(
            GradeHoraria.turma == turma.strip()
        )

    rows = list((await db.execute(stmt)).scalars().all())
    for log in rows:
        log.status = SigaSyncStatus.PENDING
        log.attempts = 0
        log.error_message = None
    await db.commit()

    for log in rows:
        enqueue_siga_sync_safe(log.id)

    return {"requeued": len(rows)}


# ==============================================================================
# 6. Associação Editável de Professores Titulares por Turma/Sala e Disciplina
# ==============================================================================
@router.get("/salas/professores", response_model=list[ProfessorDisciplinaItem])
async def list_professores_disciplinas(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
    turma: str | None = Query(default=None),
) -> list[ProfessorDisciplinaItem]:
    """
    Item 11: Lista os professores titulares associados a cada disciplina por turma,
    combinando a tabela `professores_disciplinas` com os horários cadastrados na `GradeHoraria`.
    """
    assoc_stmt = select(ProfessorDisciplina)
    grade_stmt = select(GradeHoraria).where(GradeHoraria.is_active.is_(True))
    if turma and turma.strip():
        t_clean = turma.strip()
        assoc_stmt = assoc_stmt.where(ProfessorDisciplina.turma == t_clean)
        grade_stmt = grade_stmt.where(GradeHoraria.turma == t_clean)

    assocs = list((await db.execute(assoc_stmt)).scalars().all())
    grades = list((await db.execute(grade_stmt)).scalars().all())

    merged: dict[tuple[str, str], dict[str, str | int | None]] = {}
    for g in grades:
        key = (g.turma, g.disciplina)
        entry = merged.setdefault(
            key,
            {
                "turma": g.turma,
                "disciplina": g.disciplina,
                "professor_nome": g.professor_nome,
                "aulas_semana": 0,
            },
        )
        entry["aulas_semana"] = int(entry["aulas_semana"] or 0) + 1
        if not entry["professor_nome"] and g.professor_nome:
            entry["professor_nome"] = g.professor_nome

    for a in assocs:
        key = (a.turma, a.disciplina)
        entry = merged.setdefault(
            key,
            {
                "turma": a.turma,
                "disciplina": a.disciplina,
                "professor_nome": a.professor_nome,
                "aulas_semana": 0,
            },
        )
        entry["professor_nome"] = a.professor_nome

    items = [
        ProfessorDisciplinaItem(
            turma=str(v["turma"]),
            disciplina=str(v["disciplina"]),
            professor_nome=str(v["professor_nome"]) if v["professor_nome"] else None,
            aulas_semana=int(v["aulas_semana"] or 0),
        )
        for v in merged.values()
    ]
    items.sort(key=lambda i: (pedagogical_sort_key(i.turma), i.disciplina.lower()))
    return items


@router.put("/salas/professores", response_model=ProfessorDisciplinaItem)
async def upsert_professor_disciplina(
    payload: ProfessorDisciplinaUpsert,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> ProfessorDisciplinaItem:
    """
    Item 11: Associa ou altera o professor titular de uma disciplina em uma turma/sala,
    atualizando opcionalmente todas as aulas correspondentes na `GradeHoraria`.
    """
    t_clean = payload.turma.strip()
    d_clean = payload.disciplina.strip()
    p_clean = payload.professor_nome.strip() if payload.professor_nome else ""

    assoc = (
        await db.execute(
            select(ProfessorDisciplina).where(
                ProfessorDisciplina.turma == t_clean,
                ProfessorDisciplina.disciplina == d_clean,
            )
        )
    ).scalar_one_or_none()

    if p_clean:
        if assoc is None:
            assoc = ProfessorDisciplina(
                turma=t_clean,
                disciplina=d_clean,
                professor_nome=p_clean,
            )
            db.add(assoc)
        else:
            assoc.professor_nome = p_clean
    elif assoc is not None:
        await db.delete(assoc)

    matching_grades = list(
        (
            await db.execute(
                select(GradeHoraria).where(
                    GradeHoraria.turma == t_clean,
                    GradeHoraria.disciplina == d_clean,
                )
            )
        )
        .scalars()
        .all()
    )
    if payload.apply_to_grades:
        for gr in matching_grades:
            gr.professor_nome = p_clean or None

    await db.commit()
    active_cnt = sum(1 for g in matching_grades if g.is_active)
    return ProfessorDisciplinaItem(
        turma=t_clean,
        disciplina=d_clean,
        professor_nome=p_clean or None,
        aulas_semana=active_cnt,
    )
