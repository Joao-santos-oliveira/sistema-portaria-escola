from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
import hashlib
import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters.base import ensure_utc_datetime
from app.core.card_utils import normalize_card_uid
from app.core.config import get_settings
from app.models import (
    AccessEvent,
    AccessEventType,
    Device,
    GradeHoraria,
    PresencaAula,
    PresencaAulaOrigem,
    PresencaAulaStatus,
    Sala,
    SigaSyncStatus,
    Student,
    SyncSigaLog,
    UnknownCardRead,
)
from app.schemas import (
    ClassroomLiveAlertStudent,
    SalaReadingInput,
    SalaReadingResponse,
    SalaReadingResultItem,
)
from app.services.access_engine import compute_school_date

logger = logging.getLogger(__name__)

# Catálogo padrão das 14 Salas de Aula da CES Sarom (equipadas com leitor USB HID 125 kHz)
DEFAULT_14_SALAS: list[tuple[str, str, str]] = [
    ("sala-01", "Sala 01 — Educação Infantil (1º Período)", "1º Período"),
    ("sala-02", "Sala 02 — Educação Infantil (2º Período)", "2º Período"),
    ("sala-03", "Sala 03 — 1º Ano EF", "1º Ano EF"),
    ("sala-04", "Sala 04 — 2º Ano EF", "2º Ano EF"),
    ("sala-05", "Sala 05 — 3º Ano EF", "3º Ano EF"),
    ("sala-06", "Sala 06 — 4º Ano EF", "4º Ano EF"),
    ("sala-07", "Sala 07 — 5º Ano EF", "5º Ano EF"),
    ("sala-08", "Sala 08 — 6º Ano EF", "6º Ano EF"),
    ("sala-09", "Sala 09 — 7º Ano EF", "7º Ano EF"),
    ("sala-10", "Sala 10 — 8º Ano EF", "8º Ano EF"),
    ("sala-11", "Sala 11 — 9º Ano EF", "9º Ano EF"),
    ("sala-12", "Sala 12 — 1º Ano EM", "1º Ano EM"),
    ("sala-13", "Sala 13 — 2º Ano EM", "2º Ano EM"),
    ("sala-14", "Sala 14 — 3º Ano EM", "3º Ano EM"),
]


def _build_classroom_event_id(
    sala_codigo: str, normalized_uid: str, occurred_at_utc: datetime
) -> str:
    iso_key = occurred_at_utc.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    seed = f"sala|{sala_codigo}|{normalized_uid}|{iso_key}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:26]
    return f"cls-{digest}"


def build_siga_idempotency_key(
    school_date: date,
    grade_horaria_id: int,
    student_id: int,
    *,
    effective_disciplina: str | None = None,
    override_id: str | None = None,
) -> str:
    base = f"siga:{school_date.isoformat()}:g{grade_horaria_id}:s{student_id}"
    if override_id and override_id.strip():
        return f"{base}:ov:{override_id.strip()}"
    if effective_disciplina and effective_disciplina.strip():
        disc_slug = hashlib.sha256(effective_disciplina.strip().lower().encode("utf-8")).hexdigest()[:8]
        return f"{base}:d:{disc_slug}"
    return base


