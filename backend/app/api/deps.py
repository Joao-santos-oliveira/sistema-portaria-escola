from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import decode_access_token, hash_device_token
from app.models import Device, User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/oauth2-token")


async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão expirada ou token inválido.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    email = str(payload["sub"])
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário não encontrado ou inativo.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def require_admin_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso restrito à Diretoria e Coordenação.",
        )
    return current_user


async def get_authenticated_device(
    db: Annotated[AsyncSession, Depends(get_db)],
    x_device_token: Annotated[str | None, Header(alias="X-Device-Token")] = None,
    x_device_code: Annotated[str | None, Header(alias="X-Device-Code")] = None,
) -> Device:
    if not x_device_token or not x_device_token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Cabeçalho 'X-Device-Token' obrigatório para ingestão de hardware.",
        )

    token_hash = hash_device_token(x_device_token)
    stmt = select(Device).where(
        Device.api_token_hash == token_hash,
        Device.is_active.is_(True),
    )
    if x_device_code and x_device_code.strip():
        stmt = stmt.where(Device.device_code == x_device_code.strip())

    result = await db.execute(stmt)
    device = result.scalar_one_or_none()
    if device is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de dispositivo inválido ou leitor desativado.",
        )
    return device


async def get_authenticated_classroom_source(
    db: Annotated[AsyncSession, Depends(get_db)],
    x_device_token: Annotated[str | None, Header(alias="X-Device-Token")] = None,
    x_device_code: Annotated[str | None, Header(alias="X-Device-Code")] = None,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> Device:
    """
    Autentica leituras em `/api/v1/salas/leitura` aceitando:
    1. `X-Device-Token` (leitores/coletores dedicados de hardware ou testes de integração); ou
    2. `Authorization: Bearer <JWT>` (sessão autenticada de operador `sala` ou `admin` no navegador,
       evitando expor qualquer token estático de hardware no bundle JavaScript do frontend).
    """
    if x_device_token and x_device_token.strip():
        return await get_authenticated_device(
            db=db, x_device_token=x_device_token, x_device_code=x_device_code
        )

    if authorization and authorization.lower().startswith("bearer "):
        raw_jwt = authorization.split(" ", 1)[1].strip()
        if raw_jwt:
            await get_current_user(token=raw_jwt, db=db)
            cfg = get_settings()
            preferred_code = (
                x_device_code.strip()
                if x_device_code and x_device_code.strip()
                else cfg.DEFAULT_CLASSROOM_DEVICE_ID
            )
            dev = (
                await db.execute(
                    select(Device).where(
                        Device.device_code == preferred_code,
                        Device.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if dev is None:
                dev = (
                    await db.execute(
                        select(Device)
                        .where(Device.is_active.is_(True))
                        .order_by(Device.id.asc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
            if dev is not None:
                return dev

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Sessão JWT válida ou cabeçalho 'X-Device-Token' obrigatório.",
    )
