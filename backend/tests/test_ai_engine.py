import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from backend.ai_engine.orchestrator import AIOrchestrator
from backend.ai_engine.aggregator import ResponseAggregator
from backend.ai_engine.litellm_client import _looks_like_json
from backend.ai_engine.validation import validate_trade_consistency

@pytest.fixture
def aggregator():
    return ResponseAggregator()


def test_looks_like_json_detects_markdown_fenced_json():
    assert _looks_like_json('```json\n{"resumo": "x"')
    assert _looks_like_json('{"resumo": "x"}')
    assert not _looks_like_json("Resumo em texto puro")


@pytest.mark.asyncio
async def test_litellm_summarize_rejects_truncated_fenced_json(monkeypatch):
    from backend.ai_engine.litellm_client import LiteLLMClient

    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = {
        "choices": [{"message": {"content": '```json\n{"resumo": "cortado no meio'}}]
    }

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, *args, **kwargs):
            return response

    monkeypatch.setattr(
        "backend.ai_engine.litellm_client.httpx.AsyncClient", FakeAsyncClient
    )
    client = LiteLLMClient(model_name="groq-primary", client_id="test")
    client.base_url = "http://litellm:4000"

    assert await client.summarize("prompt") == "Não foi possível gerar o resumo no momento."

@pytest.fixture
def mock_ai_response():
    return {
        "sentimento_geral": "otimista",
        "score_confianca": 80,
        "mercados": {
            "brasil": {"sentimento": "otimista", "score": 85, "resumo": "Alta", "oportunidades": ["Ações"], "riscos": ["Juros"]},
            "eua": {"sentimento": "otimista", "score": 80, "resumo": "Alta", "oportunidades": ["Tech"], "riscos": ["Inflação"]},
            "alemanha": {"sentimento": "neutro", "score": 60, "resumo": "Estável", "oportunidades": [], "riscos": []},
            "inglaterra": {"sentimento": "neutro", "score": 60, "resumo": "Estável", "oportunidades": [], "riscos": []},
            "japao": {"sentimento": "pessimista", "score": 40, "resumo": "Queda", "oportunidades": [], "riscos": []},
            "turquia": {"sentimento": "pessimista", "score": 30, "resumo": "Queda", "oportunidades": [], "riscos": []},
        },
        "volatilidade_global": {"nivel": "moderado", "resumo": "Vol normal"},
        "recomendacoes_top3": [{"tipo": "compra", "ativo": "PETR4", "mercado": "brasil", "motivo": "Dividendos"}],
        "riscos_globais": [{"risco": "Guerra", "probabilidade": "baixa", "impacto": "alto"}],
        "resumo_executivo": "Cenário positivo global.",
    }

def test_aggregator_consensus(aggregator, mock_ai_response):
    responses = {
        "claude": {**mock_ai_response, "success": True, "score_confianca": 90},
        "chatgpt": {**mock_ai_response, "success": True, "score_confianca": 70, "sentimento_geral": "neutro"},
    }
    result = aggregator.aggregate(responses)
    assert result["sentimento_geral"] == "otimista"
    assert result["score_confianca"] == 81.2
    assert "brasil" in result["mercados"]
    assert result["ia_agreement_pct"] == 50.0

def test_aggregator_single_response(aggregator, mock_ai_response):
    responses = {"claude": {**mock_ai_response, "success": True}}
    result = aggregator.aggregate(responses)
    assert result["sentimento_geral"] == "otimista"
    assert result["score_confianca"] == 80.0
    assert len(result["ias_disponiveis"]) == 1
    assert result["ia_agreement_pct"] == 100.0

def test_aggregator_sentimento_pessimista(aggregator, mock_ai_response):
    responses = {
        "ia1": {**mock_ai_response, "success": True, "sentimento_geral": "pessimista", "score_confianca": 90},
        "ia2": {**mock_ai_response, "success": True, "sentimento_geral": "pessimista", "score_confianca": 70},
    }
    result = aggregator.aggregate(responses)
    assert result["sentimento_geral"] == "pessimista"

def test_aggregator_sentimento_equally_split(aggregator, mock_ai_response):
    responses = {
        "ia1": {**mock_ai_response, "success": True, "sentimento_geral": "otimista", "score_confianca": 80},
        "ia2": {**mock_ai_response, "success": True, "sentimento_geral": "neutro", "score_confianca": 80},
        "ia3": {**mock_ai_response, "success": True, "sentimento_geral": "pessimista", "score_confianca": 80},
    }
    result = aggregator.aggregate(responses)
    assert result["sentimento_geral"] == "neutro"

def test_aggregator_all_failed(aggregator):
    responses = {
        "claude": {"error": "API Key missing", "success": False},
        "chatgpt": {"error": "Timeout", "success": False},
    }
    result = aggregator.aggregate(responses)
    assert "error" in result

