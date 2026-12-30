from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
import hashlib
import logging
import re
import unicodedata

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
    ProfessorDisciplina,
    Sala,
    SigaSyncStatus,
    Student,
    SyncSigaLog,
    UnknownCardRead,
)
from app.schemas import (
    ClassroomLiveAlertStudent,
    ClassWithoutAttendanceAlert,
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


# Espaços compartilhados da escola (não são salas de turma)
SPECIAL_SPACES: dict[str, str] = {
    "gomaker": "GoMaker (Reuniões e Atividades Extraclasse)",
    "sala-informatica": "Sala de Informática",
    "sala-artes": "Sala de Artes",
}
_SPACE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "gomaker": ("gomaker", "go maker"),
    "sala-informatica": ("informatica",),
    "sala-artes": ("artes",),
}


def _fold(text: str | None) -> str:
    raw = unicodedata.normalize("NFKD", (text or "").strip().lower())
    return "".join(ch for ch in raw if not unicodedata.combining(ch))


def normalize_local_code(raw: str | None) -> str | None:
    """Converte o texto do seletor 'Local da aula' em um código de espaço especial."""
    folded = _fold(raw)
    if not folded or folded in ("turma", "sala-turma", "padrao", "default"):
        return None
    for code, kws in _SPACE_KEYWORDS.items():
        if folded == code or any(kw in folded for kw in kws):
            return code
    return None


def space_for_discipline(disciplina: str | None) -> str | None:
    """Informática/Artes/GoMaker vão automaticamente para o espaço respectivo."""
    folded = _fold(disciplina)
    if not folded:
        return None
    if "gomaker" in folded or "go maker" in folded:
        return "gomaker"
    if "inform" in folded:
        return "sala-informatica"
    if re.search(r"\barte", folded):
        return "sala-artes"
    return None


async def get_or_create_special_sala(
    db: AsyncSession, salas_by_code: dict[str, Sala], code: str
) -> Sala:
    existing = salas_by_code.get(code)
    if existing is not None:
        return existing
    for sala in salas_by_code.values():
        if any(kw in _fold(sala.nome) or kw in _fold(sala.codigo) for kw in _SPACE_KEYWORDS[code]):
            salas_by_code[code] = sala
            return sala
    sala = Sala(codigo=code, nome=SPECIAL_SPACES[code], turma_padrao=None, is_active=True)
    db.add(sala)
    await db.flush()
    salas_by_code[code] = sala
    return sala


async def resolve_titular_professor(
    db: AsyncSession, turma: str | None, disciplina: str | None, grade: GradeHoraria | None
) -> str | None:
    if turma and disciplina:
        assoc = (
            await db.execute(
                select(ProfessorDisciplina.professor_nome).where(
                    ProfessorDisciplina.turma == turma,
                    ProfessorDisciplina.disciplina == disciplina,
                )
            )
        ).scalar_one_or_none()
        if assoc:
            return assoc
    return grade.professor_nome if grade is not None else None


