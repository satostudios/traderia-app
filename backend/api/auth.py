"""
JWT Authentication — OAuth2 Password Flow.
Admin definido por env vars e usuários adicionais opcionais em AUTH_USERS (JSON
{"usuario":"bcrypt_hash"}). Brute-force detection via Redis com fallback em memória.
"""

import json
import logging
import os
from collections import defaultdict
from datetime import datetime, timedelta, UTC
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
import jwt
from jwt import PyJWTError
from passlib.context import CryptContext
from pydantic import BaseModel

from backend.config import settings
from backend.db.postgres import AsyncSessionLocal

audit_logger = logging.getLogger("traderia.audit")

# ── Brute-force config ────────────────────────────────────────────────────────
_BRUTE_FORCE_KEY = "traderia:failed_login:{ip}"
_BRUTE_FORCE_THRESHOLD = 5
_BRUTE_FORCE_WINDOW_SECONDS = 900  # 15 minutes

# ── In-memory fallback when Redis is unavailable ──────────────────────────────
_in_memory_failures: dict[str, list[float]] = defaultdict(list)

pwd_context   = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

# Admin credentials from env (set ADMIN_USER / ADMIN_PASSWORD_HASH in .env)
# Generate hash: python -c "from passlib.context import CryptContext; print(CryptContext(['bcrypt']).hash('yourpassword'))"
ADMIN_USER          = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH", "")


def _load_extra_users() -> dict[str, str]:
    """Usuários adicionais via AUTH_USERS (JSON {"user":"bcrypt_hash"})."""
    raw = (getattr(settings, "auth_users", "") or os.environ.get("AUTH_USERS", "") or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        audit_logger.warning("AUTH_USERS_INVALID_JSON")
        return {}
    if not isinstance(data, dict):
        audit_logger.warning("AUTH_USERS_INVALID_TYPE")
        return {}
    users: dict[str, str] = {}
    for user, hash_ in data.items():
        if isinstance(user, str) and isinstance(hash_, str) and user.strip() and hash_.strip():
            users[user.strip()] = hash_.strip()
    return users


class AuthBackendError(RuntimeError):
    """O banco de usuários não respondeu: quem depende dele não entra (falha fechada)."""


async def _get_db_user(username: str):
    try:
        from backend.models.database import AppUser
        from sqlalchemy import select
        async with AsyncSessionLocal() as session:
            return (await session.execute(select(AppUser).where(AppUser.username == username))).scalar_one_or_none()
    except Exception as e:
        raise AuthBackendError(str(e)) from e


def _env_users() -> set[str]:
    """Usuários definidos no .env (ADMIN_USER e AUTH_USERS): valem mesmo sem o banco."""
    return set(_load_extra_users()) | {ADMIN_USER}


def _issued_before(issued_at, changed_at) -> bool:
    """True se o token foi emitido antes da última mudança do usuário (senha, ativação)."""
    if changed_at is None:
        return False
    if changed_at.tzinfo is None:
        changed_at = changed_at.replace(tzinfo=UTC)
    return int(issued_at or 0) < int(changed_at.timestamp())


async def _authorize_subject(username: str, issued_at, exc: HTTPException) -> None:
    """Só aceita o token se o usuário ainda existir e estiver ativo.

    - usuário do banco: precisa estar ativo, e o token tem de ser posterior à
      última alteração dele (trocar a senha ou desativar derruba as sessões);
    - usuário do .env (admin e AUTH_USERS): aceito enquanto estiver configurado;
    - qualquer outro nome (por exemplo, usuário apagado): recusado.
    Se o banco não responder, só o ADMIN_USER entra (ele nunca fica no banco).
    Os do AUTH_USERS recebem 503, porque podem ter sido desativados ou trocado a
    senha no banco, e isso não dá para conferir sem ele.
    """
    try:
        db_user = await _get_db_user(username)
    except AuthBackendError as e:
        if username == ADMIN_USER:
            audit_logger.warning("AUTH_DB_UNAVAILABLE user=%s fallback=admin error=%s", username, e)
            return
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Login temporariamente indisponível. Tente de novo em instantes.")
    if db_user is not None:
        if not db_user.active:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuário desativado",
                                headers={"WWW-Authenticate": "Bearer"})
        if _issued_before(issued_at, getattr(db_user, "updated_at", None)):
            raise exc
        return
    if username not in _env_users():
        raise exc


class Token(BaseModel):
    access_token:  str
    refresh_token: str
    token_type:    str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


def _verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def create_access_token(subject: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.jwt_expire_minutes)
    return jwt.encode(
        {"sub": subject, "exp": expire, "iat": datetime.now(UTC), "type": "access"},
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )


def create_refresh_token(subject: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.jwt_refresh_expire_minutes)
    return jwt.encode(
        {"sub": subject, "exp": expire, "iat": datetime.now(UTC), "type": "refresh"},
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )


async def get_current_user(token: str = Depends(oauth2_scheme)) -> str:
    """Validate JWT and return username. Use as a FastAPI dependency."""
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido ou expirado",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.jwt_algorithm])
        username: Optional[str] = payload.get("sub")
        if not username or payload.get("type") != "access":
            raise exc
    except PyJWTError:
        raise exc
    await _authorize_subject(username, payload.get("iat"), exc)
    return username


async def require_admin(user: str = Depends(get_current_user)) -> str:
    # Apenas o usuário administrator tem acesso ao painel administrativo.
    if user != "administrator":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito ao administrador")
    # get_current_user já conferiu que o usuário existe, está ativo e que o token é recente
    return user


