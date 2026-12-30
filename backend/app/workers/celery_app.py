from celery import Celery
from celery.schedules import crontab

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
    broker_connection_retry=False,
    broker_connection_max_retries=1,
    redis_max_retries=1,
    result_backend_transport_options={
        "max_retries": 1,
        "interval_start": 0,
        "interval_step": 0,
        "interval_max": 0,
        "socket_connect_timeout": 1,
    },
    broker_transport_options={
        "max_retries": 1,
        "interval_start": 0,
        "interval_step": 0,
        "interval_max": 0,
        "socket_connect_timeout": 1,
    },
    task_routes={
        "app.workers.siga_sync.sync_presenca_siga_task": {"queue": "siga"},
        "app.workers.siga_sync.reconcile_pending_siga_logs_task": {"queue": "siga"},
    },
    task_annotations={
        "app.workers.siga_sync.sync_presenca_siga_task": {
            "rate_limit": f"{max(1, 60000 // max(1, settings.SIGA_REQUEST_INTERVAL_MS))}/m"
        }
    },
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
        "daily-closing-pdf-report-18h": {
            "task": "app.workers.tasks.generate_daily_closing_report_task",
            "schedule": crontab(hour=18, minute=0, day_of_week="1-6"),
        },
        "daily-auto-close-open-entries-19h": {
            "task": "app.workers.tasks.auto_close_open_entries_task",
            "schedule": crontab(hour=19, minute=0, day_of_week="1-6"),
        },
    },
)

