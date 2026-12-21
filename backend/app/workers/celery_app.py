from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "ces_portaria_workers",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=["app.workers.tasks", "app.workers.siga_sync"],
)

celery_app.conf.update(
    timezone=settings.SCHOOL_TIMEZONE,
    enable_utc=True,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    beat_schedule={
        "periodic-pull-sync-active-devices": {
            "task": "app.workers.tasks.sync_all_pull_devices_task",
            "schedule": 60.0,  # A cada 60 segundos verifica leitores com endpoint Pull ativo
        },
        "retry-failed-notifications": {
            "task": "app.workers.tasks.retry_failed_notifications_task",
            "schedule": 180.0,  # A cada 3 minutos reprocessa notificações com falha transitória
        },
        "reconcile-pending-siga-logs": {
            "task": "app.workers.siga_sync.reconcile_pending_siga_logs_task",
            "schedule": 300.0,  # A cada 5 minutos garante sincronia de presenças pendentes no SIGA
        },
    },
)
