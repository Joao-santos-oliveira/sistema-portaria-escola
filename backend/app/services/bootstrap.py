from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.card_utils import normalize_card_uid
from app.core.config import get_settings
from app.core.security import hash_device_token, hash_password
from app.models import Device, Guardian, Student, User
from app.services.access_engine import get_or_create_system_settings


DEMO_STUDENTS = [
    ("Ana Clara Ferreira", "CES-2026-001", "6º Ano A", "0005432101", "Mariana Ferreira", "(37) 99911-0101"),
    ("Lucas Gabriel Oliveira", "CES-2026-002", "6º Ano A", "0005432102", "Roberto Oliveira", "(37) 99911-0102"),
    ("Sofia Mendes Costa", "CES-2026-003", "7º Ano A", "0005432103", "Patrícia Costa", "(37) 99911-0103"),
    ("Pedro Henrique Alves", "CES-2026-004", "7º Ano A", "0005432104", "Carlos Alves", "(37) 99911-0104"),
    ("Helena Ribeiro Silveira", "CES-2026-005", "8º Ano A", "0005432105", "Fernanda Silveira", "(37) 99911-0105"),
    ("Miguel Augusto Castro", "CES-2026-006", "8º Ano A", "0005432106", "Juliana Castro", "(37) 99911-0106"),
    ("Laura Beatriz Rezende", "CES-2026-007", "9º Ano A", "0005432107", "Eduardo Rezende", "(37) 99911-0107"),
    ("Arthur Canastra Faria", "CES-2026-008", "9º Ano A", None, "Camila Faria", "(37) 99911-0108"),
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

    if seed_demo_students and settings.APP_ENV == "development":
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