def test_aggregator_partial_failure(aggregator, mock_ai_response):
    responses = {
        "boa": {**mock_ai_response, "success": True},
        "ruim": {"error": "Timeout", "success": False},
    }
    result = aggregator.aggregate(responses)
    assert "error" not in result
    assert len(result["ias_disponiveis"]) == 1
    assert len(result["ias_com_erro"]) == 1
    assert "ruim" in result["ias_com_erro"]

def test_aggregator_market_missing_data(aggregator, mock_ai_response):
    """Quando apenas uma IA tem dados para um mercado, o score deve ser renormalizado
    pelo peso efetivo daquela IA — não diluído pela ausência das outras (AUDIT-07)."""
    resp1 = {**mock_ai_response, "success": True, "mercados": {"brasil": {"sentimento": "otimista", "score": 90, "resumo": "Alta", "oportunidades": [], "riscos": []}}}
    resp2 = {**mock_ai_response, "success": True, "mercados": {}}
    result = aggregator.aggregate({"ia1": resp1, "ia2": resp2})
    # Score deve ser 90.0 (renormalizado pelo peso da única IA que respondeu),
    # NÃO 45.0 (que seria a diluição incorreta do comportamento anterior ao AUDIT-07).
    assert result["mercados"]["brasil"]["score"] == 90.0
    assert result["mercados"]["eua"]["score"] == 0.0

def test_aggregator_recommendations_frequency(aggregator, mock_ai_response):
    resp1 = {**mock_ai_response, "success": True, "recomendacoes_top3": [{"tipo": "compra", "ativo": "PETR4", "mercado": "brasil", "motivo": "Dividendos"}]}
    resp2 = {**mock_ai_response, "success": True, "recomendacoes_top3": [{"tipo": "compra", "ativo": "PETR4", "mercado": "brasil", "motivo": "Barata"}, {"tipo": "venda", "ativo": "VVAR3", "mercado": "brasil", "motivo": "Risco"}]}
    result = aggregator.aggregate({"ia1": resp1, "ia2": resp2})
    assert result["recomendacoes_top3"][0]["ativo"] == "PETR4"
    assert result["recomendacoes_top3"][0]["mencoes_ias"] == 2

def test_aggregator_no_recommendations(aggregator, mock_ai_response):
    resp = {**mock_ai_response, "success": True, "recomendacoes_top3": []}
    result = aggregator.aggregate({"ia1": resp})
    assert result["recomendacoes_top3"] == []

def test_aggregator_risks_dedup(aggregator, mock_ai_response):
    resp = {**mock_ai_response, "success": True, "riscos_globais": [
        {"risco": "Guerra", "probabilidade": "baixa", "impacto": "alto"},
        {"risco": "Guerra", "probabilidade": "media", "impacto": "alto"},
        {"risco": "Inflação", "probabilidade": "alta", "impacto": "medio"},
    ]}
    result = aggregator.aggregate({"ia1": resp})
    assert len(result["riscos_globais"]) == 2
    assert result["riscos_globais"][0]["risco"] == "Guerra"
    assert result["riscos_globais"][1]["risco"] == "Inflação"

def test_aggregator_no_risks(aggregator, mock_ai_response):
    resp = {**mock_ai_response, "success": True, "riscos_globais": []}
    result = aggregator.aggregate({"ia1": resp})
    assert result["riscos_globais"] == []

def test_aggregator_volatility_consensus(aggregator, mock_ai_response):
    responses = {
        "ia1": {**mock_ai_response, "success": True, "volatilidade_global": {"nivel": "alto", "resumo": "Alta vol"}},
        "ia2": {**mock_ai_response, "success": True, "volatilidade_global": {"nivel": "alto", "resumo": "Muito volátil"}},
        "ia3": {**mock_ai_response, "success": True, "volatilidade_global": {"nivel": "baixo", "resumo": "Calmo"}},
    }
    result = aggregator.aggregate(responses)
    assert result["volatilidade_global"]["nivel"] == "alto"

def test_aggregator_summary_from_best_ia(aggregator, mock_ai_response):
    responses = {
        "ia1": {**mock_ai_response, "success": True, "score_confianca": 50, "resumo_executivo": "Ruim"},
        "ia2": {**mock_ai_response, "success": True, "score_confianca": 90, "resumo_executivo": "Bom"},
        "ia3": {**mock_ai_response, "success": True, "score_confianca": 70, "resumo_executivo": "Médio"},
    }
    result = aggregator.aggregate(responses)
    assert result["resumo_executivo"] == "Bom"

