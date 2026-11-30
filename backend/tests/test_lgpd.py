"""LGPD: aceite versionado, exportação (acesso/portabilidade), exclusão e retenção."""
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from backend.ai_engine import user_providers as up
from backend.api.auth import create_access_token
from backend.legal import service as lg
from backend.main import app
from backend.models.database import Base, UserAIProvider
from backend.models.legal import LEGAL_TABLES
from backend.models.portfolio import PORTFOLIO_TABLES, PortfolioAudit
from backend.portfolio import service as svc

H_A = {"Authorization": f"Bearer {create_access_token('admin')}"}
H_B = {"Authorization": f"Bearer {create_access_token('outra_pessoa')}"}


@pytest.fixture(autouse=True)
def _segundo_usuario_existe(monkeypatch):
    """O login só aceita usuários que existem: 'outra_pessoa' passa a ser um usuário ativo do banco."""
    from types import SimpleNamespace
    from backend.api import auth

    async def fake(username):
        return SimpleNamespace(active=True, updated_at=None) if username == "outra_pessoa" else None
    monkeypatch.setattr(auth, "_get_db_user", fake)


@pytest_asyncio.fixture
async def ctx():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    async with engine.begin() as c:
        await c.run_sync(Base.metadata.create_all, tables=PORTFOLIO_TABLES + LEGAL_TABLES + [UserAIProvider.__table__])
    maker = async_sessionmaker(engine, expire_on_commit=False)
    svc.set_session_factory(maker)
    async with maker() as s, s.begin():
        s.add(UserAIProvider(name="Minha IA", provider="openrouter", model="x", api_key_enc=up.encrypt_key("sk-segredo-9876"),
                             key_last4="9876", enabled=True, created_at=datetime.now(UTC)))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c, maker
    svc.set_session_factory(None)
    await engine.dispose()


@pytest.mark.asyncio
async def test_info_publica_sem_login(ctx):
    c, _ = ctx
    r = await c.get("/api/v1/legal/info")
    assert r.status_code == 200
    assert r.json()["versoes"] == lg.VERSIONS


@pytest.mark.asyncio
async def test_aceite_versionado(ctx):
    c, _ = ctx
    assert (await c.get("/api/v1/conta/termos")).status_code == 401
    st = (await c.get("/api/v1/conta/termos", headers=H_A)).json()
    assert st["aceito"] is False and set(st["pendentes"]) == {"termos", "privacidade"}
    r = await c.post("/api/v1/conta/termos", json={"termos": "versao-antiga", "privacidade": lg.VERSIONS["privacidade"]}, headers=H_A)
    assert r.status_code == 409
    r = await c.post("/api/v1/conta/termos", json=lg.VERSIONS, headers=H_A)
    assert r.status_code == 200 and r.json()["aceito"] is True
    # aceitar de novo não duplica
    r = await c.post("/api/v1/conta/termos", json=lg.VERSIONS, headers=H_A)
    assert len(r.json()["aceites"]) == 2
    # outro usuário continua pendente
    assert (await c.get("/api/v1/conta/termos", headers=H_B)).json()["aceito"] is False


@pytest.mark.asyncio
async def test_exportar_e_excluir(ctx):
    c, _ = ctx
    await c.post("/api/v1/conta/termos", json=lg.VERSIONS, headers=H_A)
    pa = (await c.post("/api/v1/carteiras", json={"name": "Da A", "mode": "registro"}, headers=H_A)).json()["id"]
    await c.post(f"/api/v1/carteiras/{pa}/fluxos", json={"date": "2026-11-09", "kind": "aporte", "amount": "100"}, headers=H_A)
    pb = (await c.post("/api/v1/carteiras", json={"name": "Da B", "mode": "registro"}, headers=H_B)).json()["id"]

    exp = (await c.get("/api/v1/conta/meus-dados", headers=H_A)).json()
    assert [x["name"] for x in exp["carteiras"]] == ["Da A"]
    assert exp["carteiras"][0]["aportes_retiradas"][0]["amount"] == "100"
    assert len(exp["aceites"]) == 2 and exp["historico_alteracoes"]
    assert exp["ias_cadastradas"][0]["chave_final"] == "9876"
    assert "sk-segredo" not in str(exp)                     # a chave nunca sai
    exp_b = (await c.get("/api/v1/conta/meus-dados", headers=H_B)).json()
    assert [x["name"] for x in exp_b["carteiras"]] == ["Da B"] and exp_b["ias_cadastradas"] == []

    r = await c.post("/api/v1/conta/meus-dados/excluir", json={"confirmacao": "sim"}, headers=H_A)
    assert r.status_code == 422
    r = await c.post("/api/v1/conta/meus-dados/excluir", json={"confirmacao": "excluir meus dados"}, headers=H_A)
    assert r.status_code == 200 and r.json()["apagado"]["carteiras"] == 1 and r.json()["apagado"]["ias"] == 1
    assert (await c.get("/api/v1/carteiras", headers=H_A)).json() == []
    assert (await c.get("/api/v1/conta/termos", headers=H_A)).json()["aceito"] is False
    # os dados da outra pessoa ficam
    assert [x["nome"] for x in (await c.get("/api/v1/carteiras", headers=H_B)).json()] == ["Da B"]
    assert (await c.get(f"/api/v1/carteiras/{pb}", headers=H_B)).status_code == 200


@pytest.mark.asyncio
async def test_exclusao_de_outro_usuario_nao_apaga_ias_da_conta(ctx):
    c, maker = ctx
    r = await c.post("/api/v1/conta/meus-dados/excluir", json={"confirmacao": lg.DELETE_PHRASE}, headers=H_B)
    assert r.status_code == 200 and "ias" not in r.json()["apagado"]
    async with maker() as s:
        assert len((await s.execute(UserAIProvider.__table__.select())).all()) == 1


@pytest.mark.asyncio
async def test_retencao_do_historico(ctx):
    _, maker = ctx
    now = datetime.now(UTC)
    async with maker() as s, s.begin():
        s.add(PortfolioAudit(owner="admin", portfolio_id=1, entity="x", entity_id=1, action="criar", at=now - timedelta(days=2000)))
        s.add(PortfolioAudit(owner="admin", portfolio_id=1, entity="x", entity_id=2, action="criar", at=now - timedelta(days=10)))
    assert await lg.purge_old_audit(1825) == 1
    async with maker() as s:
        assert len((await s.execute(PortfolioAudit.__table__.select())).all()) == 1
