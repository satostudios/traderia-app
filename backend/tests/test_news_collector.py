import pytest
import json
from unittest.mock import AsyncMock, patch, MagicMock, ANY
from backend.collectors import news_collector


@pytest.fixture(autouse=True)
def reset_api_keys():
    old_news = news_collector.NEWSAPI_KEY
    old_groq = news_collector.GROQ_API_KEY
    yield
    news_collector.NEWSAPI_KEY = old_news
    news_collector.GROQ_API_KEY = old_groq


@pytest.fixture(autouse=True)
def reset_litellm(monkeypatch):
    """Ensure LITELLM_API_URL is empty in tests (forces Groq fallback path)."""
    monkeypatch.delenv("LITELLM_API_URL", raising=False)
    # settings is loaded at import time from .env — patch it directly
    from backend.config import settings as _settings
    monkeypatch.setattr(_settings, "litellm_api_url", "")
    # Also ensure news_collector module-level check sees empty via settings
    # (news_collector imports settings at top, so patching settings is sufficient)


@pytest.mark.asyncio
async def test_fetch_market_news_valid_market():
    news_collector.NEWSAPI_KEY = "fake_key"
    news_collector.GROQ_API_KEY = ""

    mock_articles = [
        {"title": "Noticia 1", "source": {"name": "Src"}, "url": "http://url1"},
        {"title": "Noticia 2", "source": {"name": "Src"}, "url": "http://url2"},
    ]

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"articles": mock_articles}
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_response):
        result = await news_collector.fetch_market_news("brasil")

    assert result["market"] == "brasil"
    assert len(result["articles"]) == 2
    assert result["articles"][0]["title"] == "Noticia 1"
    assert result["articles"][1]["title"] == "Noticia 2"
    assert "summary" in result


@pytest.mark.asyncio
async def test_fetch_market_news_invalid_market():
    with pytest.raises(ValueError, match="Mercado desconhecido: mars"):
        await news_collector.fetch_market_news("mars")


@pytest.mark.asyncio
async def test_fetch_market_news_no_articles():
    news_collector.NEWSAPI_KEY = ""

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"<?xml version='1.0'?><rss><channel></channel></rss>"
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_response):
        result = await news_collector.fetch_market_news("brasil")

    assert result["market"] == "brasil"
    assert result["articles"] == []
    assert result["summary"] == "Sem notícias disponíveis no momento."


@pytest.mark.asyncio
async def test_fetch_market_news_rss_fallback():
    news_collector.NEWSAPI_KEY = ""

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"""<?xml version='1.0'?>
        <rss><channel>
            <item><title>RSS Noticia</title><link>http://rss.url</link><source>Teste</source></item>
        </channel></rss>"""
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_response):
        result = await news_collector.fetch_market_news("eua")

    assert len(result["articles"]) >= 1
    assert result["articles"][0]["title"] == "RSS Noticia"


@pytest.mark.asyncio
async def test_fetch_market_news_rss_empty():
    news_collector.NEWSAPI_KEY = ""

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.content = b"<?xml version='1.0'?><rss><channel></channel></rss>"
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_response):
        result = await news_collector.fetch_market_news("japao")

    assert result["articles"] == []
    assert result["summary"] == "Sem notícias disponíveis no momento."


@pytest.mark.asyncio
async def test_public_fetch_headlines_newsapi():
    news_collector.NEWSAPI_KEY = "valid_key"

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"articles": [{"title": "Art 1", "source": {"name": "Src"}, "url": "http://url"}]}
    mock_response.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_response):
        articles = await news_collector._fetch_headlines("br", "brasil")

    assert len(articles) == 1
    assert articles[0]["title"] == "Art 1"


@pytest.mark.asyncio
async def test_public_fetch_headlines_newsapi_fallback_to_rss():
    news_collector.NEWSAPI_KEY = "valid_key"

    mock_fail = MagicMock()
    mock_fail.raise_for_status.side_effect = Exception("API Error")

    mock_rss = MagicMock()
    mock_rss.status_code = 200
    mock_rss.content = b"""<?xml version='1.0'?>
        <rss><channel>
            <item><title>RSS Fallback</title><link>http://fallback</link><source>Src</source></item>
        </channel></rss>"""
    mock_rss.raise_for_status = MagicMock()

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.side_effect = [mock_fail, mock_rss]
        articles = await news_collector._fetch_headlines("br", "brasil")

    assert len(articles) == 1
    assert articles[0]["title"] == "RSS Fallback"


@pytest.mark.asyncio
async def test_public_fetch_headlines_all_fail():
    news_collector.NEWSAPI_KEY = ""

    mock_fail = MagicMock()
    mock_fail.raise_for_status.side_effect = Exception("RSS Error")

    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_fail):
        articles = await news_collector._fetch_headlines("br", "brasil")

    assert articles == []


def test_sanitize_summary_extracts_text_from_fenced_json():
    raw = '```json\n{"resumo": "Resumo ok", "impacto": "neutro"}\n```'
    assert news_collector._sanitize_summary(raw) == "Resumo ok"


