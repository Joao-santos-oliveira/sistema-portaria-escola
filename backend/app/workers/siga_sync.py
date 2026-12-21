import asyncio
from datetime import UTC, datetime
import logging

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.database import build_engine
from app.models import PresencaAula, SigaSyncStatus, SyncSigaLog
from app.services.siga_client import SigaActivesoftClient, SigaTransientError
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


async def process_siga_sync_log(
    db: AsyncSession,
    siga_log_id: int,
    *,
    settings: Settings | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    raise_on_retryable: bool = False,
) -> SyncSigaLog | None:
    """
    Executa a sincronização idempotente de um registro `SyncSigaLog` com o SIGA Activesoft:
    - Se já estiver `SUCCESS`, retorna imediatamente (garantia anti-duplicidade).
    - Atualiza `PresencaAula.siga_sync_status` de forma atômica junto com o log.
    - Se ocorrer falha transitória (rede / 5xx / 429) e `raise_on_retryable=True`,
      persiste status `RETRYING` e levanta `SigaTransientError` para o Celery aplicar backoff.
    """
    cfg = settings or get_settings()
    stmt = (
        select(SyncSigaLog)
        .options(
            selectinload(SyncSigaLog.presenca_aula),
            selectinload(SyncSigaLog.student),
            selectinload(SyncSigaLog.grade_horaria),
        )
        .execution_options(populate_existing=True)
        .where(SyncSigaLog.id == siga_log_id)
    )
    res = await db.execute(stmt)
    log_entry = res.scalar_one_or_none()
    if log_entry is None:
        return None

    # Idempotência estrita: nunca reenvia uma presença já confirmada como SUCCESS no SIGA
    if log_entry.status == SigaSyncStatus.SUCCESS:
        return log_entry

    presenca: PresencaAula = log_entry.presenca_aula
    client = SigaActivesoftClient(settings=cfg, transport=transport)

    now = datetime.now(UTC)
    log_entry.attempts += 1
    log_entry.last_attempt_at = now

    outcome = await client.send_attendance(
        log=log_entry,
        presenca=presenca,
        student=log_entry.student,
        grade=log_entry.grade_horaria,
    )

    log_entry.http_status = outcome.http_status
    log_entry.siga_endpoint = outcome.endpoint
    log_entry.request_payload = outcome.request_payload
    log_entry.response_summary = outcome.response_summary

    if outcome.ok:
        log_entry.error_message = None
        log_entry.synced_at = now
        if outcome.is_dry_run:
            log_entry.status = SigaSyncStatus.DRY_RUN
            presenca.siga_sync_status = SigaSyncStatus.DRY_RUN
        else:
            log_entry.status = SigaSyncStatus.SUCCESS
            presenca.siga_sync_status = SigaSyncStatus.SUCCESS
        await db.commit()
        return log_entry

    log_entry.error_message = outcome.error_message
    if outcome.retryable and log_entry.attempts < cfg.SIGA_MAX_RETRIES:
        log_entry.status = SigaSyncStatus.RETRYING
        presenca.siga_sync_status = SigaSyncStatus.RETRYING
        await db.commit()
        if raise_on_retryable:
            raise SigaTransientError(outcome.error_message or "Falha transitória SIGA")
        return log_entry

    log_entry.status = SigaSyncStatus.FAILED
    presenca.siga_sync_status = SigaSyncStatus.FAILED
    await db.commit()
    return log_entry


async def _run_sync_siga_log(siga_log_id: int) -> dict:
    local_engine = build_engine()
    session_factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with session_factory() as db:
            log_obj = await process_siga_sync_log(
                db, siga_log_id, raise_on_retryable=True
            )
            if log_obj is None:
                return {"siga_log_id": siga_log_id, "status": "NOT_FOUND"}
            return {
                "siga_log_id": log_obj.id,
                "status": log_obj.status.value,
                "attempts": log_obj.attempts,
            }
    finally:
        await local_engine.dispose()


async def _run_reconcile_pending_siga_logs() -> int:
    cfg = get_settings()
    local_engine = build_engine()
    session_factory = async_sessionmaker(local_engine, class_=AsyncSession, expire_on_commit=False)
    processed = 0
    try:
        async with session_factory() as db:
            stmt = (
                select(SyncSigaLog.id)
                .where(
                    SyncSigaLog.status.in_([SigaSyncStatus.PENDING, SigaSyncStatus.RETRYING]),
                    SyncSigaLog.attempts < cfg.SIGA_MAX_RETRIES,
                )
                .order_by(SyncSigaLog.created_at.asc())
                .limit(50)
            )
            ids = list((await db.execute(stmt)).scalars().all())
            for log_id in ids:
                await process_siga_sync_log(db, log_id, raise_on_retryable=False)
                processed += 1
        return processed
    finally:
        await local_engine.dispose()


@celery_app.task(
    name="app.workers.siga_sync.sync_presenca_siga_task",
    autoretry_for=(SigaTransientError,),
    retry_backoff=30,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def sync_presenca_siga_task(siga_log_id: int) -> dict:
    return asyncio.run(_run_sync_siga_log(siga_log_id))


@celery_app.task(name="app.workers.siga_sync.reconcile_pending_siga_logs_task")
def reconcile_pending_siga_logs_task() -> dict:
    count = asyncio.run(_run_reconcile_pending_siga_logs())
    return {"reconciled": count}


def enqueue_siga_sync_safe(siga_log_id: int) -> None:
    """
    Enfileira a sincronização com o SIGA Activesoft no Celery sem bloquear nem falhar
    a requisição HTTP do leitor USB da sala caso o Redis oscile momentaneamente
    (o Beat reconcilia qualquer registro PENDING automaticamente).
    """
    try:
        sync_presenca_siga_task.delay(siga_log_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "Broker Celery indisponível ao enfileirar siga_log_id=%s (será reconciliado pelo Beat): %s",
            siga_log_id,
            exc,
        )