async def replicate_presence_to_following_slots(
    db: AsyncSession,
    *,
    base: PresencaAula,
    base_grade: GradeHoraria,
    student: Student,
    repeat_slots: int,
    effective_turma: str | None,
) -> tuple[int, list[int]]:
    """
    Chamada repetida: replica a presença nas próximas N aulas da mesma turma no dia
    (`repeat_slots=-1` => todas as aulas restantes). Cada aula usa a disciplina da sua
    própria grade e entra na fila do SIGA com chave idempotente própria.
    """
    if repeat_slots == 0:
        return 0, []
    stmt = (
        select(GradeHoraria)
        .where(
            GradeHoraria.turma == base_grade.turma,
            GradeHoraria.dia_semana == base_grade.dia_semana,
            GradeHoraria.is_active.is_(True),
            GradeHoraria.hora_inicio >= base_grade.hora_fim,
        )
        .order_by(GradeHoraria.hora_inicio.asc(), GradeHoraria.id.asc())
    )
    following = list((await db.execute(stmt)).scalars().all())
    if repeat_slots > 0:
        following = following[:repeat_slots]

    created = 0
    log_ids: list[int] = []
    base_label = base.disciplina_efetiva or base_grade.disciplina
    base_hour = base_grade.hora_inicio.strftime("%H:%M")
    for gr in following:
        already = (
            await db.execute(
                select(PresencaAula.id).where(
                    PresencaAula.student_id == student.id,
                    PresencaAula.school_date == base.school_date,
                    PresencaAula.grade_horaria_id == gr.id,
                    PresencaAula.status.in_(
                        [PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE]
                    ),
                ).limit(1)
            )
        ).scalar_one_or_none()
        if already is not None:
            continue
        rep = PresencaAula(
            sala_id=gr.sala_id,
            grade_horaria_id=gr.id,
            student_id=student.id,
            device_id=base.device_id,
            external_event_id=f"{base.external_event_id}#r{gr.id}"[:160],
            school_date=base.school_date,
            raw_card_uid=base.raw_card_uid,
            card_uid=base.card_uid,
            occurred_at=base.occurred_at,
            ingested_at=base.ingested_at,
            status=PresencaAulaStatus.PRESENT,
            origem=base.origem,
            siga_sync_status=SigaSyncStatus.PENDING,
            disciplina_efetiva=gr.disciplina,
            turma_efetiva=effective_turma or gr.turma,
            observacao=f"Chamada repetida da aula de {base_label} ({base_hour})",
        )
        db.add(rep)
        await db.flush()
        created += 1
        idem = build_siga_idempotency_key(
            base.school_date, gr.id, student.id, effective_disciplina=gr.disciplina
        )
        dup_log = (
            await db.execute(select(SyncSigaLog.id).where(SyncSigaLog.idempotency_key == idem))
        ).scalar_one_or_none()
        if dup_log is None:
            log = SyncSigaLog(
                idempotency_key=idem,
                presenca_aula_id=rep.id,
                student_id=student.id,
                grade_horaria_id=gr.id,
                status=SigaSyncStatus.PENDING,
                attempts=0,
            )
            db.add(log)
            await db.flush()
            log_ids.append(log.id)
    return created, log_ids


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
        clock_skew_note: str | None = None
        if not item.is_offline_sync and abs((now_utc - occ_utc).total_seconds()) > 120:
            skew_min = int(round(abs((now_utc - occ_utc).total_seconds()) / 60))
            occ_utc = now_utc
            clock_skew_note = (
                f"Horário ajustado pelo servidor (relógio do PC divergia em ~{skew_min} min)"
            )

        occ_local = occ_utc.astimezone(settings.school_tz)
        school_dt = compute_school_date(occ_utc)
        weekday = occ_local.weekday()
        local_code = normalize_local_code(item.local_aula)
        repeat_n = int(getattr(item, "repeat_slots", 0) or 0)
        substitute = (item.substitute_teacher or "").strip() or None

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

        # Carregar grade horária ativa do dia (da sala OU da turma ativa, cobrindo aulas em Informática/Artes)
        active_turma_clean = (item.active_turma or "").strip()
        grades_stmt = select(GradeHoraria).where(
            GradeHoraria.dia_semana == weekday,
            GradeHoraria.is_active.is_(True),
        )
        if active_turma_clean:
            grades_stmt = grades_stmt.where(
                (GradeHoraria.sala_id == sala.id)
                | (GradeHoraria.turma == active_turma_clean)
            )
        else:
            grades_stmt = grades_stmt.where(GradeHoraria.sala_id == sala.id)

        grades_day = list((await db.execute(grades_stmt)).scalars().all())

        matched_grade: GradeHoraria | None = None
        att_status: PresencaAulaStatus
        obs_notes: list[str] = [clock_skew_note] if clock_skew_note else []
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

        # GoMaker (reuniões/atividades extraclasse): multi-turma, sem grade e sem SIGA
        gomaker_mode = bool(local_code == "gomaker" and student is not None and student.is_active)
        if gomaker_mode:
            matched_grade = None
            att_status = PresencaAulaStatus.PRESENT
            obs_notes = []
            result_detail = None

        effective_disc = override_clean or (
            matched_grade.disciplina if matched_grade else None
        )
        if gomaker_mode and not effective_disc:
            effective_disc = "Atividade GoMaker"
        effective_turma = (
            student.grade_class
            if gomaker_mode and student is not None
            else (
                item.active_turma.strip()
                if item.active_turma and item.active_turma.strip()
                else (
                    matched_grade.turma
                    if matched_grade
                    else (student.grade_class if student else None)
                )
            )
        )

        # Local da aula: Informática/Artes/GoMaker (automático pela disciplina ou escolhido)
        presenca_sala = sala
        local_label: str | None = None
        if student is not None and student.is_active:
            space_code = local_code or space_for_discipline(effective_disc)
            if space_code:
                space_sala = await get_or_create_special_sala(db, salas_by_code, space_code)
                local_label = SPECIAL_SPACES[space_code]
                if space_code == "gomaker" or space_for_discipline(effective_disc) == space_code:
                    presenca_sala = space_sala
                else:
                    obs_notes.append(f"Aula realizada na {local_label}")
            if substitute:
                titular = await resolve_titular_professor(
                    db, effective_turma, effective_disc, matched_grade
                )
                if titular and _fold(titular) != _fold(substitute):
                    obs_notes.append(
                        f"Professor(a) {titular} não estava presente; "
                        f"aula conduzida por {substitute}"
                    )
                else:
                    obs_notes.append(f"Aula conduzida pelo(a) professor(a) {substitute}")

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
                replicated_dup = 0
                if (
                    repeat_n != 0
                    and matched_grade is not None
                    and att_status in (PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE)
                ):
                    replicated_dup, dup_log_ids = await replicate_presence_to_following_slots(
                        db,
                        base=existing_class_att,
                        base_grade=matched_grade,
                        student=student,
                        repeat_slots=repeat_n,
                        effective_turma=effective_turma,
                    )
                    siga_log_ids_to_dispatch.extend(dup_log_ids)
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
                        replicated_slots=replicated_dup,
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
            sala_id=presenca_sala.id,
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
            local_aula=local_label,
            professor_substituto=substitute,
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

        replicated_now = 0
        if (
            repeat_n != 0
            and matched_grade is not None
            and student is not None
            and att_status in (PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE)
        ):
            replicated_now, rep_log_ids = await replicate_presence_to_following_slots(
                db,
                base=presenca,
                base_grade=matched_grade,
                student=student,
                repeat_slots=repeat_n,
                effective_turma=effective_turma,
            )
            siga_log_ids_to_dispatch.extend(rep_log_ids)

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
                replicated_slots=replicated_now,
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


