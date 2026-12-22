from datetime import UTC, datetime
import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import require_admin_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import compute_webhook_signature
from app.models import AccessEvent, Guardian, NotificationLog, User
from app.schemas import NotificationLogRead, SystemSettingRead, SystemSettingUpdate
from app.services.access_engine import get_or_create_system_settings

router = APIRouter(prefix="/settings", tags=["Configurações & Notificações"])


@router.get("", response_model=SystemSettingRead)
async def read_system_settings(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> SystemSettingRead:
    sys_settings = await get_or_create_system_settings(db)
    await db.commit()
    return SystemSettingRead.model_validate(sys_settings)


@router.patch("", response_model=SystemSettingRead)
async def update_system_settings(
    payload: SystemSettingUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> SystemSettingRead:
    sys_settings = await get_or_create_system_settings(db)

    if payload.notifications_enabled is not None:
        sys_settings.notifications_enabled = payload.notifications_enabled
    if payload.webhook_url is not None:
        sys_settings.webhook_url = payload.webhook_url.strip()
    if payload.webhook_secret is not None:
        sys_settings.webhook_secret = payload.webhook_secret.strip()
    if payload.debounce_seconds is not None:
        sys_settings.debounce_seconds = payload.debounce_seconds
    if payload.entry_exit_lock_minutes is not None:
        sys_settings.entry_exit_lock_minutes = payload.entry_exit_lock_minutes
    if payload.min_dwell_warning_minutes is not None:
        sys_settings.min_dwell_warning_minutes = payload.min_dwell_warning_minutes
    if payload.notify_on_entry is not None:
        sys_settings.notify_on_entry = payload.notify_on_entry
    if payload.notify_on_exit is not None:
        sys_settings.notify_on_exit = payload.notify_on_exit

    await db.commit()
    await db.refresh(sys_settings)
    return SystemSettingRead.model_validate(sys_settings)


@router.post("/test-webhook")
async def send_test_webhook_ping(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> dict[str, Any]:
    settings_cfg = get_settings()
    sys_settings = await get_or_create_system_settings(db)
    if not sys_settings.webhook_url.strip():
        raise HTTPException(
            status_code=400,
            detail="Configure uma URL de Webhook antes de executar o disparo de teste.",
        )

    payload = {
        "event": "webhook_test",
        "school": settings_cfg.SCHOOL_NAME,
        "timestamp": datetime.now(UTC).astimezone(settings_cfg.school_tz).isoformat(),
        "suggested_message": (
            f"[{settings_cfg.SCHOOL_NAME}] Teste de conectividade do canal de notificações da Portaria."
        ),
    }
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if sys_settings.webhook_secret:
        headers["X-CES-Signature"] = compute_webhook_signature(
            sys_settings.webhook_secret, body_bytes
        )

    try:
        async with httpx.AsyncClient(timeout=settings_cfg.NOTIFICATION_TIMEOUT_SECONDS) as client:
            resp = await client.post(
                sys_settings.webhook_url.strip(),
                content=body_bytes,
                headers=headers,
            )
        return {
            "ok": 200 <= resp.status_code < 300,
            "http_status": resp.status_code,
            "response_preview": resp.text[:300],
        }
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Falha ao conectar ao Webhook configurado: {exc}",
        ) from exc


@router.get("/notification-logs", response_model=list[NotificationLogRead])
async def list_notification_logs(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
    limit: int = Query(default=40, ge=1, le=200),
) -> list[NotificationLogRead]:
    stmt = (
        select(NotificationLog, Guardian, AccessEvent)
        .join(Guardian, NotificationLog.guardian_id == Guardian.id)
        .join(AccessEvent, NotificationLog.access_event_id == AccessEvent.id)
        .options(selectinload(AccessEvent.student))
        .order_by(NotificationLog.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(stmt)).all()
    items: list[NotificationLogRead] = []
    for log_item, guardian, access_ev in rows:
        items.append(
            NotificationLogRead(
                id=log_item.id,
                access_event_id=log_item.access_event_id,
                guardian_id=log_item.guardian_id,
                guardian_name=guardian.full_name,
                guardian_phone=guardian.phone,
                student_name=access_ev.student.full_name if access_ev.student else "-",
                event_type=access_ev.event_type,
                status=log_item.status,
                attempts=log_item.attempts,
                response_code=log_item.response_code,
                error_message=log_item.error_message,
                sent_at=log_item.sent_at,
                created_at=log_item.created_at,
            )
        )
    return items
