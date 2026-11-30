"""API das carteiras com banco SQLite em memória e séries de mercado sintéticas (fictícias)."""
from datetime import date, timedelta
from decimal import Decimal as Dec

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from backend.api.auth import create_access_token
from backend.main import app
from backend.models.database import Base
from backend.models.portfolio import PORTFOLIO_TABLES
from backend.portfolio import market_data as md
from backend.portfolio import service as svc
from backend.portfolio.calendar_br import business_days

# Datas do teste: deslocamentos (em dias) a partir de uma data de referência.
REF = date(2026, 11, 5)


def dia(n):
    return REF + timedelta(days=n)


def iso(n):
    return dia(n).isoformat()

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
DAYS = business_days(dia(-672), dia(-219))


def _px(ticker):
    if ticker == "ABCD3":
        return {d: (Dec(20) if d < dia(-289) else Dec(25)) for d in DAYS}
    if ticker == "^BVSP":
        return {d: Dec(100000) + i for i, d in enumerate(DAYS)}
    if ticker == "WXYZ4":
        return {d: Dec(10) + Dec(i) / 100 for i, d in enumerate(DAYS)}
    return {}


async def fake_stock(session, ticker, start, end):
    px = {d: v for d, v in _px(ticker).items() if start <= d <= end}
    return {"px": px, "pxadj": px, "tr": px, "splits": [], "dividendos": [], "fonte": f"fixture {ticker}",
            "ultima_data": max(px) if px else None, "erro": None if px else f"o provedor não tem cotações para {ticker}"}


async def fake_bcb(session, name, start, end):
    if name == "cdi":
        data = {d: Dec("0.05") for d in DAYS if start <= d <= end}
    elif name == "poupanca":
        data = {}
        x = start
        while x <= end:
            data[x] = Dec("0.6")
            x += timedelta(days=1)
    else:
        data = {}
    return {"dados": data, "fonte": f"fixture {name}", "unidade": "", "ultima_data": max(data) if data else None,
            "atualizado_em": None, "erro": None}