def resolve_grade_for_reading(
    grades_of_day: Sequence[GradeHoraria],
    student_grade_class: str | None,
    occurred_local_dt: datetime,
) -> tuple[GradeHoraria | None, PresencaAulaStatus]:
    """
    Resolve automaticamente a aula vigente na `GradeHoraria` de uma sala no momento
    em que o aluno aproxima o cartão do leitor USB HID 125 kHz (sem login de professor).

    Regras de resolução:
    1. Considera todas as aulas ativas naquela sala e dia da semana cuja janela
       `[hora_inicio - tolerancia_antes_min, hora_fim]` contenha `occurred_local_dt`.
    2. Se múltiplas janelas se sobrepuserem (ex.: transição entre 1ª e 2ª aula),
       prioriza:
       a) aula cuja `turma` coincide com `student_grade_class`;
       b) aula cujo `hora_inicio` está mais próximo de `occurred_local_dt`.
    3. Se nenhuma aula estiver vigente naquele horário -> `(None, UNSCHEDULED_SLOT)`.
    4. Se houver aula vigente, mas de turma diferente da turma do aluno ->
       `(grade, CLASS_MISMATCH)`.
    5. Se a turma coincidir:
       - `occurred_local_dt <= hora_inicio + tolerancia_atraso_min` -> `PRESENT`;
       - caso contrário (até `hora_fim`) -> `LATE`.
    """
    base_day = occurred_local_dt.date()
    tz = occurred_local_dt.tzinfo

    candidates: list[tuple[int, float, GradeHoraria]] = []
    norm_student_cls = (student_grade_class or "").strip().lower()

    for gr in grades_of_day:
        if not gr.is_active:
            continue
        start_dt = datetime.combine(base_day, gr.hora_inicio, tzinfo=tz)
        end_dt = datetime.combine(base_day, gr.hora_fim, tzinfo=tz)
        if end_dt <= start_dt:
            end_dt += timedelta(days=1)

        window_open = start_dt - timedelta(minutes=max(0, gr.tolerancia_antes_min))
        if window_open <= occurred_local_dt <= end_dt:
            same_class_rank = (
                0 if norm_student_cls and gr.turma.strip().lower() == norm_student_cls else 1
            )
            distance_to_start = abs((occurred_local_dt - start_dt).total_seconds())
            candidates.append((same_class_rank, distance_to_start, gr))

    if not candidates:
        return None, PresencaAulaStatus.UNSCHEDULED_SLOT

    candidates.sort(key=lambda item: (item[0], item[1], item[2].id))
    chosen = candidates[0][2]

    if norm_student_cls and chosen.turma.strip().lower() != norm_student_cls:
        return chosen, PresencaAulaStatus.CLASS_MISMATCH

    chosen_start = datetime.combine(base_day, chosen.hora_inicio, tzinfo=tz)
    late_cutoff = chosen_start + timedelta(minutes=max(0, chosen.tolerancia_atraso_min))
    if occurred_local_dt <= late_cutoff:
        return chosen, PresencaAulaStatus.PRESENT
    return chosen, PresencaAulaStatus.LATE


async def _record_unknown_card_in_sala(
    db: AsyncSession,
    *,
    normalized_uid: str,
    raw_uid: str,
    source_code: str,
    occurred_at: datetime,
) -> None:
    res = await db.execute(
        select(UnknownCardRead).where(UnknownCardRead.card_uid == normalized_uid)
    )
    rec = res.scalar_one_or_none()
    if rec is None:
        db.add(
            UnknownCardRead(
                card_uid=normalized_uid,
                raw_card_uid=raw_uid,
                device_code=source_code,
                read_count=1,
                first_seen_at=occurred_at,
                last_seen_at=occurred_at,
                resolved_student_id=None,
            )
        )
    else:
        rec.read_count += 1
        rec.raw_card_uid = raw_uid
        rec.device_code = source_code
        occ_utc = occurred_at if occurred_at.tzinfo else occurred_at.replace(tzinfo=UTC)
        last_utc = (
            rec.last_seen_at
            if rec.last_seen_at.tzinfo
            else rec.last_seen_at.replace(tzinfo=UTC)
        )
        if occ_utc >= last_utc:
            rec.last_seen_at = occ_utc
        rec.resolved_student_id = None
    await db.flush()


async def seed_default_14_salas(
    db: AsyncSession, default_device_id: int | None = None
) -> list[Sala]:
    """
    Cria de forma idempotente as 14 salas padrão (`sala-01` .. `sala-14`) caso ainda não existam.
    """
    existing_res = await db.execute(select(Sala))
    by_code = {s.codigo: s for s in existing_res.scalars().all()}

    created_or_all: list[Sala] = []
    for idx, (codigo, nome, turma) in enumerate(DEFAULT_14_SALAS, start=1):
        sala = by_code.get(codigo)
        if sala is None:
            sala = Sala(
                codigo=codigo,
                nome=nome,
                turma_padrao=turma,
                capacidade=35,
                leitor_usb_label=f"Leitor USB HID 125kHz #{idx:02d}",
                device_id=default_device_id,
                is_active=True,
            )
            db.add(sala)
            by_code[codigo] = sala
        created_or_all.append(sala)

    await db.flush()
    return created_or_all


