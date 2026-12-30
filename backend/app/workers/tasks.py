import asyncio
from datetime import UTC, datetime
import logging

from sqlalchemy import select

from app.core.database import build_engine
from app.models import Device, NotificationLog, NotificationStatus
from app.services.access_engine import (
    auto_close_open_school_day_entries,
    compute_school_date,
    ingest_canonical_events,
)
from app.services.bi_dashboard_service import build_and_store_daily_closing_report
from app.services.device_client import DeviceClient
from app.services.notification_service import deliver_event_notifications
from app.workers.celery_app import celery_app
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def _run_deliver_notification(access_event_id: int) -> int:
    local_engine = build_engine()
    session_factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as db:
            return await deliver_event_notifications(db, access_event_id)
    finally:
        await local_engine.dispose()


async def _run_pull_sync_device(device_id: int | None = None) -> dict:
    local_engine = build_engine()
    session_factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
    client = DeviceClient()
    summary = {"devices_checked": 0, "events_ingested": 0, "errors": []}

    try:
        async with session_factory() as db:
            stmt = select(Device).where(Device.is_active.is_(True))
            if device_id is not None:
                stmt = stmt.where(Device.id == device_id)
            else:
                stmt = stmt.where(Device.endpoint_url.is_not(None), Device.endpoint_url != "")

            res = await db.execute(stmt)
            devices = list(res.scalars().all())

            for dev in devices:
                summary["devices_checked"] += 1
                if not dev.endpoint_url:
                    continue
                try:
                    pending_events = await client.fetch_pending_events(dev)
                    if pending_events:
                        ingest_res = await ingest_canonical_events(
                            db,
                            device=dev,
                            events=pending_events,
                            notification_dispatcher=enqueue_notification_safe,
                        )
                        summary["events_ingested"] += ingest_res.processed
                    else:
                        dev.last_synced_at = datetime.now(UTC)
                        await db.commit()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Pull sync error on device %s: %s", dev.device_code, exc)
                    summary["errors"].append(f"{dev.device_code}: {exc}")
        return summary
    finally:
        await local_engine.dispose()


async def _run_retry_failed_notifications() -> int:
    local_engine = build_engine()
    session_factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
    retried = 0
    try:
        async with session_factory() as db:
            stmt = (
                select(NotificationLog.access_event_id)
                .where(
                    NotificationLog.status == NotificationStatus.FAILED,
                    NotificationLog.attempts < 3,
                )
                .distinct()
                .limit(25)
            )
            res = await db.execute(stmt)
            event_ids = list(res.scalars().all())
            for ev_id in event_ids:
                retried += await deliver_event_notifications(db, ev_id)
        return retried
    finally:
        await local_engine.dispose()


@celery_app.task(
    name="app.workers.tasks.send_event_notification_task",
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
)
def send_event_notification_task(access_event_id: int) -> dict:
    sent = asyncio.run(_run_deliver_notification(access_event_id))
    return {"access_event_id": access_event_id, "sent_count": sent}


@celery_app.task(name="app.workers.tasks.sync_single_device_task")
def sync_single_device_task(device_id: int) -> dict:
    return asyncio.run(_run_pull_sync_device(device_id=device_id))


@celery_app.task(name="app.workers.tasks.sync_all_pull_devices_task")
def sync_all_pull_devices_task() -> dict:
    return asyncio.run(_run_pull_sync_device(device_id=None))


@celery_app.task(name="app.workers.tasks.retry_failed_notifications_task")
def retry_failed_notifications_task() -> dict:
    retried = asyncio.run(_run_retry_failed_notifications())
    return {"retried_sent": retried}


async def _run_generate_daily_closing_report_18h() -> dict:
    local_engine = build_engine()
    session_factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as db:
            today = compute_school_date(datetime.now(UTC))
            _, meta = await build_and_store_daily_closing_report(db, today)
            return meta
    finally:
        await local_engine.dispose()


async def _run_auto_close_open_entries_2359() -> dict:
    local_engine = build_engine()
    session_factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as db:
            today = compute_school_date(datetime.now(UTC))
            res = await auto_close_open_school_day_entries(db, target_date=today)
            # Atualiza também o PDF de fechamento após o encerramento automático das 23:59
            await build_and_store_daily_closing_report(db, today)
            return res
    finally:
        await local_engine.dispose()


@celery_app.task(name="app.workers.tasks.generate_daily_closing_report_task")
def generate_daily_closing_report_task() -> dict:
    return asyncio.run(_run_generate_daily_closing_report_18h())


@celery_app.task(name="app.workers.tasks.auto_close_open_entries_task")
def auto_close_open_entries_task() -> dict:
    return asyncio.run(_run_auto_close_open_entries_2359())


def enqueue_notification_safe(access_event_id: int) -> None:
    """
    Enfileira o envio de notificação no Celery sem derrubar a requisição HTTP
    da portaria caso o broker Redis esteja momentaneamente indisponível.
    """
    try:
        send_event_notification_task.delay(access_event_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Não foi possível enfileirar notificação no Celery para event_id=%s: %s",
            access_event_id,
            exc,
        )
