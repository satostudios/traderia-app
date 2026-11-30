"""Banco reserva: gera o arquivo, carrega sem sobrescrever, não duplica e desfaz só o que inseriu."""
import json
from datetime import UTC, datetime

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.pool import StaticPool

from backend.models.database import AIResponse, BacktestSnapshot, BestTip, DailyReport
from backend.models.reserve import RESERVE_TABLES
from backend.reserve import service as rs
from backend.scripts.build_reserve_dataset import build


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(type_, compiler, **kw):  # só para o SQLite dos testes
    return "JSON"


def _dt(s):
    return {"__type__": "datetime", "value": s}


def _report(rid, pid, day, synthetic):
    rj = {"pipeline_id": pid, "ai_analysis": {"consensus": {"sentimento_geral": "neutro", "score_confianca": 60}},
          "news": {"brasil": {"articles": [{"title": f"Manchete {day}", "source": "Valor"}]}},
          "mlops": {"synthetic_backfill": {"enabled": True, "tag": "synthetic_backfill_v1"}} if synthetic else {}}
    return {"id": rid, "pipeline_id": pid, "report_date": _dt(f"{day}T00:00:00+00:00"),
            "generated_at": _dt(f"{day}T13:19:00+00:00"), "report_json": rj, "elapsed_sec": 10.0}


def _ai(rid, pid, day, provider):
    return {"id": rid * 10, "report_id": rid, "report_date": _dt(f"{day}T00:00:00+00:00"), "pipeline_id": pid,
            "provider": provider, "model": "m", "success": True, "sentimento_geral": "neutro", "score_confianca": 60,
            "resumo_executivo": "ok", "response_json": {}, "prompt_tokens": 1, "completion_tokens": 1,
            "cost_usd": 0.0, "latency_ms": 5, "error_message": None}


def _tip(rid, day, ticker):
    return {"id": rid * 100, "report_id": rid, "report_date": _dt(f"{day}T00:00:00+00:00"), "market_key": "brasil",
            "flag": "BR", "ticker": ticker, "nome": ticker, "pais": "Brasil", "setor": "Energia", "score": 90,
            "justificativa": "x", "entrada": 10.0, "stop": 9.0, "alvo1": 11.0, "alvo2": 12.0, "risco_retorno": "1:2",
            "horizonte": "curto", "tendencia_pais": "alta", "forca_setor": "forte", "preco_atual": 10.0,
            "rsi": 50.0, "atr_pct": 2.0}


@pytest.fixture
def dataset(tmp_path):
    reports = [_report(1, "20261109_131900", "2026-11-09", True),
               _report(2, "20261110_131900", "2026-11-10", True),
               _report(3, "20261112_085513", "2026-11-12", False)]
    export = {"format": "traderia-db-json", "version": 1, "exported_at": "2026-11-29T19:53:13+00:00", "tables": [
        {"name": "daily_reports", "rows": reports},
        {"name": "ai_responses", "rows": [_ai(1, "20261109_131900", "2026-11-09", "groq"),
                                          _ai(1, "20261109_131900", "2026-11-09", "groq"),  # duplicada
                                          _ai(3, "20261112_085513", "2026-11-12", "gemini")]},
        {"name": "best_tips", "rows": [_tip(1, "2026-11-09", "PETR4.SA"), _tip(2, "2026-11-10", "VALE3.SA")]},
        {"name": "legal_acceptances", "rows": [{"id": 1, "owner": "admin"}]},
        {"name": "pf_audit", "rows": [{"id": 1, "owner": "admin"}]},
    ]}
    src = tmp_path / "export.json"
    src.write_text(json.dumps(export), encoding="utf-8")
    out = tmp_path / "reserva.jsonl.xz"
    info = build(src, out)
    return out, info


@pytest_asyncio.fixture
async def maker():
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    tables = [DailyReport.__table__, AIResponse.__table__, BestTip.__table__, BacktestSnapshot.__table__] + RESERVE_TABLES
    async with engine.begin() as c:
        await c.run_sync(DailyReport.metadata.create_all, tables=tables)
    m = async_sessionmaker(engine, expire_on_commit=False)
    rs.set_session_factory(m)
    yield m
    rs.set_session_factory(None)
    await engine.dispose()


async def _count(m, model):
    async with m() as s:
        return (await s.execute(select(func.count()).select_from(model))).scalar()


def test_arquivo_leva_so_dados_de_mercado(dataset):
    out, info = dataset
    header = rs.read_header(out)
    assert info["contagem"] == {"relatorios": 3, "simulados": 2, "reais": 1, "respostas_ia": 2, "best_tips": 2}
    assert header["origem"]["tabelas_omitidas"] == ["legal_acceptances", "pf_audit"]
    bundles = list(rs.iter_bundles(out))
    assert [set(b) for b in bundles] == [{"report", "ai_responses", "best_tips"}] * 3
    assert all("admin" not in json.dumps(b) for b in bundles)


@pytest.mark.asyncio
async def test_carrega_marca_origem_e_nao_repete(dataset, maker):
    out, _ = dataset
    async with maker() as s, s.begin():
        s.add(BacktestSnapshot(computed_at=datetime.now(UTC), days=30, min_score=85, result_json={}))
    r = await rs.import_reserve(out)
    assert r["status"] == "carregado" and r["inseridos_agora"] == 3
    assert await _count(maker, DailyReport) == 3
    assert await _count(maker, AIResponse) == 2
    assert await _count(maker, BestTip) == 2
    assert await _count(maker, BacktestSnapshot) == 0  # cache do backtest refeito com a reserva

    async with maker() as s:
        rows = (await s.execute(select(DailyReport).order_by(DailyReport.report_date))).scalars().all()
    assert [rs.report_origin(x.report_json) for x in rows] == ["simulado", "simulado", "real"]
    assert all(rs.reserve_mark(x.report_json)["tag"] == rs.TAG for x in rows)
    assert rows[0].report_date.date().isoformat() == "2026-11-09"

    again = await rs.import_reserve(out)
    assert again["status"] == "ja_carregado"
    forced = await rs.import_reserve(out, force=True)
    assert forced["inseridos_agora"] == 0 and forced["ja_existiam"] == 3
    assert await _count(maker, DailyReport) == 3