@pytest_asyncio.fixture
async def client(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    async with engine.begin() as c:
        await c.run_sync(Base.metadata.create_all, tables=PORTFOLIO_TABLES)
    svc.set_session_factory(async_sessionmaker(engine, expire_on_commit=False))
    monkeypatch.setattr(md, "stock_series", fake_stock)
    monkeypatch.setattr(md, "bcb_series", fake_bcb)
    monkeypatch.setattr(md, "instrument_info", lambda t: {"name": f"Empresa {t}"})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
        yield c
    svc.set_session_factory(None)
    await engine.dispose()


async def _new(c, name="Minha", mode="registro", h=H_A, **kw):
    r = await c.post("/api/v1/carteiras", json={"name": name, "mode": mode, **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.mark.asyncio
async def test_crud_persistencia_e_isolamento(client):
    c = client
    pid = await _new(c)
    assert (await c.get("/api/v1/carteiras", headers=H_A)).json()[0]["nome"] == "Minha"
    # outro usuário não vê nem altera
    assert (await c.get("/api/v1/carteiras", headers=H_B)).json() == []
    assert (await c.get(f"/api/v1/carteiras/{pid}", headers=H_B)).status_code == 404
    assert (await c.delete(f"/api/v1/carteiras/{pid}", headers=H_B)).status_code == 404
    assert (await c.post(f"/api/v1/carteiras/{pid}/fluxos", headers=H_B,
                         json={"date": iso(-304), "kind": "aporte", "amount": "100"})).status_code == 404
    # renomear e duplicar
    r = await c.patch(f"/api/v1/carteiras/{pid}", json={"name": "Renomeada"}, headers=H_A)
    assert r.json()["nome"] == "Renomeada"
    await c.post(f"/api/v1/carteiras/{pid}/fluxos", json={"date": iso(-304), "kind": "aporte", "amount": "5000"}, headers=H_A)
    dup = (await c.post(f"/api/v1/carteiras/{pid}/duplicar", json={}, headers=H_A)).json()
    assert dup["nome"] == "Renomeada (cópia)" and dup["contagem"]["fluxos"] == 1
    # auditoria registra criação e alteração
    aud = (await c.get(f"/api/v1/carteiras/{pid}/auditoria", headers=H_A)).json()
    assert {a["action"] for a in aud} >= {"criar", "alterar"}
    # excluir
    assert (await c.delete(f"/api/v1/carteiras/{pid}", headers=H_A)).status_code == 204
    assert (await c.get(f"/api/v1/carteiras/{pid}", headers=H_A)).status_code == 404


@pytest.mark.asyncio
async def test_operacoes_preco_medio_e_validacoes(client):
    c = client
    pid = await _new(c)
    url = f"/api/v1/carteiras/{pid}/operacoes"
    r = await c.post(url, json={"ticker": "ABCD3", "date": iso(-304), "side": "compra", "quantity": 1, "unit": "lotes", "price": "20"}, headers=H_A)
    assert r.status_code == 201 and r.json()["quantidade"] == 100
    r = await c.post(url, json={"ticker": "ABCD3F", "date": iso(-303), "side": "compra", "quantity": 50, "price": "26", "market": "fracionario"}, headers=H_A)
    assert r.status_code == 201 and r.json()["ticker"] == "ABCD3"     # fracionário consolida no base
    # mercado padrão exige múltiplo do lote
    r = await c.post(url, json={"ticker": "ABCD3", "date": iso(-302), "side": "compra", "quantity": 35, "price": "20"}, headers=H_A)
    assert r.status_code == 422
    # venda acima da posição
    r = await c.post(url, json={"ticker": "ABCD3", "date": iso(-302), "side": "venda", "quantity": 200, "price": "25"}, headers=H_A)
    assert r.status_code == 422 and "acima da posição" in r.json()["detail"]
    sale = await c.post(url, json={"ticker": "ABCD3F", "date": iso(-301), "side": "venda", "quantity": 30, "price": "25", "market": "fracionario"}, headers=H_A)
    assert sale.status_code == 201
    # ticker inexistente no provedor
    r = await c.post(url, json={"ticker": "NADA3", "date": iso(-302), "side": "compra", "quantity": 100, "price": "1"}, headers=H_A)
    assert r.status_code == 422
    s = (await c.get(f"/api/v1/carteiras/{pid}/resumo?data={iso(-279)}", headers=H_A)).json()
    pos = s["posicoes"][0]
    assert pos["quantidade"] == 120 and Dec(pos["custo"]) == Dec(2640) and Dec(pos["preco_medio"]) == 22
    assert Dec(pos["realizado"]) == 90 and pos["lotes"] == 1 and pos["restante"] == 20
    assert Dec(pos["valor_mercado"]) == 3000 and Dec(pos["nao_realizado"]) == 360
    # compras sem aporte viram aporte automático (sem retorno inventado)
    assert Dec(s["aporte_automatico"]) == Dec(3300)
    # mais uma venda: sobram 30 ações
    r = await c.post(url, json={"ticker": "ABCD3", "date": iso(-300), "side": "venda", "quantity": 90, "price": "25",
                                "market": "fracionario"}, headers=H_A)
    assert r.status_code == 201
    # apagar a compra de 100 deixaria as vendas (120) a descoberto: recusado
    first = s["operacoes"][0]["id"]
    r = await c.delete(f"{url}/{first}", headers=H_A)
    assert r.status_code == 422 and "acima da posição" in r.json()["detail"]
    # correção recalcula o histórico: compra de 100 a 21 → PM (2100 + 1300) / 150
    r = await c.patch(f"{url}/{first}", json={"price": "21"}, headers=H_A)
    assert r.status_code == 200
    s = (await c.get(f"/api/v1/carteiras/{pid}/resumo?data={iso(-279)}", headers=H_A)).json()
    assert s["posicoes"][0]["quantidade"] == 30
    assert Dec(s["posicoes"][0]["custo"]) == Dec("680.00")


@pytest.mark.asyncio
async def test_resumo_sem_dias_uteis_ate_a_data(client):
    """Operação em fim de semana não pode virar 500 no resumo (Issue: KeyError 'posicoes')."""
    c = client
    pid = await _new(c)
    r = await c.post(f"/api/v1/carteiras/{pid}/operacoes", json={
        "ticker": "ABCD3", "date": iso(-305), "side": "compra",
        "quantity": 100, "price": "20"}, headers=H_A)
    assert r.status_code == 201, r.text
    resp = await c.get(f"/api/v1/carteiras/{pid}/resumo?data={iso(-305)}", headers=H_A)
    assert resp.status_code == 200, resp.text
    s = resp.json()
    assert s["estado"] == "ok" and s["data"] == iso(-305)
    assert s["patrimonio"] is None and s["composicao"] == {}  # serie vazia, resumo completo
    assert s["posicoes"][0]["quantidade"] == 100
    assert Dec(s["aporte_automatico"]) == Dec(2000)
    assert "Sem dias úteis" in s["avisos"][0]


@pytest.mark.asyncio
async def test_eventos_idempotentes_e_fracoes(client):
    c = client
    pid = await _new(c)
    await c.post(f"/api/v1/carteiras/{pid}/operacoes", json={"ticker": "ABCD3", "date": iso(-304), "side": "compra",
                                                             "quantity": 100, "price": "20"}, headers=H_A)
    ev = {"ticker": "ABCD3", "kind": "grupamento", "date": iso(-297), "new_shares": 1, "old_shares": 10,
          "external_id": "B3-123", "source": "comunicado fictício", "status": "confirmado"}
    assert (await c.post("/api/v1/carteiras/eventos", json=ev, headers=H_A)).status_code == 201
    assert (await c.post("/api/v1/carteiras/eventos", json=ev, headers=H_A)).status_code == 422   # duplicado
    s = (await c.get(f"/api/v1/carteiras/{pid}/resumo?data={iso(-294)}", headers=H_A)).json()
    assert s["posicoes"][0]["quantidade"] == 10 and Dec(s["posicoes"][0]["preco_medio"]) == 200
    # desdobramento ao contrário é recusado
    bad = {**ev, "kind": "desdobramento", "external_id": "x"}
    assert (await c.post("/api/v1/carteiras/eventos", json=bad, headers=H_A)).status_code == 422
    # outro usuário não vê o evento
    assert (await c.get("/api/v1/carteiras/eventos", headers=H_B)).json() == []


@pytest.mark.asyncio
async def test_poupanca_cdb_e_comparacao(client):
    c = client
    a = await _new(c, "Renda fixa")
    await c.post(f"/api/v1/carteiras/{a}/fluxos", json={"date": iso(-521), "kind": "aporte", "amount": "3000"}, headers=H_A)
    acc = (await c.post(f"/api/v1/carteiras/{a}/poupancas", json={"label": "Poupança"}, headers=H_A)).json()
    r = await c.post(f"/api/v1/carteiras/{a}/poupancas/{acc['id']}/movimentos",
                     json={"date": iso(-521), "kind": "aporte", "amount": "1000"}, headers=H_A)
    assert r.status_code == 201
    r = await c.post(f"/api/v1/carteiras/{a}/poupancas/{acc['id']}/movimentos",
                     json={"date": iso(-520), "kind": "resgate", "amount": "5000"}, headers=H_A)
    assert r.status_code == 422
    r = await c.post(f"/api/v1/carteiras/{a}/cdbs", json={"issuer": "Banco Fictício", "date": iso(-521), "principal": "2000",
                                                          "rate_type": "pos_cdi", "rate": "110", "maturity": "2027-06-01"}, headers=H_A)
    assert r.status_code == 201
    bad = await c.post(f"/api/v1/carteiras/{a}/cdbs", json={"issuer": "X", "date": iso(-521), "principal": "1",
                                                            "rate_type": "pos_cdi", "rate": "100", "maturity": iso(-673)}, headers=H_A)
    assert bad.status_code == 422
    s = (await c.get(f"/api/v1/carteiras/{a}/resumo?data={iso(-248)}", headers=H_A)).json()
    # 9 aniversários mensais até a data do resumo, a 0,6%: 1000 × 1,006^9
    assert Dec(s["poupancas"][0]["saldo"]) == (Dec(1000) * Dec("1.006") ** 9).quantize(Dec("0.01"))
    assert s["poupancas"][0]["proximo_aniversario"] == iso(-217)
    assert Dec(s["cdbs"][0]["saldo_bruto"]) > 2000
    assert Dec(s["patrimonio"]) == Dec(s["poupancas"][0]["saldo"]) + Dec(s["cdbs"][0]["saldo_bruto"])  # caixa zerado

    # simulada por pesos
    b = await _new(c, "Simulada", "simulada", start_date=iso(-521), settings={"capital": 10000})
    r = await c.put(f"/api/v1/carteiras/{b}/pesos", json={"items": [{"kind": "acao", "ticker": "WXYZ4", "weight": 60},
                                                                    {"kind": "cdb_pos", "rate": 100, "weight": 40}]}, headers=H_A)
    assert r.status_code == 200
    r = await c.put(f"/api/v1/carteiras/{b}/pesos", json={"items": [{"kind": "caixa", "weight": 50}]}, headers=H_A)
    assert r.status_code == 422
    sim = (await c.get(f"/api/v1/carteiras/{b}/resumo?data={iso(-248)}", headers=H_A)).json()
    assert sim["simulacao"]["negociavel"] is True

    cmp_ = (await c.post("/api/v1/carteiras/comparar", json={"ids": [a, b], "period": "6M", "end": iso(-248),
                                                             "benchmarks": ["cdi", "poupanca", "ibovespa"],
                                                             "cdi_sim": {"capital": 1000, "pct": 100}}, headers=H_A)).json()
    assert cmp_["estado"] == "ok"
    assert {x["id"] for x in cmp_["referencias"]} == {"cdi", "cdi_sim", "poupanca", "ibovespa"}
    assert len(cmp_["carteiras"]) == 2 and cmp_["carteiras"][0]["metricas"]["retorno"] is not None
    assert cmp_["carteiras"][0]["pct_cdi"] is not None
    # carteira de outra pessoa não entra na comparação
    r = await c.post("/api/v1/carteiras/comparar", json={"ids": [a]}, headers=H_B)
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_montecarlo_dono_parametros_e_validacao(client):
    c = client
    a = await _new(c, "Com histórico")
    await c.post(f"/api/v1/carteiras/{a}/fluxos", json={"date": iso(-521), "kind": "aporte", "amount": "3000"}, headers=H_A)
    acc = (await c.post(f"/api/v1/carteiras/{a}/poupancas", json={"label": "Poupança"}, headers=H_A)).json()
    await c.post(f"/api/v1/carteiras/{a}/poupancas/{acc['id']}/movimentos",
                 json={"date": iso(-521), "kind": "aporte", "amount": "1000"}, headers=H_A)

    body = {"modo": "padrao", "anos": 1, "capital": "1000", "aporte_mensal": "100",
            "simulacoes": 100, "semente": 7, "data_base": iso(-248)}
    r = await c.post(f"/api/v1/carteiras/{a}/montecarlo", json=body, headers=H_A)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["estado"] == "ok" and d["carteira"]["nome"] == "Com histórico"
    assert d["parametros"]["modo"] == "padrao" and d["parametros"]["semente"] == 7
    assert [x["id"] for x in d["linhas"]] == ["p10", "p25", "p50", "p75", "p90"]
    assert len(d["linhas"][0]["points"]) == 12
    assert d["periodo_historico"]["n_retornos"] >= 20

    # modo personalizado não exige histórico, mas exige retorno e volatilidade
    b = await _new(c, "Sem histórico")
    custom = {"modo": "personalizado", "capital": "1000", "anos": 1, "data_base": iso(-248),
              "retorno_anual_pct": "10", "volatilidade_anual_pct": "20", "simulacoes": 100, "semente": 7}
    r = await c.post(f"/api/v1/carteiras/{b}/montecarlo", json=custom, headers=H_A)
    assert r.status_code == 200, r.text
    assert r.json()["estado"] == "ok" and r.json()["parametros"]["retorno_anual_pct"] == "10"

    # carteira de outro usuário não entra na simulação
    assert (await c.post(f"/api/v1/carteiras/{a}/montecarlo", json=body, headers=H_B)).status_code == 404
    assert (await c.post(f"/api/v1/carteiras/{b}/montecarlo", json={**custom, "volatilidade_anual_pct": None},
                         headers=H_A)).status_code == 422
    assert (await c.post(f"/api/v1/carteiras/{b}/montecarlo", json={**custom, "simulacoes": 99},
                         headers=H_A)).status_code == 422
    assert (await c.post(f"/api/v1/carteiras/{b}/montecarlo", json={**custom, "data_base": "2999-01-01"},
                         headers=H_A)).status_code == 422


@pytest.mark.asyncio
async def test_calculadoras(client):
    c = client
    r = (await c.post("/api/v1/carteiras/ferramentas/preco-medio", headers=H_A, json={
        "operations": [{"date": iso(-304), "side": "compra", "quantity": 100, "price": "20"},
                       {"date": iso(-303), "side": "compra", "quantity": 50, "price": "26"},
                       {"date": iso(-302), "side": "venda", "quantity": 30, "price": "25"}], "quote": "25"})).json()
    assert r["quantidade"] == 120 and r["custo"] == "2640.00" and Dec(r["preco_medio"]) == 22 and r["realizado"] == "90.00"
    r = (await c.post("/api/v1/carteiras/ferramentas/lote", headers=H_A,
                      json={"quantity": 135, "lot": 100, "price": "10", "costs": "1", "market": "padrao"})).json()
    assert r["lotes"] == 1 and r["restante"] == 35 and r["valido_no_mercado"] is False and r["desembolso_compra"] == "1351.00"
    r = (await c.post("/api/v1/carteiras/ferramentas/evento", headers=H_A,
                      json={"quantity": 105, "avg_price": "20", "new_shares": 1, "old_shares": 10})).json()
    assert r["depois"]["quantidade"] == 10 and Dec(r["fracao"]["custo"]) == 100
    assert (await c.post("/api/v1/carteiras/ferramentas/lote", json={"quantity": 1, "price": "1"})).status_code == 401


@pytest.mark.asyncio
async def test_datas_fora_da_janela_sao_recusadas(client):
    c = client
    pid = await _new(c)
    bad = [
        ("POST", f"/api/v1/carteiras/{pid}/fluxos", {"date": "0001-01-01", "kind": "aporte", "amount": "10"}),
        ("POST", f"/api/v1/carteiras/{pid}/fluxos", {"date": "2999-01-01", "kind": "aporte", "amount": "10"}),
        ("POST", f"/api/v1/carteiras/{pid}/operacoes", {"ticker": "ABCD3", "date": (svc.MIN_DATE - timedelta(days=1)).isoformat(), "side": "compra", "quantity": 100, "price": "1"}),
        ("POST", f"/api/v1/carteiras/{pid}/cdbs", {"issuer": "X", "date": iso(-672), "principal": "1", "rate_type": "pre",
                                                   "rate": "10", "maturity": "9999-12-31"}),
        ("POST", "/api/v1/carteiras", {"name": "Velha", "mode": "simulada", "start_date": "1800-01-01"}),
        ("POST", "/api/v1/carteiras/comparar", {"ids": [pid], "period": "custom", "start": "0001-01-01"}),
    ]
    for method, url, body in bad:
        r = await c.request(method, url, json=body, headers=H_A)
        assert r.status_code == 422, (url, r.status_code, r.text)
    r = await c.get(f"/api/v1/carteiras/{pid}/resumo?data=0001-01-01", headers=H_A)
    assert r.status_code == 422