def _audit_log(event: str, user: str, ip: str, detail: str = "") -> None:
    audit_logger.warning("AUDIT event=%s user=%s ip=%s detail=%s", event, user, ip, detail)


async def _is_brute_force(ip: str) -> bool:
    """Check if IP is in brute-force lockout window via Redis."""
    try:
        from backend.db.redis_client import get_redis_client
        client = await get_redis_client()
        key = _BRUTE_FORCE_KEY.format(ip=ip)
        count = await client.get(key)
        return int(count or 0) >= _BRUTE_FORCE_THRESHOLD
    except Exception as e:
        # Fallback: in-memory check for single-worker deployments
        audit_logger.warning("BRUTE_FORCE_CHECK_FALLBACK ip=%s error=%s", ip, e)
        cutoff = datetime.now(UTC).timestamp() - _BRUTE_FORCE_WINDOW_SECONDS
        _in_memory_failures[ip] = [t for t in _in_memory_failures[ip] if t > cutoff]
        return len(_in_memory_failures[ip]) >= _BRUTE_FORCE_THRESHOLD


async def _record_failed_login(ip: str) -> None:
    """Increment failed-login counter in Redis with a 15-min TTL."""
    try:
        from backend.db.redis_client import get_redis_client
        client = await get_redis_client()
        key = _BRUTE_FORCE_KEY.format(ip=ip)
        pipe = client.pipeline()
        pipe.incr(key)
        pipe.expire(key, _BRUTE_FORCE_WINDOW_SECONDS)
        await pipe.execute()
    except Exception as e:
        # Fallback: in-memory counter
        audit_logger.warning("RECORD_FAILED_LOGIN_FALLBACK ip=%s error=%s", ip, e)
        _in_memory_failures[ip].append(datetime.now(UTC).timestamp())


async def _clear_failed_logins(ip: str) -> None:
    """Clear failed-login counter after successful authentication."""
    try:
        from backend.db.redis_client import get_redis_client
        client = await get_redis_client()
        await client.delete(_BRUTE_FORCE_KEY.format(ip=ip))
    except Exception as e:
        audit_logger.warning("CLEAR_FAILED_LOGIN_FALLBACK ip=%s error=%s", ip, e)
        _in_memory_failures.pop(ip, None)


async def login(form: OAuth2PasswordRequestForm, request: Request) -> Token:
    """Validate credentials and return JWT + refresh token."""
    ip = request.client.host if request.client else "unknown"

    users = _load_extra_users()
    try:
        db_user = await _get_db_user(form.username)
    except AuthBackendError as e:
        # sem o banco, só o admin do .env entra: os do AUTH_USERS podem estar
        # desativados ou com outra senha no banco, e isso não dá para conferir
        audit_logger.warning("AUTH_DB_UNAVAILABLE login user=%s error=%s", form.username, e)
        if form.username != ADMIN_USER:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                                detail="Login temporariamente indisponível. Tente de novo em instantes.")
        users = {}
        db_user = None
    if db_user is not None:
        if not db_user.active:
            _audit_log("LOGIN_FAIL", form.username, ip, "inactive user")
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuário desativado",
                                headers={"WWW-Authenticate": "Bearer"})
        password_hash = db_user.password_hash
    else:
        if ADMIN_PASSWORD_HASH:
            users.setdefault(ADMIN_USER, ADMIN_PASSWORD_HASH)
        elif ADMIN_USER not in users:
            _audit_log("LOGIN_FAIL", form.username, ip, "no configured credentials")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Nenhuma credencial configurada. Defina ADMIN_PASSWORD_HASH ou AUTH_USERS.",
            )
        password_hash = users.get(form.username)

    if not password_hash or not _verify_password(form.password, password_hash):
        await _record_failed_login(ip)
        _audit_log("LOGIN_FAIL", form.username, ip, "invalid credentials")
        if await _is_brute_force(ip):
            _audit_log("BRUTE_FORCE", form.username, ip, "threshold exceeded")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário ou senha incorretos",
            headers={"WWW-Authenticate": "Bearer"},
        )

    await _clear_failed_logins(ip)
    _audit_log("LOGIN_OK", form.username, ip)
    return Token(
        access_token=create_access_token(form.username),
        refresh_token=create_refresh_token(form.username),
    )


async def refresh(body: RefreshRequest, request: Request) -> Token:
    """Issue new access + refresh tokens from a valid refresh token."""
    ip = request.client.host if request.client else "unknown"
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Refresh token inválido ou expirado",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(body.refresh_token, settings.secret_key, algorithms=[settings.jwt_algorithm])
        if payload.get("type") != "refresh":
            _audit_log("REFRESH_FAIL", "unknown", ip, "wrong token type")
            raise exc
        user: Optional[str] = payload.get("sub")
        if not user:
            _audit_log("REFRESH_FAIL", "unknown", ip, "missing subject")
            raise exc
        try:
            await _authorize_subject(user, payload.get("iat"), exc)
        except HTTPException:
            _audit_log("REFRESH_FAIL", user, ip, "unknown, inactive or changed user")
            raise
        _audit_log("REFRESH_OK", user, ip)
        return Token(
            access_token=create_access_token(user),
            refresh_token=create_refresh_token(user),
        )
    except PyJWTError:
        _audit_log("REFRESH_FAIL", "unknown", ip, "JWTError")
        raise exc
