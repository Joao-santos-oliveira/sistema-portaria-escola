from datetime import UTC, datetime
import json
import logging

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.security import compute_webhook_signature
from app.models import AccessEvent, AccessEventType, NotificationLog, NotificationStatus, Student
from app.services.access_engine import get_or_create_system_settings

logger = logging.getLogger(__name__)


async def deliver_event_notifications(
    db: AsyncSession,
    access_event_id: int,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    """
    Processa e envia avisos de movimentação via Webhook configurável (ex.: gateway WhatsApp/SMS)
    para todos os responsáveis ativos do aluno vinculado ao evento.
    Retorna a quantidade de envios bem-sucedidos.
    """
    settings_cfg = get_settings()
    sys_settings = await get_or_create_system_settings(db)

    if not sys_settings.notifications_enabled or not sys_settings.webhook_url.strip():
        return 0

    stmt = (
        select(AccessEvent)
        .options(
            selectinload(AccessEvent.student).selectinload(Student.guardians),
            selectinload(AccessEvent.device),
        )
        .execution_options(populate_existing=True)
        .where(AccessEvent.id == access_event_id)
    )
    res = await db.execute(stmt)
    event = res.scalar_one_or_none()

    if event is None or event.student is None:
        return 0

    student = event.student
    if not student.is_active or not student.notify_guardians:
        return 0

    if event.event_type == AccessEventType.ENTRY and not sys_settings.notify_on_entry:
        return 0
    if event.event_type == AccessEventType.EXIT and not sys_settings.notify_on_exit:
        return 0
    if event.event_type not in (AccessEventType.ENTRY, AccessEventType.EXIT):
        return 0

    eligible_guardians = [g for g in student.guardians if g.receive_notifications]
    if not eligible_guardians:
        return 0

    occ_utc = event.occurred_at if event.occurred_at.tzinfo else event.occurred_at.replace(tzinfo=UTC)
    occ_local = occ_utc.astimezone(settings_cfg.school_tz)
    movement_label = "ENTRADA" if event.event_type == AccessEventType.ENTRY else "SAÍDA"

    sent_count = 0
    async with httpx.AsyncClient(
        timeout=settings_cfg.NOTIFICATION_TIMEOUT_SECONDS,
        transport=transport,
    ) as client:
        for guardian in eligible_guardians:
            # Evitar reenvio duplicado para o mesmo (access_event_id, guardian_id) já SENT
            existing_stmt = select(NotificationLog).where(
                NotificationLog.access_event_id == event.id,
                NotificationLog.guardian_id == guardian.id,
            )
            existing_res = await db.execute(existing_stmt)
            log_entry = existing_res.scalar_one_or_none()
            if log_entry and log_entry.status == NotificationStatus.SENT:
                continue

            if log_entry is None:
                log_entry = NotificationLog(
                    access_event_id=event.id,
                    guardian_id=guardian.id,
                    status=NotificationStatus.PENDING,
                    attempts=0,
                )
                db.add(log_entry)
                await db.flush()

            payload = {
                "school": settings_cfg.SCHOOL_NAME,
                "event_id": event.id,
                "external_event_id": event.external_event_id,
                "movement_type": event.event_type.value,
                "movement_label": movement_label,
                "occurred_at_iso": occ_local.isoformat(),
                "occurred_time_local": occ_local.strftime("%H:%M:%S"),
                "occurred_date_local": occ_local.strftime("%d/%m/%Y"),
                "is_offline_sync": event.is_offline_sync,
                "device_name": event.device.name if event.device else "Portaria",
                "student": {
                    "id": student.id,
                    "full_name": student.full_name,
                    "enrollment_code": student.enrollment_code,
                    "grade_class": student.grade_class,
                },
                "guardian": {
                    "id": guardian.id,
                    "full_name": guardian.full_name,
                    "relationship": guardian.relationship_type,
                    "phone": guardian.phone,
                    "email": guardian.email,
                },
                "suggested_message": (
                    f"[{settings_cfg.SCHOOL_NAME}] Registro de {movement_label} de "
                    f"{student.full_name} ({student.grade_class}) às "
                    f"{occ_local.strftime('%H:%M')} de {occ_local.strftime('%d/%m/%Y')}."
                ),
            }

            body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers = {"Content-Type": "application/json; charset=utf-8"}
            if sys_settings.webhook_secret:
                headers["X-CES-Signature"] = compute_webhook_signature(
                    sys_settings.webhook_secret, body_bytes
                )

            log_entry.attempts += 1
            try:
                resp = await client.post(
                    sys_settings.webhook_url.strip(),
                    content=body_bytes,
                    headers=headers,
                )
                log_entry.response_code = resp.status_code
                if 200 <= resp.status_code < 300:
                    log_entry.status = NotificationStatus.SENT
                    log_entry.sent_at = datetime.now(UTC)
                    log_entry.error_message = None
                    sent_count += 1
                else:
                    log_entry.status = NotificationStatus.FAILED
                    log_entry.error_message = f"HTTP {resp.status_code}: {resp.text[:300]}"
            except httpx.HTTPError as exc:
                log_entry.status = NotificationStatus.FAILED
                log_entry.error_message = str(exc)[:300]

    await db.commit()
    return sent_count