def test_sanitize_summary_rejects_truncated_fenced_json():
    # Payload real que já vazou para um relatório.
    raw = '```json\n{\n  "resumo": "As principais montadoras alemãs,'
    assert news_collector._sanitize_summary(raw) == ""


def test_sanitize_summary_unwraps_nested_json_string():
    raw = json.dumps({"resumo": '```json\n{"resumo": "Resumo aninhado"}\n```'})
    assert news_collector._sanitize_summary(raw) == "Resumo aninhado"


def test_sanitize_summary_keeps_plain_text():
    assert news_collector._sanitize_summary("  Resumo normal.  ") == "Resumo normal."
    assert news_collector._sanitize_summary("```\nResumo sem json\n```") == "Resumo sem json"


@pytest.mark.asyncio
async def test_fetch_market_news_discards_raw_json_summary():
    articles = [{"title": "Noticia 1", "source": {"name": "Src"}, "url": "http://url"}]
    raw = '```json\n{\n  "resumo": "As principais montadoras alemãs,'

    with patch.object(news_collector, "_fetch_headlines", AsyncMock(return_value=articles)), \
         patch.object(news_collector, "_summarize", AsyncMock(return_value=raw)):
        result = await news_collector.fetch_market_news("alemanha")

    assert result["summary"] == news_collector.SUMMARY_FAILURE


@pytest.mark.asyncio
async def test_summarize_with_groq_success():
    news_collector.GROQ_API_KEY = "valid_groq_key"
    news_collector.NEWSAPI_KEY = ""

    mock_choice = MagicMock()
    mock_choice.message.content = '{"resumo": "Resumo teste", "impacto": "positivo", "temas_principais": ["tema1"]}'

    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]

    mock_client = MagicMock()
    mock_client.chat.completions.create = AsyncMock(return_value=mock_completion)

    with patch("groq.AsyncGroq", return_value=mock_client):
        summary = await news_collector._summarize_with_groq(
            [{"title": "Noticia"}], "Brasil"
        )

    assert summary == "Resumo teste"


@pytest.mark.asyncio
async def test_summarize_with_groq_no_key():
    news_collector.GROQ_API_KEY = ""
    summary = await news_collector._summarize_with_groq(
        [{"title": "Noticia"}], "Brasil"
    )
    assert "GROQ_API_KEY" in summary


@pytest.mark.asyncio
async def test_summarize_with_groq_api_error():
    news_collector.GROQ_API_KEY = "valid_groq_key"

    mock_client = MagicMock()
    mock_client.chat.completions.create = AsyncMock(side_effect=Exception("API Timeout"))

    with patch("groq.AsyncGroq", return_value=mock_client):
        summary = await news_collector._summarize_with_groq(
            [{"title": "Noticia"}], "Brasil"
        )

    assert summary == "Não foi possível gerar o resumo no momento."


@pytest.mark.asyncio
async def test_fetch_market_news_with_groq_summary():
    news_collector.NEWSAPI_KEY = "valid_key"
    news_collector.GROQ_API_KEY = "valid_groq_key"

    mock_http = MagicMock()
    mock_http.status_code = 200
    mock_http.json.return_value = {"articles": [{"title": "Art 1", "source": {"name": "Src"}, "url": "http://url"}]}
    mock_http.raise_for_status = MagicMock()

    mock_choice = MagicMock()
    mock_choice.message.content = '{"resumo": "Resumo IA", "impacto": "negativo", "temas_principais": ["inflação"]}'
    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]
    mock_client = MagicMock()
    mock_client.chat.completions.create = AsyncMock(return_value=mock_completion)

    with (
        patch("httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_http),
        patch("groq.AsyncGroq", return_value=mock_client),
    ):
        result = await news_collector.fetch_market_news("eua")

    assert result["summary"] == "Resumo IA"
    assert len(result["articles"]) == 1


def test_interleave_mixes_sources_and_dedupes():
    a = [{"title": f"A{i}", "source": {"name": "A"}} for i in range(3)]
    b = [{"title": "B0", "source": {"name": "B"}}, {"title": "a0!", "source": {"name": "B"}}]
    merged = news_collector._interleave([a, b, []])
    assert [m["title"] for m in merged] == ["A0", "B0", "A1", "A2"]  # "a0!" repete A0


@pytest.mark.asyncio
async def test_fetch_headlines_uses_all_newspapers():
    news_collector.NEWSAPI_KEY = ""

    def feed(title):
        r = MagicMock()
        r.status_code = 200
        r.content = (f"<?xml version='1.0'?><rss><channel><item><title>{title}</title>"
                     f"<link>http://x/{title}</link></item></channel></rss>").encode()
        r.raise_for_status = MagicMock()
        return r

    sources = news_collector.MARKET_RSS["eua"]
    responses = [feed(f"Noticia {i}") for i in range(len(sources))]
    with patch("httpx.AsyncClient.get", new_callable=AsyncMock, side_effect=responses):
        articles = await news_collector._fetch_headlines("us", "eua")

    assert len(articles) == len(sources)
    assert {a["source"]["name"] for a in articles} == {name for name, _ in sources}
