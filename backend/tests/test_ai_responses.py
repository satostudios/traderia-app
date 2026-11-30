import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from datetime import datetime, UTC
from backend.db.postgres import (
    save_ai_responses,
    get_ai_responses_by_pipeline,
    get_ai_provider_history,
    get_ai_performance,
)


@pytest.fixture
def sample_ai_analysis():
    return {
        "individual_analyses": {
            "claude": {
                "success": True,
                "sentimento_geral": "otimista",
                "score_confianca": 85,
                "resumo_executivo": "Mercados em alta",
                "usage": {"prompt_tokens": 1800, "completion_tokens": 650},
            },
            "or_stealth_ox_alpha": {
                "success": True,
                "sentimento_geral": "neutro",
                "score_confianca": 72,
                "resumo_executivo": "Mercados laterais",
                "usage": {"prompt_tokens": 1700, "completion_tokens": 580},
            },
            "groq": {
                "success": False,
                "error": "Rate limit exceeded",
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            },
        },
        "costs": {
            "by_provider": {
                "claude": {"model": "claude-sonnet-4", "cost_usd": 0.012},
                "or_stealth_ox_alpha": {"model": "stealth/ox-alpha", "cost_usd": 0.0},
                "groq": {"model": "openai/gpt-oss-120b", "cost_usd": 0.0},
            }
        },
    }


@pytest.mark.asyncio
async def test_save_ai_responses_inserts_rows(sample_ai_analysis):
    """Verifica se save_ai_responses cria uma linha por provider."""
    with patch("backend.db.postgres.AsyncSessionLocal") as mock_factory:
        mock_session = MagicMock()
        mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_factory.return_value.__aexit__ = AsyncMock()

        mock_cm = MagicMock()
        mock_session.begin.return_value = mock_cm
        mock_cm.__aenter__ = AsyncMock()
        mock_cm.__aexit__ = AsyncMock()

        await save_ai_responses(
            report_id=1,
            pipeline_id="20261125_100000",
            report_date=datetime.now(UTC),
            ai_analysis=sample_ai_analysis,
        )

        # 3 providers = 3 calls to session.add
        assert mock_session.add.call_count == 3


@pytest.mark.asyncio
async def test_save_ai_responses_correct_fields(sample_ai_analysis):
    """Verifica se os campos corretos são preenchidos no AIResponse."""
    with patch("backend.db.postgres.AsyncSessionLocal") as mock_factory:
        mock_session = MagicMock()
        mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_factory.return_value.__aexit__ = AsyncMock()

        mock_cm = MagicMock()
        mock_session.begin.return_value = mock_cm
        mock_cm.__aenter__ = AsyncMock()
        mock_cm.__aexit__ = AsyncMock()

        await save_ai_responses(
            report_id=1,
            pipeline_id="20261125_100000",
            report_date=datetime.now(UTC),
            ai_analysis=sample_ai_analysis,
        )

        calls = {call[0][0].provider: call[0][0] for call in mock_session.add.call_args_list}

        # Claude
        assert calls["claude"].success is True
        assert calls["claude"].sentimento_geral == "otimista"
        assert calls["claude"].score_confianca == 85
        assert calls["claude"].prompt_tokens == 1800
        assert calls["claude"].cost_usd == 0.012
        assert calls["claude"].error_message is None

        # OpenRouter ox-alpha
        assert calls["or_stealth_ox_alpha"].success is True
        assert calls["or_stealth_ox_alpha"].model == "stealth/ox-alpha"
        assert calls["or_stealth_ox_alpha"].cost_usd == 0.0

        # Groq (failed)
        assert calls["groq"].success is False
        assert calls["groq"].error_message == "Rate limit exceeded"
        assert calls["groq"].prompt_tokens == 0


@pytest.mark.asyncio
async def test_save_ai_responses_empty_analysis():
    """Verifica tratamento de analysis vazia."""
    with patch("backend.db.postgres.AsyncSessionLocal") as mock_factory:
        mock_session = MagicMock()
        mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_factory.return_value.__aexit__ = AsyncMock()

        mock_cm = MagicMock()
        mock_session.begin.return_value = mock_cm
        mock_cm.__aenter__ = AsyncMock()
        mock_cm.__aexit__ = AsyncMock()

        await save_ai_responses(
            report_id=1,
            pipeline_id="20261125_100000",
            report_date=datetime.now(UTC),
            ai_analysis={},
        )

        # No providers = no calls to session.add
        assert mock_session.add.call_count == 0


@pytest.mark.asyncio
async def test_get_ai_responses_by_pipeline_empty():
    """Verifica retorno vazio quando não há respostas."""
    with patch("backend.db.postgres.AsyncSessionLocal") as mock_factory:
        mock_session = AsyncMock()
        mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_factory.return_value.__aexit__ = AsyncMock()

        mock_scalars = MagicMock()
        mock_scalars.all.return_value = []
        mock_result = MagicMock()
        mock_result.scalars.return_value = mock_scalars
        mock_session.execute.return_value = mock_result

        rows = await get_ai_responses_by_pipeline("nonexistent")
        assert rows == []


@pytest.mark.asyncio
async def test_get_ai_performance_empty():
    """Verifica retorno vazio quando não há dados de performance."""
    with patch("backend.db.postgres.AsyncSessionLocal") as mock_factory:
        mock_session = AsyncMock()
        mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_factory.return_value.__aexit__ = AsyncMock()

        mock_result = MagicMock()
        mock_result.all.return_value = []
        mock_session.execute.return_value = mock_result

        rows = await get_ai_performance(days=30)
        assert rows == []
