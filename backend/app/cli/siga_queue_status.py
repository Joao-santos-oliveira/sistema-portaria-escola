"""Consulta e reprocessamento local da fila SIGA."""
import argparse
import asyncio

from sqlalchemy import func, select

from app.core.database import build_engine
from app.models import SigaSyncStatus, SyncSigaLog, PresencaAula
from app.workers.siga_sync import sync_presenca_siga_task
from sqlalchemy.ext.asyncio import async_sessionmaker


async def run(replay: bool) -> None:
    engine = build_engine()
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with sessions() as db:
            if replay:
                rows = list((await db.scalars(select(SyncSigaLog).where(
                    SyncSigaLog.status.in_([SigaSyncStatus.FAILED, SigaSyncStatus.FAILED_REVIEW])
                ))).all())
                ids = []
                for row in rows:
                    row.status = SigaSyncStatus.PENDING
                    row.attempts = 0
                    row.error_message = None
                    presence = await db.get(PresencaAula, row.presenca_aula_id)
                    if presence is not None:
                        presence.siga_sync_status = SigaSyncStatus.PENDING
                    ids.append(row.id)
                await db.commit()
                for log_id in ids:
                    sync_presenca_siga_task.delay(log_id)
                print(f"Reenfileirados: {len(ids)}")
            counts = (await db.execute(
                select(SyncSigaLog.status, func.count()).group_by(SyncSigaLog.status)
            )).all()
            for status, count in counts:
                print(f"{status.value}: {count}")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay-failed", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.replay_failed))


if __name__ == "__main__":
    main()