@pytest.mark.asyncio
async def test_analise_local_vale_mais_e_rollback_so_tira_a_reserva(dataset, maker):
    out, _ = dataset
    day = datetime(2026, 11, 10, tzinfo=UTC)
    async with maker() as s, s.begin():
        local = DailyReport(pipeline_id="20261110_101900", report_date=day, generated_at=day,
                            report_json={"pipeline_id": "20261110_101900", "mlops": {}}, elapsed_sec=1.0)
        s.add(local)
        await s.flush()
        s.add(BestTip(report_id=local.id, report_date=day, market_key="brasil", flag="BR", ticker="ITUB4.SA",
                      nome="Itaú", pais="Brasil", setor="Bancos", score=88, justificativa="local"))

    r = await rs.import_reserve(out)
    assert r["inseridos_agora"] == 2 and r["pulados_dia_com_analise_local"] == 1
    st = await rs.status(out)
    assert st["carregado"]["inseridos"] == 2 and "pipeline_ids" not in st["carregado"]

    gone = await rs.rollback()
    assert gone["removidos"] == 2
    async with maker() as s:
        left = (await s.execute(select(DailyReport.pipeline_id))).scalars().all()
        tips = (await s.execute(select(BestTip.ticker))).scalars().all()
    assert left == ["20261110_101900"] and tips == ["ITUB4.SA"]
    assert await _count(maker, AIResponse) == 0
    assert (await rs.status(out))["carregado"] is None


def test_arquivo_versionado_confere():
    if not rs.DEFAULT_FILE.exists():
        pytest.skip("arquivo do banco reserva ausente")
    h = rs.read_header(rs.DEFAULT_FILE)
    assert h["tag"] == rs.TAG
    assert h["contagem"]["relatorios"] == len(h["pipeline_ids"]) == len(set(h["pipeline_ids"]))
    omitted = set(h["origem"]["tabelas_omitidas"])
    assert {"legal_acceptances", "pf_audit", "user_ai_providers", "portfolios"} <= omitted


# ── Índice de medo dos dias simulados ────────────────────────────────────────

def _vol_simulado():
    return {"mlops": {"synthetic_backfill": {"enabled": True}},
            "volatility": {"brasil": {"volatility": {"annual_pct": 27.68, "daily_pct": 1.7},
                                      "fear_score": 69.2, "risk_level": "alto", "risk_color": "orange"}}}


def test_fix_synthetic_volatility_poe_o_medo_no_lugar_certo():
    from backend.analytics.volatility import risk_fields
    rj = _vol_simulado()
    assert rs.fix_synthetic_volatility(rj) == 1
    entry = rj["volatility"]["brasil"]
    assert entry["volatility"]["fear_score"] == risk_fields(27.68)["fear_score"] == 69.2
    assert entry["volatility"]["risk_level"] == "alto" and entry["volatility"]["risk_color"] == "#EF9F27"
    assert not any(k in entry for k in rs.RISK_KEYS)          # sai do nível errado
    assert rs.fix_synthetic_volatility(rj) == 0                # idempotente


def test_fix_synthetic_volatility_nao_mexe_em_dia_real():
    rj = _vol_simulado()
    rj["mlops"] = {}
    assert rs.fix_synthetic_volatility(rj) == 0
    assert "fear_score" not in rj["volatility"]["brasil"]["volatility"]


def test_backfill_grava_o_medo_dentro_de_volatility():
    from backend.analytics.volatility import risk_fields
    from backend.scripts.backfill_synthetic_reports import _volatility_payload
    bars = [{"Open": 100 + i, "High": 101 + i * 1.02, "Low": 99 + i * 0.98, "Close": 100 + (i % 5) * 1.5 + i, "Volume": 1}
            for i in range(30)]
    out = _volatility_payload("brasil", {"ibovespa": bars}, "ibovespa", "^BVSP")
    vol = out["volatility"]
    esperado = risk_fields(vol["annual_pct"])          # annual_pct gravado já vem arredondado
    assert abs(vol["fear_score"] - esperado["fear_score"]) <= 0.1
    assert vol["risk_color"] == {"muito_alto": "#E24B4A", "alto": "#EF9F27", "moderado": "#F9CB42",
                                 "baixo": "#1D9E75", "muito_baixo": "#0F6E56"}[vol["risk_level"]]
    assert not any(k in out for k in rs.RISK_KEYS)


def test_arquivo_reserva_tem_medo_igual_ao_da_analise_real():
    if not rs.DEFAULT_FILE.exists():
        pytest.skip("arquivo do banco reserva ausente")
    from backend.analytics.volatility import risk_fields
    simulados = conferidos = 0
    for b in rs.iter_bundles(rs.DEFAULT_FILE):
        rj = b["report"]["report_json"]
        if rs.report_origin(rj) != "simulado":
            continue
        simulados += 1
        for entry in rj["volatility"].values():
            if isinstance(entry, dict) and "volatility" in entry:
                inner = entry["volatility"]
                assert {k: inner[k] for k in rs.RISK_KEYS} == risk_fields(inner["annual_pct"])
                assert not any(k in entry for k in rs.RISK_KEYS)
                conferidos += 1
    assert simulados == 163 and conferidos == 163 * 12