async def seed_demo_classroom_schedules(db: AsyncSession, salas: Sequence[Sala]) -> None:
    """
    Em ambiente de desenvolvimento, cria horários padrão matutinos (Seg a Sex) caso a tabela
    `grades_horarias` esteja vazia, facilitando testes imediatos das 14 salas.
    """
    existing_grade = (await db.execute(select(GradeHoraria.id).limit(1))).scalar_one_or_none()
    if existing_grade is not None:
        return

    sample_slots = [
        (time(7, 0), time(7, 50), "Língua Portuguesa", "Profª. Ana Paula"),
        (time(7, 50), time(8, 40), "Matemática", "Prof. Marcos Vinícius"),
        (time(8, 40), time(9, 30), "Ciências / Natureza", "Profª. Juliana"),
        (time(9, 45), time(10, 35), "História & Cooperativismo", "Prof. Eduardo"),
        (time(10, 35), time(11, 25), "Geografia", "Profª. Camila"),
        (time(11, 25), time(12, 15), "Inglês", "Profª. Beatriz"),
    ]
    for sala in salas:
        if not sala.turma_padrao:
            continue
        for weekday in range(5):  # Segunda (0) a Sexta (4)
            for idx, (h_ini, h_fim, disc, prof) in enumerate(sample_slots, start=1):
                db.add(
                    GradeHoraria(
                        sala_id=sala.id,
                        turma=sala.turma_padrao,
                        disciplina=disc,
                        professor_nome=prof,
                        dia_semana=weekday,
                        hora_inicio=h_ini,
                        hora_fim=h_fim,
                        tolerancia_antes_min=10,
                        tolerancia_atraso_min=15,
                        siga_diario_id=f"SIGA-1435-{sala.codigo.upper()}-D{weekday+1}-A{idx}",
                        siga_turma_id=sala.turma_padrao,
                        is_active=True,
                    )
                )
    await db.flush()


