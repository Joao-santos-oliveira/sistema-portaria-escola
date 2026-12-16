from datetime import UTC, datetime, timedelta
import hashlib
import hmac
from typing import Any

import bcrypt
from jose import JWTError, jwt

from app.core.config import get_settings


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(subject: str, extra_claims: dict[str, Any] | None = None) -> str:
    settings = get_settings()
    expire = datetime.now(UTC) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: dict[str, Any] = {"sub": subject, "exp": expire}
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None


def hash_device_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def verify_device_token(raw_token: str, token_hash: str) -> bool:
    computed = hash_device_token(raw_token)
    return hmac.compare_digest(computed, token_hash)


def compute_webhook_signature(secret: str, body_bytes: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


def derive_bi_readonly_key() -> str:
    """
    Deriva uma chave determinística somente-leitura para integração com
    Microsoft Power BI / Excel Power Query a partir da SECRET_KEY da escola.
    """
    settings = get_settings()
    digest = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        b"ces-powerbi-readonly-feed-v1",
        hashlib.sha256,
    ).hexdigest()[:36]
    return f"cesbi_{digest}"


def verify_bi_readonly_key(candidate: str | None) -> bool:
    if not candidate:
        return False
    return hmac.compare_digest(candidate.strip(), derive_bi_readonly_key())
