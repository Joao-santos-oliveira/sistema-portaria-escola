from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1 import (
    auth,
    dashboard,
    devices,
    salas,
    settings as settings_router,
    students,
)
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.services.bootstrap import bootstrap_initial_data


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with AsyncSessionLocal() as db:
        await bootstrap_initial_data(db)
    yield


def create_application() -> FastAPI:
    cfg = get_settings()
    application = FastAPI(
        title=f"API Controle de Acesso Escolar — {cfg.SCHOOL_NAME}",
        description=(
            "Backend em nuvem para controle de portaria escolar RFID 125 kHz (EM4100), "
            "agnóstico de hardware, adequado à LGPD e resiliente a quedas de internet."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/api/v1/health", tags=["Infraestrutura"])
    async def healthcheck():
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
        return {
            "status": "healthy",
            "school": cfg.SCHOOL_NAME,
            "timezone": cfg.SCHOOL_TIMEZONE,
            "timestamp_utc": datetime.now(UTC).isoformat(),
        }

    application.include_router(auth.router, prefix="/api/v1")
    application.include_router(students.router, prefix="/api/v1")
    application.include_router(devices.router, prefix="/api/v1")
    application.include_router(dashboard.router, prefix="/api/v1")
    application.include_router(salas.router, prefix="/api/v1")
    application.include_router(settings_router.router, prefix="/api/v1")

    return application


app = create_application()