def test_aggregator_agreement_100_percent(aggregator, mock_ai_response):
    responses = {
        "ia1": {**mock_ai_response, "success": True, "sentimento_geral": "otimista"},
        "ia2": {**mock_ai_response, "success": True, "sentimento_geral": "otimista"},
        "ia3": {**mock_ai_response, "success": True, "sentimento_geral": "otimista"},
    }
    result = aggregator.aggregate(responses)
    assert result["ia_agreement_pct"] == 100.0

def test_aggregator_agreement_33_percent(aggregator, mock_ai_response):
    responses = {
        "ia1": {**mock_ai_response, "success": True, "sentimento_geral": "otimista"},
        "ia2": {**mock_ai_response, "success": True, "sentimento_geral": "neutro"},
        "ia3": {**mock_ai_response, "success": True, "sentimento_geral": "pessimista"},
    }
    result = aggregator.aggregate(responses)
    assert result["ia_agreement_pct"] == pytest.approx(33.3, abs=0.1)

def test_aggregator_no_sentimentos(aggregator):
    result = aggregator.aggregate({"ia1": {"success": True, "score_confianca": 80}})
    assert result["ia_agreement_pct"] == 0.0
    assert result["sentimento_geral"] == "neutro"

# ── validate_trade_consistency ────────────────────────────────────────────────

def test_trade_consistency_long_valid():
    result = validate_trade_consistency({"direcao": "compra", "entrada": 100, "stop": 95, "alvo1": 110, "alvo2": 120})
    assert result["consistente"] is True

def test_trade_consistency_long_invalid_stop_above_entry():
    result = validate_trade_consistency({"direcao": "compra", "entrada": 100, "stop": 105, "alvo1": 110, "alvo2": 120})
    assert result["consistente"] is False

def test_trade_consistency_long_invalid_target_below_entry():
    result = validate_trade_consistency({"direcao": "compra", "entrada": 100, "stop": 95, "alvo1": 90, "alvo2": 85})
    assert result["consistente"] is False

def test_trade_consistency_short_valid():
    result = validate_trade_consistency({"direcao": "venda", "entrada": 100, "stop": 105, "alvo1": 90, "alvo2": 85})
    assert result["consistente"] is True

def test_trade_consistency_short_invalid_stop_below_entry():
    result = validate_trade_consistency({"direcao": "venda", "entrada": 100, "stop": 95, "alvo1": 90, "alvo2": 85})
    assert result["consistente"] is False

def test_trade_consistency_missing_fields():
    result = validate_trade_consistency({"direcao": "compra", "entrada": 100})
    assert result["consistente"] is False

def test_trade_consistency_uses_stop_loss_fallback():
    result = validate_trade_consistency({"direcao": "compra", "entrada": 100, "stop_loss": 95, "alvo1": 110})
    assert result["consistente"] is True

def test_trade_consistency_long_no_alvo2():
    result = validate_trade_consistency({"direcao": "compra", "entrada": 100, "stop": 95, "alvo1": 110})
    assert result["consistente"] is True

def test_trade_consistency_short_no_alvo2():
    result = validate_trade_consistency({"direcao": "venda", "entrada": 100, "stop": 105, "alvo1": 90})
    assert result["consistente"] is True


@pytest.mark.asyncio
async def test_orchestrator_parallel_calls(mock_ai_response):
    orchestrator = AIOrchestrator()
    for client_name in orchestrator.clients:
        orchestrator.clients[client_name].analyze = AsyncMock(return_value={**mock_ai_response, "ia": client_name, "success": True})
    result = await orchestrator.analyze_markets({}, {})
    # GRATUIDADE_IA: além dos clients do LiteLLM (4 APIs free), o consenso tem o
    # membro direto `qwen_direct` (rota /api/chat ao Ollama) — total N clients + 1.
    assert len(result["individual_analyses"]) == len(orchestrator.clients) + 1
    assert result["consensus"]["sentimento_geral"] in ["otimista", "neutro", "pessimista"]
    for name in orchestrator.clients:
        assert orchestrator.clients[name].analyze.called

def test_orchestrator_includes_deepseek(monkeypatch):
    # Force legacy mode so DeepSeek client is instantiated (gateway mode uses litellm_* ids)
    from backend.config import settings as _settings
    monkeypatch.setattr(_settings, "litellm_api_url", "")
    monkeypatch.delenv("LITELLM_API_URL", raising=False)
    orchestrator = AIOrchestrator()
    assert "deepseek" in orchestrator.clients
    # Also verify gateway mode exposes expected litellm models
    monkeypatch.setattr(_settings, "litellm_api_url", "http://litellm:4000")
    monkeypatch.setenv("GROQ_API_KEY", "chave-de-teste")   # gateway só cria clientes com chave
    gw = AIOrchestrator()
    assert any(k.startswith("litellm_") for k in gw.clients)

