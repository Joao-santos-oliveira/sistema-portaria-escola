from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.card_utils import normalize_card_uid
from app.core.config import get_settings
from app.core.security import hash_device_token, hash_password
from app.models import Device, Guardian, Student, User
from app.services.access_engine import get_or_create_system_settings
from app.services.classroom_engine import (
    seed_default_14_salas,
    seed_demo_classroom_schedules,
)


DEMO_STUDENTS = [
    ("Alice Canastra Melo", "CES-2026-001", "1º Período", "0005432101", "Mariana Melo", "(37) 99911-0101"),
    ("Davi Lucca Ferreira", "CES-2026-002", "2º Ano EF", "0005432102", "Roberto Ferreira", "(37) 99911-0102"),
    ("Sofia Mendes Costa", "CES-2026-003", "5º Ano EF", "0005432103", "Patrícia Costa", "(37) 99911-0103"),
    ("Lucas Gabriel Oliveira", "CES-2026-004", "6º Ano EF", "0005432104", "Carlos Oliveira", "(37) 99911-0104"),
    ("Helena Ribeiro Silveira", "CES-2026-005", "8º Ano EF", "0005432105", "Fernanda Silveira", "(37) 99911-0105"),
    ("Miguel Augusto Castro", "CES-2026-006", "1º Ano EM", "0005432106", "Juliana Castro", "(37) 99911-0106"),
    ("Laura Beatriz Rezende", "CES-2026-007", "2º Ano EM", "0005432107", "Eduardo Rezende", "(37) 99911-0107"),
    ("Arthur Canastra Faria", "CES-2026-008", "3º Ano EM", None, "Camila Faria", "(37) 99911-0108"),
]


async def bootstrap_initial_data(db: AsyncSession, seed_demo_students: bool = True) -> None:
    """
    Garante que o usuário administrador padrão, o leitor RFID padrão da portaria
    e as configurações do sistema existam na inicialização do container.
    """
    settings = get_settings()
    await get_or_create_system_settings(db)

    admin_email = settings.DEFAULT_ADMIN_EMAIL.strip().lower()
    user_res = await db.execute(select(User).where(User.email == admin_email))
    if user_res.scalar_one_or_none() is None:
        db.add(
            User(
                email=admin_email,
                full_name=settings.DEFAULT_ADMIN_NAME,
                hashed_password=hash_password(settings.DEFAULT_ADMIN_PASSWORD),
                role="admin",
                is_active=True,
            )
        )

    sala_email = settings.DEFAULT_CLASSROOM_USER_EMAIL.strip().lower()
    sala_user_res = await db.execute(select(User).where(User.email == sala_email))
    if sala_user_res.scalar_one_or_none() is None:
        db.add(
            User(
                email=sala_email,
                full_name=settings.DEFAULT_CLASSROOM_USER_NAME,
                hashed_password=hash_password(settings.DEFAULT_CLASSROOM_USER_PASSWORD),
                role="sala",
                is_active=True,
            )
        )

    dev_res = await db.execute(
        select(Device).where(Device.device_code == settings.DEFAULT_DEVICE_ID)
    )
    if dev_res.scalar_one_or_none() is None:
        db.add(
            Device(
                device_code=settings.DEFAULT_DEVICE_ID,
                name=settings.DEFAULT_DEVICE_NAME,
                location="Portaria Principal - Instituto Ellos / CES",
                adapter_type=settings.DEFAULT_DEVICE_ADAPTER,
                api_token_hash=hash_device_token(settings.DEFAULT_DEVICE_TOKEN),
                is_active=True,
            )
        )

    classroom_dev_res = await db.execute(
        select(Device).where(Device.device_code == settings.DEFAULT_CLASSROOM_DEVICE_ID)
    )
    classroom_dev = classroom_dev_res.scalar_one_or_none()
    if classroom_dev is None:
        classroom_dev = Device(
            device_code=settings.DEFAULT_CLASSROOM_DEVICE_ID,
            name=settings.DEFAULT_CLASSROOM_DEVICE_NAME,
            location="14 Salas de Aula (USB HID 125 kHz)",
            adapter_type="generic_webhook",
            api_token_hash=hash_device_token(settings.DEFAULT_CLASSROOM_DEVICE_TOKEN),
            is_active=True,
        )
        db.add(classroom_dev)
        await db.flush()

    if seed_demo_students and settings.APP_ENV == "development":
        salas = await seed_default_14_salas(db, default_device_id=classroom_dev.id)
        await seed_demo_classroom_schedules(db, salas)
        student_count = await db.scalar(select(func.count()).select_from(Student)) or 0
        if student_count == 0:
            for name, enrollment, grade, raw_card, g_name, g_phone in DEMO_STUDENTS:
                st = Student(
                    full_name=name,
                    enrollment_code=enrollment,
                    grade_class=grade,
                    card_uid=normalize_card_uid(raw_card) if raw_card else None,
                    is_active=True,
                    notify_guardians=False,
                )
                db.add(st)
                await db.flush()
                db.add(
                    Guardian(
                        student_id=st.id,
                        full_name=g_name,
                        relationship_type="Responsável",
                        phone=g_phone,
                        receive_notifications=True,
                    )
                )

    await db.commit()