async def ingest_classroom_readings(
    db: AsyncSession,
    *,
    device: Device,
    readings: Sequence[SalaReadingInput],
    siga_dispatcher: Callable[[int], None] | None = None,
) -> SalaReadingResponse:
    """
    Processa leituras passivas dos leitores USB HID 125 kHz das 14 salas de aula:
    1. Normaliza cada `card_uid` via `normalize_card_uid()`.
    2. Valida a sala (`codigo` ex: `'sala-01'` ou `id` inteiro).
    3. Garante dupla idempotência:
       - Por `(device_id, external_event_id)` (retry de rede / buffer offline do `kiosk-sala`);
       - Por `(student_id, grade_horaria_id, school_date)` (múltiplos toques do aluno na mesma aula).
    4. Resolve a aula vigente na `GradeHoraria` e classifica `PRESENT`, `LATE`,
       `CLASS_MISMATCH`, `UNSCHEDULED_SLOT`, `UNKNOWN_CARD` ou `IGNORED_INACTIVE`.
    5. Quando a presença é válida (`PRESENT` ou `LATE`), cria o `SyncSigaLog` idempotente e
       dispara a sincronização assíncrona no Celery com o SIGA Activesoft.
    """
    settings = get_settings()
    now_utc = datetime.now(UTC)

    # Pré-carregar todas as salas ativas para lookup rápido por código ou ID
    salas_res = await db.execute(select(Sala))
    all_salas = list(salas_res.scalars().all())
    salas_by_code = {s.codigo.strip().lower(): s for s in all_salas}
    salas_by_id = {s.id: s for s in all_salas}

    results: list[SalaReadingResultItem] = []
    siga_log_ids_to_dispatch: list[int] = []
    registered_count = 0
    duplicates_count = 0

    for item in readings:
        # Resolver Sala
        sala: Sala | None = None
        if isinstance(item.sala_id, int) or str(item.sala_id).strip().isdigit():
            sid_int = int(str(item.sala_id).strip())
            sala = salas_by_id.get(sid_int) or salas_by_code.get(f"sala-{sid_int:02d}")
        if sala is None:
            sala = salas_by_code.get(str(item.sala_id).strip().lower())

        if sala is None or not sala.is_active:
            raise ValueError(f"Sala '{item.sala_id}' não encontrada ou inativa.")

        norm_uid = normalize_card_uid(item.card_uid)
        occ_utc = ensure_utc_datetime(item.timestamp)
        occ_local = occ_utc.astimezone(settings.school_tz)
        school_dt = compute_school_date(occ_utc)
        weekday = occ_local.weekday()

        ext_id = (
            item.event_id.strip()
            if item.event_id and item.event_id.strip()
            else _build_classroom_event_id(sala.codigo, norm_uid, occ_utc)
        )

        # 1. Idempotência de transporte: mesmo (device_id, external_event_id)
        existing_ev = (
            await db.execute(
                select(PresencaAula).where(
                    PresencaAula.device_id == device.id,
                    PresencaAula.external_event_id == ext_id,
                )
            )
        ).scalar_one_or_none()

        if existing_ev is not None:
            duplicates_count += 1
            st_existing = (
                (await db.execute(select(Student).where(Student.id == existing_ev.student_id)))
                .scalar_one_or_none()
                if existing_ev.student_id
                else None
            )
            gr_existing = (
                (
                    await db.execute(
                        select(GradeHoraria).where(GradeHoraria.id == existing_ev.grade_horaria_id)
                    )
                ).scalar_one_or_none()
                if existing_ev.grade_horaria_id
                else None
            )
            results.append(
                SalaReadingResultItem(
                    external_event_id=ext_id,
                    sala_codigo=sala.codigo,
                    card_uid=norm_uid,
                    result_status="already_processed_event",
                    attendance_status=existing_ev.status,
                    presenca_id=existing_ev.id,
                    student_id=existing_ev.student_id,
                    student_name=st_existing.full_name if st_existing else None,
                    student_grade_class=st_existing.grade_class if st_existing else None,
                    grade_horaria_id=existing_ev.grade_horaria_id,
                    disciplina=(
                        existing_ev.disciplina_efetiva
                        or (gr_existing.disciplina if gr_existing else None)
                    ),
                    occurred_at=existing_ev.occurred_at,
                    siga_queued=False,
                    detail="Evento já processado anteriormente (idempotência de rede).",
                )
            )
            continue

        # Buscar aluno pelo UID normalizado
        student = (
            await db.execute(select(Student).where(Student.card_uid == norm_uid))
        ).scalar_one_or_none()

        lag_sec = (now_utc - occ_utc).total_seconds()
        origem = (
            PresencaAulaOrigem.OFFLINE_SYNC
            if (item.is_offline_sync or lag_sec > 120)
            else PresencaAulaOrigem.USB_HID_SALA
        )

        # Carregar grade horária ativa da sala naquele dia da semana
        grades_day = list(
            (
                await db.execute(
                    select(GradeHoraria).where(
                        GradeHoraria.sala_id == sala.id,
                        GradeHoraria.dia_semana == weekday,
                        GradeHoraria.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )

        matched_grade: GradeHoraria | None = None
        att_status: PresencaAulaStatus
        obs_notes: list[str] = []
        result_detail: str | None = None

        if student is None:
            att_status = PresencaAulaStatus.UNKNOWN_CARD
            await _record_unknown_card_in_sala(
                db,
                normalized_uid=norm_uid,
                raw_uid=item.card_uid.strip(),
                source_code=f"{device.device_code}:{sala.codigo}",
                occurred_at=occ_utc,
            )
        elif not student.is_active:
            att_status = PresencaAulaStatus.IGNORED_INACTIVE
        else:
            target_turma = (
                item.active_turma.strip()
                if item.active_turma and item.active_turma.strip()
                else student.grade_class
            )
            matched_grade, att_status = resolve_grade_for_reading(
                grades_day, target_turma, occ_local
            )

            # Se estiver fora do horário da grade (ex.: 17h / contraturno / reposição),
            # mas o professor selecionou explicitamente a disciplina da aula,
            # registra presença válida NESSA disciplina sem puxar matéria errada da manhã!
            if (
                att_status == PresencaAulaStatus.UNSCHEDULED_SLOT
                and item.override_disciplina
                and item.override_disciplina.strip()
            ):
                att_status = PresencaAulaStatus.PRESENT

            # Validação explícita contra a turma ativa selecionada no terminal da sala
            if (
                item.active_turma
                and item.active_turma.strip()
                and student.grade_class.strip().lower() != item.active_turma.strip().lower()
            ):
                if item.allow_other_classes:
                    obs_notes.append(
                        f"Exceção permitida: aluno do {student.grade_class} em aula do {item.active_turma.strip()}"
                    )
                    if att_status == PresencaAulaStatus.CLASS_MISMATCH:
                        att_status = PresencaAulaStatus.PRESENT
                else:
                    att_status = PresencaAulaStatus.CLASS_MISMATCH
                    result_detail = (
                        f"{student.full_name} não pertence ao {item.active_turma.strip()} "
                        f"— turma cadastrada: {student.grade_class}"
                    )
                    obs_notes.append(result_detail)

        override_clean = (
            item.override_disciplina.strip()
            if item.override_disciplina and item.override_disciplina.strip()
            else None
        )
        effective_disc = override_clean or (
            matched_grade.disciplina if matched_grade else None
        )
        effective_turma = (
            item.active_turma.strip()
            if item.active_turma and item.active_turma.strip()
            else (
                matched_grade.turma
                if matched_grade
                else (student.grade_class if student else None)
            )
        )

        # 2. Idempotência funcional por aula/disciplina/dia: evita duplicar presença
        #    tanto em aulas regulares da grade quanto em aulas extras/substituições.
        if (
            student is not None
            and att_status in (PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE)
            and (matched_grade is not None or effective_disc is not None)
        ):
            dup_stmt = select(PresencaAula).where(
                PresencaAula.student_id == student.id,
                PresencaAula.school_date == school_dt,
                PresencaAula.status.in_(
                    [PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE]
                ),
            )
            if matched_grade is not None:
                dup_stmt = dup_stmt.where(
                    PresencaAula.grade_horaria_id == matched_grade.id
                )
                if effective_disc:
                    dup_stmt = dup_stmt.where(
                        (PresencaAula.disciplina_efetiva == effective_disc)
                        | (
                            PresencaAula.disciplina_efetiva.is_(None)
                            & (matched_grade.disciplina == effective_disc)
                        )
                    )
            else:
                dup_stmt = dup_stmt.where(
                    PresencaAula.grade_horaria_id.is_(None),
                    PresencaAula.disciplina_efetiva == effective_disc,
                )

            existing_class_att = (await db.execute(dup_stmt.limit(1))).scalar_one_or_none()

            if existing_class_att is not None:
                duplicates_count += 1
                sala.last_read_at = now_utc
                device.last_seen_at = now_utc
                results.append(
                    SalaReadingResultItem(
                        external_event_id=ext_id,
                        sala_codigo=sala.codigo,
                        card_uid=norm_uid,
                        result_status="already_registered",
                        attendance_status=existing_class_att.status,
                        presenca_id=existing_class_att.id,
                        student_id=student.id,
                        student_name=student.full_name,
                        student_grade_class=student.grade_class,
                        grade_horaria_id=matched_grade.id if matched_grade else None,
                        disciplina=effective_disc,
                        occurred_at=existing_class_att.occurred_at,
                        siga_queued=False,
                        detail=(
                            f"Presença já registrada nesta aula ({effective_disc or 'atual'}) hoje."
                        ),
                    )
                )
                continue

        should_queue_siga = bool(
            student is not None
            and matched_grade is not None
            and att_status in (PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE)
        )

        if override_clean:
            if matched_grade and override_clean != matched_grade.disciplina:
                obs_notes.append(
                    f"Disciplina alterada manualmente para {override_clean}"
                )
            elif matched_grade is None:
                obs_notes.append(
                    f"Aula fora do horário padrão da grade ({override_clean})"
                )

        presenca = PresencaAula(
            sala_id=sala.id,
            grade_horaria_id=matched_grade.id if matched_grade else None,
            student_id=student.id if student else None,
            device_id=device.id,
            external_event_id=ext_id,
            school_date=school_dt,
            raw_card_uid=item.card_uid.strip(),
            card_uid=norm_uid,
            occurred_at=occ_utc,
            ingested_at=now_utc,
            status=att_status,
            origem=origem,
            siga_sync_status=(
                SigaSyncStatus.PENDING if should_queue_siga else SigaSyncStatus.SKIPPED
            ),
            disciplina_efetiva=effective_disc,
            turma_efetiva=effective_turma,
            observacao=" | ".join(obs_notes) if obs_notes else None,
        )
        db.add(presenca)
        await db.flush()
        registered_count += 1

        siga_queued_now = False
        if should_queue_siga and student is not None and matched_grade is not None:
            idem_key = build_siga_idempotency_key(
                school_dt,
                matched_grade.id,
                student.id,
                effective_disciplina=effective_disc,
                override_id=item.override_id,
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
                    grade_horaria_id=matched_grade.id,
                    status=SigaSyncStatus.PENDING,
                    attempts=0,
                )
                db.add(siga_log)
                await db.flush()
                siga_log_ids_to_dispatch.append(siga_log.id)
                siga_queued_now = True

        sala.last_read_at = now_utc
        device.last_seen_at = now_utc
        if origem == PresencaAulaOrigem.OFFLINE_SYNC:
            device.last_synced_at = now_utc

        results.append(
            SalaReadingResultItem(
                external_event_id=ext_id,
                sala_codigo=sala.codigo,
                card_uid=norm_uid,
                result_status="registered",
                attendance_status=att_status,
                presenca_id=presenca.id,
                student_id=student.id if student else None,
                student_name=student.full_name if student else None,
                student_grade_class=student.grade_class if student else None,
                grade_horaria_id=matched_grade.id if matched_grade else None,
                disciplina=effective_disc,
                occurred_at=occ_utc,
                siga_queued=siga_queued_now,
                detail=result_detail,
            )
        )

    await db.commit()

    if siga_dispatcher is not None:
        for log_id in siga_log_ids_to_dispatch:
            siga_dispatcher(log_id)

    return SalaReadingResponse(
        total_received=len(readings),
        registered=registered_count,
        duplicates_skipped=duplicates_count,
        siga_queued_count=len(siga_log_ids_to_dispatch),
        results=results,
    )


async def find_students_at_gate_but_missing_in_classrooms(
    db: AsyncSession, target_date: date
) -> list[ClassroomLiveAlertStudent]:
    """
    Cruza os eventos da Portaria (`AccessEvent`) com as leituras das 14 Salas (`PresencaAula`):
    retorna os alunos que estão DENTRO da escola na data (último evento de portaria == ENTRY),
    mas ainda não registraram presença válida em nenhuma sala de aula na data!
    """
    gate_stmt = (
        select(AccessEvent)
        .where(
            AccessEvent.school_date == target_date,
            AccessEvent.event_type.in_([AccessEventType.ENTRY, AccessEventType.EXIT]),
        )
        .order_by(AccessEvent.occurred_at.asc(), AccessEvent.id.asc())
    )
    gate_events = list((await db.execute(gate_stmt)).scalars().all())

    inside_entry_by_student: dict[int, datetime] = {}
    for ev in gate_events:
        if ev.student_id is None:
            continue
        if ev.event_type == AccessEventType.ENTRY:
            inside_entry_by_student[ev.student_id] = ev.occurred_at
        elif ev.event_type == AccessEventType.EXIT:
            inside_entry_by_student.pop(ev.student_id, None)

    if not inside_entry_by_student:
        return []

    seen_in_class_stmt = select(PresencaAula.student_id).where(
        PresencaAula.school_date == target_date,
        PresencaAula.student_id.in_(list(inside_entry_by_student.keys())),
        PresencaAula.status.in_([PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE]),
    )
    seen_ids = set((await db.execute(seen_in_class_stmt)).scalars().all())

    missing_ids = [sid for sid in inside_entry_by_student if sid not in seen_ids]
    if not missing_ids:
        return []

    students_res = await db.execute(
        select(Student).where(Student.id.in_(missing_ids), Student.is_active.is_(True))
    )
    alerts = [
        ClassroomLiveAlertStudent(
            student_id=st.id,
            full_name=st.full_name,
            enrollment_code=st.enrollment_code,
            grade_class=st.grade_class,
            gate_entered_at=inside_entry_by_student[st.id],
        )
        for st in students_res.scalars().all()
    ]
    alerts.sort(key=lambda a: (a.grade_class, a.full_name))
    return alerts
