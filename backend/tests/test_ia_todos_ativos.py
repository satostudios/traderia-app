"""IA em todos os ativos do Screener e "Minhas IAs" em Screener, Melhores ativos e notícias."""
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.ai_engine import litellm_client as lc
from backend.ai_engine import user_providers as up
from backend.collectors import best_tips as bt
from backend.collectors import news_collector as nc
from backend.collectors import screener as sc

GATEWAY_ENVS = ("GROQ_API_KEY", "MISTRAL_API_KEY", "GOOGLE_AI_API_KEY", "DEEPSEEK_API_KEY", "OPENROUTER_API_KEY")


@pytest.fixture
def sem_chaves(monkeypatch):
    for env in GATEWAY_ENVS:
        monkeypatch.delenv(env, raising=False)


class MinhaIA:
    """Imita o UserAIClient: devolve o JSON pedido e o nome dado pelo usuário."""
    def __init__(self, resposta, nome="Minha OpenRouter"):
        self.resposta, self.nome, self.prompts = resposta, nome, []

    async def analyze(self, prompt):
        self.prompts.append(prompt)
        return {**self.resposta, "success": True, "ia": "minha_openrouter_2", "ia_nome": self.nome,
                "usage": {"prompt_tokens": 1, "completion_tokens": 1}}


def test_gateway_so_conta_modelo_com_chave(sem_chaves, monkeypatch):
    assert lc.gateway_model_configured("groq-primary") is False
    monkeypatch.setenv("GROQ_API_KEY", "x")
    assert lc.gateway_model_configured("groq-primary") is True
    assert lc.gateway_model_configured("ollama-qwen25") is True      # não depende de chave
    monkeypatch.setenv("MISTRAL_API_KEY", "# free → https://console.mistral.ai")   # comentário do .env
    assert lc.gateway_model_configured("mistral-primary") is False


@pytest.mark.asyncio
async def test_minha_ia_leva_o_nome_dado(monkeypatch):
    cli = up.UserAIClient("minha_openrouter_2", "openrouter", "m", "k", name="Minha OpenRouter")
    monkeypatch.setattr(cli, "_chat", AsyncMock(return_value={"choices": [{"message": {"content": '{"score_confianca": 70}'}}]}))
    out = await cli.analyze("p")
    assert out["success"] and out["ia_nome"] == "Minha OpenRouter"


def _hit(ticker, forca, filtro):
    return {"ticker": ticker, "close": 10.0, "rsi": 50, "macd": 0.1, "macd_signal": 0.05, "signals": [],
            "trend": "alta", "bollinger": {}, "volume": {"relative": 1.0}, "pivots": {}, "ma_ribbon": None,
            "filtro_tecnico": filtro, "forca_tecnica": forca, "ai_analysis": None}


async def _run_screener(monkeypatch, user_clients):
    tickers = [f"T{i}" for i in range(8)]
    dados = {t: _hit(t, forca=i, filtro=(i >= 6)) for i, t in enumerate(tickers)}
    monkeypatch.setattr(sc, "MARKET_TICKERS", {"brasil": tickers})
    monkeypatch.setattr(sc, "_screen_ticker", lambda t, keep_all=False: dict(dados[t]))
    monkeypatch.setattr(sc, "_fetch_mtf_data", lambda t: {})
    monkeypatch.setattr(sc, "_fetch_fundamentals_and_news", lambda t: {"fundamentals": {}, "news": []})
    monkeypatch.setattr(lc, "await_ollama_idle", AsyncMock(return_value=True))
    monkeypatch.setattr(up, "load_enabled_clients", AsyncMock(return_value=user_clients))
    chamadas = []

    async def fake_ai(hit, extra, use_local=True, user_clients=None):
        chamadas.append((hit["ticker"], use_local))
        return {"consensus": {"score_confianca": 70}, "individual_ais": {}}
    monkeypatch.setattr(sc, "_analyze_hit_with_ai", fake_ai)
    return await sc.run_screener_for_market("brasil"), chamadas


@pytest.mark.asyncio
async def test_screener_analisa_todos_os_ativos(sem_chaves, monkeypatch):
    out, chamadas = await _run_screener(monkeypatch, {"minha_openrouter_2": MinhaIA({})})
    ordem = [h["ticker"] for h in out["hits"]]
    assert ordem == ["T7", "T6", "T5", "T4", "T3", "T2", "T1", "T0"]          # filtro e força primeiro
    completos = {t for t, local in chamadas if local}
    assert completos == {"T7", "T6", "T5", "T4", "T3"}                        # 5 mais fortes com IA local
    assert {t for t, local in chamadas if not local} == {"T2", "T1", "T0"}     # demais só por API
    assert [h["nivel_analise"] for h in out["hits"]] == ["completa"] * 5 + ["api"] * 3
    assert out["com_filtro"] == 2 and out["analise_completa"] == 5 and out["scanned"] == 8


@pytest.mark.asyncio
async def test_screener_sem_api_deixa_os_demais_so_com_indicadores(sem_chaves, monkeypatch):
    monkeypatch.delenv("LITELLM_API_URL", raising=False)
    out, chamadas = await _run_screener(monkeypatch, {})
    assert len(chamadas) == 5 and all(local for _, local in chamadas)
    assert [h["nivel_analise"] for h in out["hits"][5:]] == ["sem_ia"] * 3


@pytest.mark.asyncio
async def test_consenso_do_ativo_inclui_minhas_ias_e_pula_gateway_sem_chave(sem_chaves, monkeypatch):
    monkeypatch.setenv("LITELLM_API_URL", "http://litellm:4000")
    minha = MinhaIA({"score_confianca": 90, "adequado_swing": True, "swing_trade": {"direcao": "compra"}})
    out = await sc._analyze_hit_with_ai(_hit("PETR4.SA", 5, True), {"fundamentals": {}, "news": []},
                                        use_local=False, user_clients={"minha_openrouter_2": minha})
    assert list(out["individual_ais"]) == ["minha_openrouter_2"]               # sem gateway sem chave, sem IA local
    assert out["individual_ais"]["minha_openrouter_2"]["ia_nome"] == "Minha OpenRouter"
    assert "Nenhum sinal técnico forte" in minha.prompts[0]                     # ativo fora do filtro


@pytest.mark.asyncio
async def test_melhores_ativos_usam_minhas_ias(sem_chaves, monkeypatch):
    minha = MinhaIA({"candidatos": [{"ticker": "VALE3.SA"}]})
    monkeypatch.setattr(up, "load_enabled_clients", AsyncMock(return_value={"minha_openrouter_2": minha}))
    out = await bt._call_ai_consensus("escolha os ativos")
    assert out == {"candidatos": [{"ticker": "VALE3.SA"}]}


@pytest.mark.asyncio
async def test_noticias_usam_minhas_ias(sem_chaves, monkeypatch):
    minha = MinhaIA({"resumo": "Bolsa sobe com commodities e juros estáveis no dia."})
    monkeypatch.setattr(up, "load_enabled_clients", AsyncMock(return_value={"minha_openrouter_2": minha}))
    out = await nc._summarize_with_litellm_consensus([{"title": "Manchete"}], "Brasil")
    assert out == "Bolsa sobe com commodities e juros estáveis no dia."