async def find_overdue_classes_without_attendance(
    db: AsyncSession,
    target_date: date,
    *,
    reference_utc: datetime | None = None,
) -> list[ClassWithoutAttendanceAlert]:
    """
    Item 5: Alerta para a Direção quando uma aula prevista para `target_date` já
    ultrapassou o tempo completo da aula (`now > hora_fim`) sem nenhuma leitura
    válida registrada na turma/horário (quando há alunos ativos na turma).
    """
    settings = get_settings()
    now_utc = reference_utc or datetime.now(UTC)
    now_local = now_utc.astimezone(settings.school_tz)
    school_today = compute_school_date(now_utc)

    # Para datas futuras não há aula encerrada
    if target_date > school_today:
        return []

    weekday = target_date.weekday()
    grades_stmt = (
        select(GradeHoraria, Sala)
        .outerjoin(Sala, GradeHoraria.sala_id == Sala.id)
        .where(
            GradeHoraria.dia_semana == weekday,
            GradeHoraria.is_active.is_(True),
        )
        .order_by(GradeHoraria.hora_inicio.asc(), GradeHoraria.turma.asc())
    )
    grade_rows = (await db.execute(grades_stmt)).all()
    if not grade_rows:
        return []

    # Presenças válidas registradas na data por grade_horaria_id e por (turma, disciplina)
    pres_stmt = select(
        PresencaAula.grade_horaria_id,
        PresencaAula.turma_efetiva,
        PresencaAula.disciplina_efetiva,
    ).where(
        PresencaAula.school_date == target_date,
        PresencaAula.status.in_([PresencaAulaStatus.PRESENT, PresencaAulaStatus.LATE]),
    )
    pres_rows = (await db.execute(pres_stmt)).all()
    attended_grade_ids = {gid for gid, _, _ in pres_rows if gid is not None}
    attended_turma_disc = {
        ((t or "").strip().lower(), (d or "").strip().lower())
        for _, t, d in pres_rows
        if t and d
    }

    # Alunos presentes na portaria na data por turma (para enriquecer o alerta)
    gate_stmt = (
        select(AccessEvent.student_id, Student.grade_class)
        .join(Student, AccessEvent.student_id == Student.id)
        .where(
            AccessEvent.school_date == target_date,
            AccessEvent.event_type == AccessEventType.ENTRY,
            Student.is_active.is_(True),
        )
    )
    gate_students_by_turma: dict[str, set[int]] = {}
    for st_id, gr_cls in (await db.execute(gate_stmt)).all():
        if st_id and gr_cls:
            gate_students_by_turma.setdefault(gr_cls, set()).add(st_id)

    # Contagem de alunos ativos por turma (ignora turmas vazias sem alunos cadastrados)
    active_by_turma: dict[str, int] = {}
    for gr_cls, st_id in (
        await db.execute(
            select(Student.grade_class, Student.id).where(Student.is_active.is_(True))
        )
    ).all():
        active_by_turma[gr_cls] = active_by_turma.get(gr_cls, 0) + 1

    # Professores titulares customizados
    prof_map: dict[tuple[str, str], str] = {}
    for p_turma, p_disc, p_nome in (
        await db.execute(
            select(
                ProfessorDisciplina.turma,
                ProfessorDisciplina.disciplina,
                ProfessorDisciplina.professor_nome,
            )
        )
    ).all():
        prof_map[(p_turma, p_disc)] = p_nome

    overdue_alerts: list[ClassWithoutAttendanceAlert] = []
    for gr, sala_obj in grade_rows:
        if active_by_turma.get(gr.turma, 0) == 0:
            continue

        end_local = datetime.combine(
            target_date, gr.hora_fim, tzinfo=settings.school_tz
        )
        # Só alerta quando o tempo total da aula já foi excedido!
        if target_date == school_today and now_local <= end_local:
            continue

        if gr.id in attended_grade_ids:
            continue
        if (gr.turma.strip().lower(), gr.disciplina.strip().lower()) in attended_turma_disc:
            continue

        mins_overdue = (
            max(1, int((now_local - end_local).total_seconds() // 60))
            if target_date == school_today
            else 0
        )
        prof_name = prof_map.get((gr.turma, gr.disciplina)) or gr.professor_nome

        overdue_alerts.append(
            ClassWithoutAttendanceAlert(
                grade_horaria_id=gr.id,
                turma=gr.turma,
                disciplina=gr.disciplina,
                professor_nome=prof_name,
                sala_nome=sala_obj.nome if sala_obj else None,
                hora_inicio=gr.hora_inicio.strftime("%H:%M"),
                hora_fim=gr.hora_fim.strftime("%H:%M"),
                minutes_overdue=mins_overdue,
                students_at_gate=len(gate_students_by_turma.get(gr.turma, set())),
            )
        )

    return overdue_alerts
