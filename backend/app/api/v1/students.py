import csv
import io
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, require_admin_user
from app.core.card_utils import normalize_card_uid
from app.core.database import get_db
from app.core.school_classes import (
    SCHOOL_STAGE_CATALOG,
    STANDARD_CLASSES_ORDERED,
    pedagogical_sort_key,
)
from app.models import Guardian, Student, UnknownCardRead, User
from app.schemas import (
    BindCardRequest,
    CsvImportSummary,
    GuardianCreate,
    GuardianRead,
    GuardianUpdate,
    StudentCreate,
    StudentRead,
    StudentUpdate,
    UnknownCardReadSchema,
)

router = APIRouter(prefix="/students", tags=["Alunos, Cartões & Responsáveis"])


async def _load_student_with_guardians(db: AsyncSession, student_id: int) -> Student:
    stmt = (
        select(Student)
        .options(selectinload(Student.guardians))
        .where(Student.id == student_id)
    )
    res = await db.execute(stmt)
    student = res.scalar_one_or_none()
    if student is None:
        raise HTTPException(status_code=404, detail="Aluno não encontrado.")
    return student


async def _resolve_unknown_card_entry(
    db: AsyncSession, normalized_uid: str, student_id: int
) -> None:
    res = await db.execute(
        select(UnknownCardRead).where(UnknownCardRead.card_uid == normalized_uid)
    )
    unknown = res.scalar_one_or_none()
    if unknown:
        unknown.resolved_student_id = student_id


@router.get("", response_model=list[StudentRead])
async def list_students(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    search: str | None = Query(default=None, description="Busca por nome, matrícula ou UID"),
    grade_class: str | None = Query(default=None, description="Filtrar por turma"),
    is_active: bool | None = Query(default=None),
    has_card: bool | None = Query(default=None),
) -> list[StudentRead]:
    stmt = select(Student).options(selectinload(Student.guardians))

    if search and search.strip():
        q = f"%{search.strip()}%"
        conditions = [
            Student.full_name.ilike(q),
            Student.enrollment_code.ilike(q),
            Student.card_uid.ilike(q),
        ]
        try:
            norm = normalize_card_uid(search.strip())
            conditions.append(Student.card_uid == norm)
        except ValueError:
            pass
        stmt = stmt.where(or_(*conditions))

    if grade_class and grade_class.strip():
        stmt = stmt.where(Student.grade_class == grade_class.strip())

    if is_active is not None:
        stmt = stmt.where(Student.is_active.is_(is_active))

    if has_card is True:
        stmt = stmt.where(Student.card_uid.is_not(None))
    elif has_card is False:
        stmt = stmt.where(Student.card_uid.is_(None))

    stmt = stmt.order_by(Student.full_name.asc())
    result = await db.execute(stmt)
    rows = list(result.scalars().all())
    rows.sort(key=lambda s: (pedagogical_sort_key(s.grade_class), s.full_name.lower()))

    out = [StudentRead.model_validate(s) for s in rows]
    if current_user.role != "admin":
        # Terminais de sala não recebem dados de responsáveis, telefones nem observações privadas
        for item in out:
            item.guardians = []
            item.notes = None
    return out


@router.get("/classes", response_model=list[str])
async def list_grade_classes(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(get_current_user)],
) -> list[str]:
    stmt = select(Student.grade_class).distinct()
    res = await db.execute(stmt)
    db_classes = [c.strip() for c in res.scalars().all() if c and c.strip()]
    merged = set(STANDARD_CLASSES_ORDERED) | set(db_classes)
    return sorted(merged, key=pedagogical_sort_key)


@router.get("/class-catalog")
async def get_school_class_catalog(
    _: Annotated[User, Depends(get_current_user)],
) -> list[dict[str, object]]:
    return SCHOOL_STAGE_CATALOG


@router.get("/unknown-cards", response_model=list[UnknownCardReadSchema])
async def list_recent_unknown_cards(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    unresolved_only: bool = Query(default=True),
    limit: int = Query(default=20, ge=1, le=100),
) -> list[UnknownCardReadSchema]:
    stmt = select(UnknownCardRead)
    if unresolved_only:
        stmt = stmt.where(UnknownCardRead.resolved_student_id.is_(None))
    stmt = stmt.order_by(UnknownCardRead.last_seen_at.desc()).limit(limit)
    res = await db.execute(stmt)
    return [UnknownCardReadSchema.model_validate(u) for u in res.scalars().all()]