@pytest.mark.asyncio
async def test_deepseek_client_missing_key():
    import os
    original_key = os.environ.pop("DEEPSEEK_API_KEY", None)
    try:
        from backend.ai_engine.deepseek_client import DeepSeekClient
        client = DeepSeekClient()
        result = await client.analyze("test prompt")
        assert result["success"] is False
        assert "missing" in result["error"].lower() or "placeholder" in result["error"].lower()
    finally:
        if original_key is not None:
            os.environ["DEEPSEEK_API_KEY"] = original_key

@pytest.mark.asyncio
async def test_deepseek_client_placeholder_key():
    import os
    original_key = os.environ.get("DEEPSEEK_API_KEY")
    os.environ["DEEPSEEK_API_KEY"] = "your_key_here"
    try:
        from backend.ai_engine.deepseek_client import DeepSeekClient
        client = DeepSeekClient()
        result = await client.analyze("test prompt")
        assert result["success"] is False
        assert "placeholder" in result["error"].lower()
    finally:
        if original_key is not None:
            os.environ["DEEPSEEK_API_KEY"] = original_key
        else:
            os.environ.pop("DEEPSEEK_API_KEY", None)


def test_aggregator_cobre_os_12_mercados(aggregator, mock_ai_response):
    from backend.ai_engine.aggregator import ALL_MARKETS
    result = aggregator.aggregate({"ia1": {**mock_ai_response, "success": True}})
    assert list(result["mercados"]) == ALL_MARKETS and len(ALL_MARKETS) == 12


def _dados(prompt):
    return prompt.split("## Output")[0]


@pytest.mark.asyncio
async def test_orchestrator_segunda_rodada_mercados_extras(mock_ai_response, monkeypatch):
    """Os 6 extras vão numa segunda rodada (prompt do mesmo tamanho) e entram no consenso."""
    import backend.ai_engine.litellm_client as lc
    monkeypatch.setattr(lc, "await_ollama_idle", AsyncMock(return_value=True))
    orch = AIOrchestrator()
    extra = {"score_confianca": 70, "mercados": {
        "franca": {"sentimento": "otimista", "score": 77, "resumo": "CAC em alta", "oportunidades": ["Luxo"], "riscos": []},
        "brasil": {"sentimento": "pessimista", "score": 1, "resumo": "não deve sobrescrever", "oportunidades": [], "riscos": []},
    }}
    prompts = []

    async def fake(prompt):
        prompts.append(prompt)
        if '"franca"' in _dados(prompt):
            return {**extra, "success": True}
        return {**mock_ai_response, "success": True}

    for client in orch.clients.values():
        client.analyze = fake
    market_data = {
        "brasil": {"name": "Brasil", "indices": {"ibovespa": {"current": 1, "change_pct": 0.5}}},
        "franca": {"name": "França", "indices": {"cac40": {"current": 1, "change_pct": 1.2}}},
    }
    result = await orch.analyze_markets(market_data, {})
    mercados = result["consensus"]["mercados"]
    assert mercados["franca"]["resumo"] == "CAC em alta"
    assert mercados["franca"]["sentimento"] == "otimista"
    assert mercados["brasil"]["resumo"] == "Alta"          # a rodada extra não mexe nos principais
    assert len(prompts) == 2 * len(orch.clients)
    principais = [p for p in prompts if '"brasil"' in _dados(p)]
    extras = [p for p in prompts if '"franca"' in _dados(p)]
    assert len(principais) == len(extras) == len(orch.clients)
    assert all('"franca"' not in _dados(p) for p in principais)
    assert all('"brasil"' not in _dados(p) for p in extras)


@pytest.mark.asyncio
async def test_orchestrator_extras_sem_ia_recebem_sintese(mock_ai_response, monkeypatch):
    """Se ninguém responde a rodada extra, o mercado extra recebe a síntese dos dados."""
    import backend.ai_engine.litellm_client as lc
    monkeypatch.setattr(lc, "await_ollama_idle", AsyncMock(return_value=True))
    orch = AIOrchestrator()

    async def fake(prompt):
        if '"franca"' in _dados(prompt):
            return {"error": "timeout", "success": False}
        return {**mock_ai_response, "success": True}

    for client in orch.clients.values():
        client.analyze = fake
    market_data = {
        "brasil": {"name": "Brasil", "indices": {"ibovespa": {"current": 1, "change_pct": 0.5}}},
        "franca": {"name": "França", "indices": {"cac40": {"current": 1, "change_pct": 1.5}}},
    }
    result = await orch.analyze_markets(market_data, {})
    franca = result["consensus"]["mercados"]["franca"]
    assert franca["sentimento"] == "otimista" and "Alta de 1.50%" in franca["resumo"]
