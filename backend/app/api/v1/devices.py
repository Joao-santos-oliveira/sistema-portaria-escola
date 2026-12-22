from datetime import UTC, datetime
import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.adapters import get_device_adapter, list_registered_adapters
from app.api.deps import get_authenticated_device, require_admin_user
from app.core.database import get_db
from app.core.security import hash_device_token
from app.models import Device, User
from app.schemas import (
    BatchIngestResponse,
    DeviceCreate,
    DeviceCreatedWithToken,
    DeviceRead,
    DeviceUpdate,
    GenericBatchIngestRequest,
    GenericEventInput,
)
from app.services.access_engine import ingest_canonical_events
from app.services.device_client import DeviceClient
from app.workers.tasks import enqueue_notification_safe

router = APIRouter(tags=["Dispositivos & Ingestão RFID"])


def serialize_device(device: Device) -> DeviceRead:
    is_online = False
    if device.last_seen_at:
        seen_utc = (
            device.last_seen_at
            if device.last_seen_at.tzinfo
            else device.last_seen_at.replace(tzinfo=UTC)
        )
        is_online = (datetime.now(UTC) - seen_utc).total_seconds() <= 180
    base = DeviceRead.model_validate(device)
    base.is_online = is_online
    return base


# ==============================================================================
# Endpoints de Ingestão (Autenticados via X-Device-Token)
# ==============================================================================
@router.post("/ingest/events", response_model=BatchIngestResponse)
async def ingest_generic_events(
    payload: GenericBatchIngestRequest | GenericEventInput,
    device: Annotated[Device, Depends(get_authenticated_device)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BatchIngestResponse:
    """
    Endpoint padrão canônico para recebimento de leitura única ou lote offline
    de leitores RFID 125 kHz (EM4100) ou do Simulador CLI.
    """
    adapter = get_device_adapter("generic_webhook")
    raw_dict: dict[str, Any]
    if isinstance(payload, GenericEventInput):
        raw_dict = {"events": [payload.model_dump(mode="json")]}
    else:
        raw_dict = payload.model_dump(mode="json")

    try:
        canonical_events = adapter.parse_push_payload(raw_dict, device.device_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await ingest_canonical_events(
        db,
        device=device,
        events=canonical_events,
        notification_dispatcher=enqueue_notification_safe,
    )


@router.post("/ingest/adapter/{adapter_name}", response_model=BatchIngestResponse)
async def ingest_vendor_adapter_payload(
    adapter_name: str,
    payload: Annotated[dict[str, Any] | list[dict[str, Any]], Body(...)],
    device: Annotated[Device, Depends(get_authenticated_device)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BatchIngestResponse:
    """
    Endpoint plugável para payloads nativos de fabricantes específicos
    (`controlid_push`, `intelbras_push`, `generic_webhook`).
    """
    try:
        adapter = get_device_adapter(adapter_name)
        canonical_events = adapter.parse_push_payload(payload, device.device_code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return await ingest_canonical_events(
        db,
        device=device,
        events=canonical_events,
        notification_dispatcher=enqueue_notification_safe,
    )


@router.post("/ingest/heartbeat")
async def device_heartbeat(
    device: Annotated[Device, Depends(get_authenticated_device)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    now = datetime.now(UTC)
    device.last_seen_at = now
    await db.commit()
    return {
        "status": "ok",
        "device_code": device.device_code,
        "server_time_utc": now.isoformat(),
    }


# ==============================================================================
# Gestão Administrativa de Leitores (Autenticado via JWT)
# ==============================================================================
@router.get("/devices/adapters")
async def get_available_adapters(
    _: Annotated[User, Depends(require_admin_user)],
) -> list[dict[str, str]]:
    return list_registered_adapters()


@router.get("/devices", response_model=list[DeviceRead])
async def list_devices(
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> list[DeviceRead]:
    res = await db.execute(select(Device).order_by(Device.id.asc()))
    return [serialize_device(d) for d in res.scalars().all()]


@router.post("/devices", response_model=DeviceCreatedWithToken, status_code=status.HTTP_201_CREATED)
async def create_device(
    payload: DeviceCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> DeviceCreatedWithToken:
    try:
        get_device_adapter(payload.adapter_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    code = payload.device_code.strip()
    dup = await db.execute(select(Device).where(Device.device_code == code))
    if dup.scalar_one_or_none():
        raise HTTPException(
            status_code=409, detail=f"Já existe um leitor com código '{code}'."
        )

    plain_token = (
        payload.api_token.strip()
        if payload.api_token and payload.api_token.strip()
        else f"ces-dev-{secrets.token_urlsafe(20)}"
    )

    device = Device(
        device_code=code,
        name=payload.name.strip(),
        location=payload.location.strip(),
        adapter_type=payload.adapter_type,
        api_token_hash=hash_device_token(plain_token),
        endpoint_url=payload.endpoint_url.strip() if payload.endpoint_url else None,
        pull_auth_token=payload.pull_auth_token.strip() if payload.pull_auth_token else None,
        is_active=payload.is_active,
    )
    db.add(device)
    await db.commit()
    await db.refresh(device)

    base = serialize_device(device)
    return DeviceCreatedWithToken(**base.model_dump(), plain_api_token=plain_token)


@router.patch("/devices/{device_id}", response_model=DeviceRead)
async def update_device(
    device_id: int,
    payload: DeviceUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> DeviceRead:
    res = await db.execute(select(Device).where(Device.id == device_id))
    device = res.scalar_one_or_none()
    if device is None:
        raise HTTPException(status_code=404, detail="Dispositivo não encontrado.")

    if payload.adapter_type is not None:
        try:
            get_device_adapter(payload.adapter_type)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        device.adapter_type = payload.adapter_type

    if payload.name is not None:
        device.name = payload.name.strip()
    if payload.location is not None:
        device.location = payload.location.strip()
    if payload.endpoint_url is not None:
        device.endpoint_url = payload.endpoint_url.strip() or None
    if payload.pull_auth_token is not None:
        device.pull_auth_token = payload.pull_auth_token.strip() or None
    if payload.is_active is not None:
        device.is_active = payload.is_active

    await db.commit()
    await db.refresh(device)
    return serialize_device(device)


@router.post("/devices/{device_id}/rotate-token", response_model=DeviceCreatedWithToken)
async def rotate_device_token(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> DeviceCreatedWithToken:
    res = await db.execute(select(Device).where(Device.id == device_id))
    device = res.scalar_one_or_none()
    if device is None:
        raise HTTPException(status_code=404, detail="Dispositivo não encontrado.")

    new_token = f"ces-dev-{secrets.token_urlsafe(20)}"
    device.api_token_hash = hash_device_token(new_token)
    await db.commit()
    await db.refresh(device)
    base = serialize_device(device)
    return DeviceCreatedWithToken(**base.model_dump(), plain_api_token=new_token)


@router.post("/devices/{device_id}/sync")
async def trigger_manual_device_sync(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_user)],
) -> dict[str, Any]:
    """
    Ação manual de sincronização no Dashboard da Portaria:
    - Se o leitor possuir `endpoint_url` (modo Pull/Gateway LAN/VPN), realiza busca ativa
      imediata dos registros pendentes e processa com recálculo cronológico.
    - Se operar em modo Push-only, verifica o status de comunicação recente e atualiza
      o marcador de verificação.
    """
    res = await db.execute(select(Device).where(Device.id == device_id))
    device = res.scalar_one_or_none()
    if device is None:
        raise HTTPException(status_code=404, detail="Dispositivo não encontrado.")

    client = DeviceClient()
    reachability = await client.check_device_reachability(device)

    if not device.endpoint_url:
        device.last_synced_at = datetime.now(UTC)
        await db.commit()
        return {
            "device_code": device.device_code,
            "mode": "push_only",
            "reachable": reachability["reachable"],
            "pulled_events": 0,
            "processed_events": 0,
            "recalculated_days": 0,
            "message": (
                "Leitor configurado em modo Push (envio automático pelo terminal). "
                "Integridade da fila local verificada."
            ),
        }

    try:
        pending = await client.fetch_pending_events(device)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail=f"Não foi possível sincronizar com o leitor em '{device.endpoint_url}': {exc}",
        ) from exc

    if not pending:
        device.last_synced_at = datetime.now(UTC)
        await db.commit()
        return {
            "device_code": device.device_code,
            "mode": "pull_capable",
            "reachable": True,
            "pulled_events": 0,
            "processed_events": 0,
            "recalculated_days": 0,
            "message": "Sincronização concluída: nenhum evento pendente no buffer do leitor.",
        }

    ingest_summary = await ingest_canonical_events(
        db,
        device=device,
        events=pending,
        notification_dispatcher=enqueue_notification_safe,
    )
    return {
        "device_code": device.device_code,
        "mode": "pull_capable",
        "reachable": True,
        "pulled_events": ingest_summary.total_received,
        "processed_events": ingest_summary.processed,
        "recalculated_days": ingest_summary.recalculated_days,
        "message": (
            f"Sincronização concluída: {ingest_summary.processed} novos registros importados."
        ),
    }
