"""Worker dedicado para a fila acadêmica SIGA."""
from app.core.config import get_settings
from app.workers.celery_app import celery_app


def main() -> None:
    concurrency = max(1, min(2, get_settings().SIGA_WORKER_CONCURRENCY))
    celery_app.worker_main([
        "worker", "--queues=siga", f"--concurrency={concurrency}", "--loglevel=INFO"
    ])


if __name__ == "__main__":
    main()
