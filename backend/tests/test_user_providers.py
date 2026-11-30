"""Minhas IAs: criptografia da chave, cliente OpenAI-compatible e API."""
from datetime import datetime, UTC
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient

from backend.ai_engine import user_providers as up
from backend.api.auth import create_access_token
from backend.main import app

HEADERS = {"Authorization": f"Bearer {create_access_token('admin')}"}


def _row(**kw):
    base = dict(id=7, name="Meu Claude", provider="anthropic", model="claude-sonnet-4-5",
                api_key_enc=up.encrypt_key("sk-secreta-1234"), key_last4="1234", enabled=True,
                created_at=datetime.now(UTC), last_test_at=None, last_test_ok=None, last_error=None)
    base.update(kw)
    return SimpleNamespace(**base)


def test_chave_criptografada_ida_e_volta():
    token = up.encrypt_key("sk-abc-123456")
    assert "sk-abc" not in token
    assert up.decrypt_key(token) == "sk-abc-123456"
    assert up.decrypt_key("lixo") is None


def test_public_view_nunca_expoe_a_chave():
    view = up.public_view(_row())
    assert view["key_hint"] == "…1234"
    assert "api_key_enc" not in view
    assert "sk-secreta" not in str(view)
    assert view["client_id"] == "minha_anthropic_7"


def _resp(status, payload=None, text=""):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload or {}
    r.text = text
    return r


@pytest.mark.asyncio
async def test_cliente_le_json_da_resposta_e_usage():
    payload = {"choices": [{"message": {"content": '```json\n{"sentimento_geral": "neutro"}\n```'}}],
               "usage": {"prompt_tokens": 10, "completion_tokens": 5}}
    client = up.UserAIClient("minha_openrouter_1", "openrouter", "deepseek/deepseek-chat", "k" * 10)
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=_resp(200, payload)) as post:
        out = await client.analyze("prompt")
    assert out["success"] is True
    assert out["sentimento_geral"] == "neutro"
    assert out["usage"] == {"prompt_tokens": 10, "completion_tokens": 5}
    assert post.call_args.args[0] == "https://openrouter.ai/api/v1/chat/completions"
    assert post.call_args.kwargs["headers"]["Authorization"] == "Bearer " + "k" * 10


@pytest.mark.asyncio
@pytest.mark.parametrize("status,trecho", [(401, "HTTP 401"), (402, "HTTP 402"), (429, "Rate limit"), (503, "Server error")])
async def test_cliente_erros_viram_falha(status, trecho):
    client = up.UserAIClient("minha_groq_2", "groq", "llama", "k" * 10)
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=_resp(status, text="x")):
        out = await client.analyze("prompt")
    assert out["success"] is False
    assert trecho in out["error"]


@pytest.mark.asyncio
async def test_load_enabled_clients_ignora_desativadas_e_chave_ilegivel():
    rows = [_row(id=1), _row(id=2, enabled=False), _row(id=3, api_key_enc="corrompida")]
    with patch.object(up, "list_providers", AsyncMock(return_value=rows)):
        clients = await up.load_enabled_clients()
    assert list(clients) == ["minha_anthropic_1"]


@pytest.mark.asyncio
async def test_api_rejeita_provedor_desconhecido_e_modelo_invalido():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r1 = await ac.post("/api/v1/ai-providers", headers=HEADERS,
                           json={"provider": "http://evil", "model": "x", "api_key": "12345678"})
        r2 = await ac.post("/api/v1/ai-providers", headers=HEADERS,
                           json={"provider": "openai", "model": "gpt 4; rm", "api_key": "12345678"})
    assert r1.status_code == 422
    assert r2.status_code == 422


@pytest.mark.asyncio
async def test_api_exige_login():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        r = await ac.get("/api/v1/ai-providers")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_api_cadastra_e_devolve_sem_chave():
    row = _row()
    with patch.object(up, "add_provider", AsyncMock(return_value=row)) as add:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            r = await ac.post("/api/v1/ai-providers", headers=HEADERS,
                              json={"provider": "anthropic", "model": "claude-sonnet-4-5", "api_key": " sk-secreta-1234 "})
    assert r.status_code == 201
    assert "sk-secreta" not in r.text
    assert add.call_args.args == ("Claude", "anthropic", "claude-sonnet-4-5", "sk-secreta-1234")


@pytest.mark.asyncio
async def test_resposta_vazia_e_falha_nao_sucesso():
    # Modelo de raciocínio que gasta todo o limite pensando: content vazio
    payload = {"choices": [{"message": {"content": "", "reasoning": "..."}, "finish_reason": "length"}]}
    client = up.UserAIClient("minha_openrouter_2", "openrouter", "nvidia/nemotron", "k" * 10)
    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=_resp(200, payload)):
        out = await client.analyze("prompt")
    assert out["success"] is False
    assert "vazia" in out["error"]


@pytest.mark.asyncio
async def test_openrouter_recebe_teto_de_raciocinio_e_outros_nao():
    payload = {"choices": [{"message": {"content": '{"ok": true}'}}]}
    for provider, espera in (("openrouter", True), ("groq", False)):
        client = up.UserAIClient("x", provider, "m", "k" * 10)
        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=_resp(200, payload)) as post:
            await client.analyze("prompt")
        body = post.call_args.kwargs["json"]
        assert ("reasoning" in body) is espera
        assert body["max_tokens"] == up.ANALYSIS_MAX_TOKENS
