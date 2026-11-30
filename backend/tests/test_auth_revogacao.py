"""Login: token de usuário apagado, desativado ou com senha trocada deixa de valer (falha fechada)."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from backend.api import auth
from backend.config import settings
from backend.main import app


def token(sub, kind="access", issued=None):
    now = datetime.now(UTC)
    payload = {"sub": sub, "exp": now + timedelta(minutes=30), "type": kind}
    if issued is not None:
        payload["iat"] = issued
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c


def users(monkeypatch, table=None, broken=False):
    async def fake(username):
        if broken:
            raise auth.AuthBackendError("banco fora do ar")
        return (table or {}).get(username)
    monkeypatch.setattr(auth, "_get_db_user", fake)


@pytest.mark.asyncio
async def test_usuario_apagado_ou_inexistente_e_recusado(client, monkeypatch):
    users(monkeypatch, {})
    r = await client.get("/api/v1/admin/me", headers=bearer(auth.create_access_token("apagado")))
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_usuario_do_banco_ativo_entra_e_desativado_nao(client, monkeypatch):
    t = auth.create_access_token("maria")
    users(monkeypatch, {"maria": SimpleNamespace(active=True, updated_at=None)})
    assert (await client.get("/api/v1/admin/me", headers=bearer(t))).status_code == 200
    users(monkeypatch, {"maria": SimpleNamespace(active=False, updated_at=None)})
    r = await client.get("/api/v1/admin/me", headers=bearer(t))
    assert r.status_code == 401 and r.json()["detail"] == "Usuário desativado"


@pytest.mark.asyncio
async def test_trocar_a_senha_derruba_tokens_antigos(client, monkeypatch):
    changed = datetime.now(UTC) - timedelta(minutes=5)  # senha trocada há 5 minutos
    users(monkeypatch, {"maria": SimpleNamespace(active=True, updated_at=changed)})
    old = token("maria", issued=changed - timedelta(hours=1))
    assert (await client.get("/api/v1/admin/me", headers=bearer(old))).status_code == 401
    without_iat = token("maria")
    assert (await client.get("/api/v1/admin/me", headers=bearer(without_iat))).status_code == 401
    new = token("maria", issued=datetime.now(UTC))  # login depois da troca
    assert (await client.get("/api/v1/admin/me", headers=bearer(new))).status_code == 200


@pytest.mark.asyncio
async def test_usuario_do_env_entra_sem_estar_no_banco(client, monkeypatch):
    users(monkeypatch, {})
    r = await client.get("/api/v1/admin/me", headers=bearer(auth.create_access_token(auth.ADMIN_USER)))
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_banco_fora_do_ar_falha_fechado(client, monkeypatch):
    users(monkeypatch, broken=True)
    r = await client.get("/api/v1/admin/me", headers=bearer(auth.create_access_token("maria")))
    assert r.status_code == 503
    # o admin do .env não depende do banco
    r = await client.get("/api/v1/admin/me", headers=bearer(auth.create_access_token(auth.ADMIN_USER)))
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_refresh_de_usuario_apagado_e_recusado(client, monkeypatch):
    users(monkeypatch, {"maria": SimpleNamespace(active=True, updated_at=None)})
    rt = auth.create_refresh_token("maria")
    ok = await client.post("/auth/refresh", json={"refresh_token": rt})
    assert ok.status_code == 200 and jwt.decode(ok.json()["access_token"], options={"verify_signature": False})["iat"]
    users(monkeypatch, {})
    assert (await client.post("/auth/refresh", json={"refresh_token": rt})).status_code == 401


@pytest.mark.asyncio
async def test_nao_apaga_usuario_do_auth_users(monkeypatch):
    from backend.admin import service as admin_svc
    monkeypatch.setattr(admin_svc, "_load_extra_users", lambda: {"convidado": "hash"})
    with pytest.raises(ValueError, match="AUTH_USERS"):
        await admin_svc.delete_user("convidado")


@pytest.mark.asyncio
async def test_usuario_do_env_desativado_no_banco_nao_entra(client, monkeypatch):
    # o registro do banco vale mais que o .env
    monkeypatch.setattr(auth, "_load_extra_users", lambda: {"convidado": "hash"})
    users(monkeypatch, {"convidado": SimpleNamespace(active=False, updated_at=None)})
    r = await client.get("/api/v1/admin/me", headers=bearer(auth.create_access_token("convidado")))
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_banco_fora_do_ar_usuario_do_auth_users_nao_entra(client, monkeypatch):
    # pode ter sido desativado ou trocado a senha no banco: sem o banco, não dá para conferir
    monkeypatch.setattr(auth, "_load_extra_users", lambda: {"convidado": auth.pwd_context.hash("senha-de-teste")})
    users(monkeypatch, broken=True)
    r = await client.get("/api/v1/admin/me", headers=bearer(auth.create_access_token("convidado")))
    assert r.status_code == 503
    r = await client.post("/auth/token", data={"username": "convidado", "password": "senha-de-teste"})
    assert r.status_code == 503