@router.post("", response_model=StudentRead, status_code=status.HTTP_201_CREATED)
async def create_student(
    payload: StudentCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> StudentRead:
    enrollment = payload.enrollment_code.strip()
    dup_enr = await db.execute(select(Student).where(Student.enrollment_code == enrollment))
    if dup_enr.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Já existe aluno cadastrado com a matrícula '{enrollment}'.",
        )

    normalized_uid: str | None = None
    if payload.card_uid and payload.card_uid.strip():
        try:
            normalized_uid = normalize_card_uid(payload.card_uid)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        dup_card = await db.execute(select(Student).where(Student.card_uid == normalized_uid))
        holder = dup_card.scalar_one_or_none()
        if holder:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cartão '{normalized_uid}' já está vinculado ao aluno {holder.full_name}.",
            )

    student = Student(
        full_name=payload.full_name.strip(),
        enrollment_code=enrollment,
        grade_class=payload.grade_class.strip(),
        card_uid=normalized_uid,
        is_active=payload.is_active,
        notify_guardians=payload.notify_guardians,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(student)
    await db.flush()

    if normalized_uid:
        await _resolve_unknown_card_entry(db, normalized_uid, student.id)

    await db.commit()
    loaded = await _load_student_with_guardians(db, student.id)
    return StudentRead.model_validate(loaded)


@router.get("/{student_id}", response_model=StudentRead)
async def get_student(
    student_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> StudentRead:
    student = await _load_student_with_guardians(db, student_id)
    return StudentRead.model_validate(student)


@router.patch("/{student_id}", response_model=StudentRead)
async def update_student(
    student_id: int,
    payload: StudentUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> StudentRead:
    student = await _load_student_with_guardians(db, student_id)

    if payload.enrollment_code is not None:
        enrollment = payload.enrollment_code.strip()
        dup = await db.execute(
            select(Student).where(
                Student.enrollment_code == enrollment,
                Student.id != student_id,
            )
        )
        if dup.scalar_one_or_none():
            raise HTTPException(
                status_code=409,
                detail=f"Matrícula '{enrollment}' já pertence a outro aluno.",
            )
        student.enrollment_code = enrollment

    if payload.full_name is not None:
        student.full_name = payload.full_name.strip()

    if payload.grade_class is not None:
        student.grade_class = payload.grade_class.strip()

    if payload.clear_card:
        student.card_uid = None
    elif payload.card_uid is not None:
        if not payload.card_uid.strip():
            student.card_uid = None
        else:
            try:
                norm_uid = normalize_card_uid(payload.card_uid)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            dup_card = await db.execute(
                select(Student).where(
                    Student.card_uid == norm_uid,
                    Student.id != student_id,
                )
            )
            holder = dup_card.scalar_one_or_none()
            if holder:
                raise HTTPException(
                    status_code=409,
                    detail=f"Cartão '{norm_uid}' já está vinculado ao aluno {holder.full_name}.",
                )
            student.card_uid = norm_uid
            await _resolve_unknown_card_entry(db, norm_uid, student.id)

    if payload.is_active is not None:
        student.is_active = payload.is_active

    if payload.notify_guardians is not None:
        student.notify_guardians = payload.notify_guardians

    if payload.notes is not None:
        student.notes = payload.notes.strip() or None

    await db.commit()
    loaded = await _load_student_with_guardians(db, student.id)
    return StudentRead.model_validate(loaded)


@router.post("/{student_id}/bind-card", response_model=StudentRead)
async def bind_card_to_student(
    student_id: int,
    payload: BindCardRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> StudentRead:
    student = await _load_student_with_guardians(db, student_id)
    try:
        norm_uid = normalize_card_uid(payload.card_uid)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    dup_card = await db.execute(
        select(Student).where(Student.card_uid == norm_uid, Student.id != student_id)
    )
    holder = dup_card.scalar_one_or_none()
    if holder:
        raise HTTPException(
            status_code=409,
            detail=f"Cartão '{norm_uid}' já está vinculado ao aluno {holder.full_name}.",
        )

    student.card_uid = norm_uid
    await _resolve_unknown_card_entry(db, norm_uid, student.id)
    await db.commit()
    loaded = await _load_student_with_guardians(db, student.id)
    return StudentRead.model_validate(loaded)


@router.delete("/{student_id}/unbind-card", response_model=StudentRead)
async def unbind_card_from_student(
    student_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> StudentRead:
    student = await _load_student_with_guardians(db, student_id)
    student.card_uid = None
    await db.commit()
    loaded = await _load_student_with_guardians(db, student.id)
    return StudentRead.model_validate(loaded)


@router.post("/import-csv", response_model=CsvImportSummary)
async def import_students_csv(
    file: Annotated[UploadFile, File(...)],
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> CsvImportSummary:
    """
    Importa/atualiza alunos em lote via CSV (delimitador `,` ou `;`).
    Colunas aceitas (case-insensitive, português ou inglês):
    - `nome` / `full_name`
    - `matricula` / `enrollment_code`
    - `turma` / `grade_class`
    - `cartao` / `card_uid` (opcional)
    - `responsavel` / `guardian_name` (opcional)
    - `telefone` / `guardian_phone` (opcional)
    """
    raw_bytes = await file.read()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")

    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise HTTPException(status_code=400, detail="Arquivo CSV vazio.")

    delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)

    created = 0
    updated = 0
    errors: list[str] = []

    def _pick(row: dict, *keys: str) -> str:
        lowered = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
        for key in keys:
            if key in lowered and lowered[key]:
                return lowered[key]
        return ""

    for idx, row in enumerate(reader, start=2):
        full_name = _pick(row, "nome", "full_name", "aluno", "name")
        enrollment = _pick(row, "matricula", "matrícula", "enrollment_code", "ra", "codigo")
        grade_class = _pick(row, "turma", "serie", "série", "grade_class", "class")
        raw_card = _pick(row, "cartao", "cartão", "card_uid", "uid", "rfid")
        guardian_name = _pick(row, "responsavel", "responsável", "guardian_name")
        guardian_phone = _pick(row, "telefone", "celular", "guardian_phone", "phone")

        if not full_name or not enrollment or not grade_class:
            errors.append(
                f"Linha {idx}: campos obrigatórios ausentes (nome, matricula, turma)."
            )
            continue

        norm_uid: str | None = None
        if raw_card:
            try:
                norm_uid = normalize_card_uid(raw_card)
            except ValueError as exc:
                errors.append(f"Linha {idx} ({enrollment}): UID inválido '{raw_card}' ({exc}).")
                continue

        existing_res = await db.execute(
            select(Student)
            .options(selectinload(Student.guardians))
            .where(Student.enrollment_code == enrollment)
        )
        student = existing_res.scalar_one_or_none()

        if norm_uid:
            card_clash_stmt = select(Student).where(Student.card_uid == norm_uid)
            if student:
                card_clash_stmt = card_clash_stmt.where(Student.id != student.id)
            clash = (await db.execute(card_clash_stmt)).scalar_one_or_none()
            if clash:
                errors.append(
                    f"Linha {idx} ({enrollment}): cartão '{norm_uid}' já usado por {clash.full_name}."
                )
                continue

        is_new_student = student is None
        if is_new_student:
            student = Student(
                full_name=full_name,
                enrollment_code=enrollment,
                grade_class=grade_class,
                card_uid=norm_uid,
                is_active=True,
                notify_guardians=bool(guardian_name and guardian_phone),
            )
            db.add(student)
            await db.flush()
            created += 1
        else:
            student.full_name = full_name
            student.grade_class = grade_class
            if norm_uid:
                student.card_uid = norm_uid
            updated += 1

        if norm_uid:
            await _resolve_unknown_card_entry(db, norm_uid, student.id)

        if guardian_name and guardian_phone:
            existing_guardians = [] if is_new_student else list(student.guardians)
            has_same_phone = any(g.phone == guardian_phone for g in existing_guardians)
            if not has_same_phone:
                db.add(
                    Guardian(
                        student_id=student.id,
                        full_name=guardian_name,
                        relationship_type="Responsável",
                        phone=guardian_phone,
                        receive_notifications=True,
                    )
                )

    await db.commit()
    return CsvImportSummary(created=created, updated=updated, errors=errors)


# ==============================================================================
# Guardians CRUD
# ==============================================================================
@router.post("/guardians", response_model=GuardianRead, status_code=status.HTTP_201_CREATED)
async def create_guardian(
    payload: GuardianCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> GuardianRead:
    st_count = await db.scalar(
        select(func.count()).select_from(Student).where(Student.id == payload.student_id)
    )
    if not st_count:
        raise HTTPException(status_code=404, detail="Aluno não encontrado para vincular responsável.")

    guardian = Guardian(
        student_id=payload.student_id,
        full_name=payload.full_name.strip(),
        relationship_type=payload.relationship_type.strip(),
        phone=payload.phone.strip(),
        email=payload.email.strip() if payload.email else None,
        receive_notifications=payload.receive_notifications,
    )
    db.add(guardian)
    await db.commit()
    await db.refresh(guardian)
    return GuardianRead.model_validate(guardian)


@router.patch("/guardians/{guardian_id}", response_model=GuardianRead)
async def update_guardian(
    guardian_id: int,
    payload: GuardianUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> GuardianRead:
    res = await db.execute(select(Guardian).where(Guardian.id == guardian_id))
    guardian = res.scalar_one_or_none()
    if guardian is None:
        raise HTTPException(status_code=404, detail="Responsável não encontrado.")

    if payload.full_name is not None:
        guardian.full_name = payload.full_name.strip()
    if payload.relationship_type is not None:
        guardian.relationship_type = payload.relationship_type.strip()
    if payload.phone is not None:
        guardian.phone = payload.phone.strip()
    if payload.email is not None:
        guardian.email = payload.email.strip() or None
    if payload.receive_notifications is not None:
        guardian.receive_notifications = payload.receive_notifications

    await db.commit()
    await db.refresh(guardian)
    return GuardianRead.model_validate(guardian)


@router.delete("/guardians/{guardian_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_guardian(
    guardian_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> None:
    res = await db.execute(select(Guardian).where(Guardian.id == guardian_id))
    guardian = res.scalar_one_or_none()
    if guardian is None:
        raise HTTPException(status_code=404, detail="Responsável não encontrado.")
    await db.delete(guardian)
    await db.commit()
