"""
"Minhas IAs": IAs que o usuário adiciona pelo painel com a própria chave.

Todos os provedores são chamados pela API compatível com OpenAI
(`POST {base_url}/chat/completions`), então um único cliente atende a todos.
Só provedores da lista PRESETS são aceitos: o servidor nunca chama uma URL
digitada pelo usuário (evita SSRF). A chave é guardada criptografada com uma
chave Fernet derivada do SECRET_KEY — trocar o SECRET_KEY invalida as chaves
salvas (o usuário precisa cadastrá-las de novo).
"""

import base64
import hashlib
import json
import logging
import time
from datetime import datetime, UTC
from typing import Any, Dict, List, Optional

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from backend.config import settings
from backend.db.postgres import AsyncSessionLocal
from backend.models.database import UserAIProvider

logger = logging.getLogger(__name__)

# key → nome exibido, URL base (OpenAI-compatible), modelo sugerido, onde pegar a chave
PRESETS: Dict[str, Dict[str, Any]] = {
    "openrouter": {
        "label": "OpenRouter (centenas de modelos)",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "deepseek/deepseek-chat",
        "examples": ["deepseek/deepseek-chat", "anthropic/claude-sonnet-4.5", "google/gemini-2.5-flash", "openai/gpt-4o-mini"],
        "key_url": "https://openrouter.ai/keys",
    },
    "anthropic": {
        "label": "Claude (Anthropic)",
        "base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-sonnet-4-5",
        "examples": ["claude-sonnet-4-5", "claude-haiku-4-5"],
        "key_url": "https://console.anthropic.com/settings/keys",
    },
    "gemini": {
        "label": "Gemini (Google)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "examples": ["gemini-2.5-flash", "gemini-2.5-pro"],
        "key_url": "https://aistudio.google.com/apikey",
    },
    "openai": {
        "label": "OpenAI (ChatGPT)",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "examples": ["gpt-4o-mini", "gpt-4o"],
        "key_url": "https://platform.openai.com/api-keys",
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "examples": ["llama-3.3-70b-versatile", "openai/gpt-oss-120b"],
        "key_url": "https://console.groq.com/keys",
    },
    "mistral": {
        "label": "Mistral",
        "base_url": "https://api.mistral.ai/v1",
        "default_model": "mistral-small-latest",
        "examples": ["mistral-small-latest", "mistral-large-latest"],
        "key_url": "https://console.mistral.ai/api-keys",
    },
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "examples": ["deepseek-chat"],
        "key_url": "https://platform.deepseek.com/api_keys",
    },
    "xai": {
        "label": "Grok (xAI)",
        "base_url": "https://api.x.ai/v1",
        "default_model": "grok-3-mini",
        "examples": ["grok-3-mini", "grok-3"],
        "key_url": "https://console.x.ai",
    },
}

SYSTEM_PROMPT = (
    "Você é um analista financeiro quantitativo sênior. "
    "Retorne apenas JSON válido, sem markdown, sem texto adicional."
)
TEST_PROMPT = 'Responda exatamente com o JSON {"ok": true}'
TIMEOUT_S = 120
ANALYSIS_MAX_TOKENS = 6000   # análise dos 6 mercados (~3.5k de saída + folga)
TEST_MAX_TOKENS = 2048       # o teste também precisa caber o raciocínio do modelo
REASONING_CAP = 1536         # teto de raciocínio no OpenRouter (18s e 6/6 mercados no teste)


# ── Criptografia da chave ─────────────────────────────────────────────────────

def _fernet() -> Fernet:
    digest = hashlib.sha256(("user-ai-keys:" + settings.secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_key(api_key: str) -> str:
    return _fernet().encrypt(api_key.encode()).decode()


def decrypt_key(token: str) -> Optional[str]:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def client_id_for(row: UserAIProvider) -> str:
    return f"minha_{row.provider}_{row.id}"


def public_view(row: UserAIProvider) -> Dict[str, Any]:
    """O que a API devolve: nunca a chave, só os 4 últimos caracteres."""
    return {
        "id": row.id,
        "client_id": client_id_for(row),
        "name": row.name,
        "provider": row.provider,
        "provider_label": PRESETS.get(row.provider, {}).get("label", row.provider),
        "model": row.model,
        "key_hint": f"…{row.key_last4}",
        "enabled": row.enabled,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "last_test_at": row.last_test_at.isoformat() if row.last_test_at else None,
        "last_test_ok": row.last_test_ok,
        "last_error": row.last_error,
    }


# ── Cliente ───────────────────────────────────────────────────────────────────

class UserAIClient:
    """Mesmo contrato do LiteLLMClient.analyze: dict com success/usage/erro."""

    def __init__(self, client_id: str, provider: str, model: str, api_key: str, name: str | None = None):
        self.client_id = client_id
        self.name = name or client_id          # nome que o usuário deu (aparece nas telas)
        self.provider = provider
        self.model = model
        self.api_key = api_key
        self.base_url = PRESETS[provider]["base_url"].rstrip("/")

    def _fail(self, error: str) -> Dict[str, Any]:
        return {"error": error, "ia": self.client_id, "ia_nome": self.name, "success": False,
                "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

    async def _chat(self, prompt: str, max_tokens: int) -> Dict[str, Any]:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.3,
            "max_tokens": max_tokens,
        }
        if self.provider == "openrouter":
            # Modelos de "raciocínio" (ex.: nvidia/nemotron) gastavam todo o
            # max_tokens pensando e devolviam conteúdo vazio. O OpenRouter
            # limita o raciocínio por tokens (o "effort" foi ignorado em teste);
            # modelos sem raciocínio ignoram o campo.
            body["reasoning"] = {"max_tokens": min(REASONING_CAP, max_tokens // 3)}
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as http:
            r = await http.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=body,
            )
        if r.status_code == 429:
            raise RuntimeError(f"Rate limit 429: {r.text[:150]}")
        if r.status_code >= 500:
            raise RuntimeError(f"Server error {r.status_code}: {r.text[:150]}")
        if r.status_code >= 400:
            # 401 chave inválida, 402 sem crédito, 403 bloqueado, 404 modelo inexistente
            raise PermissionError(f"HTTP {r.status_code}: {r.text[:200]}")
        return r.json()

    async def analyze(self, prompt: str, max_tokens: int = ANALYSIS_MAX_TOKENS) -> Dict[str, Any]:
        from .validation import clean_json
        try:
            data = await self._chat(prompt, max_tokens)
            choice = data["choices"][0]
            raw = (choice.get("message") or {}).get("content") or ""
            if not raw.strip():
                # clean_json("") devolve "{}", e "{}" passava como sucesso
                # (com valores padrão). Resposta vazia é falha.
                cut = " O modelo gastou o limite de tokens antes de responder; prefira um modelo sem raciocínio." \
                    if choice.get("finish_reason") == "length" else ""
                return self._fail(f"A IA devolveu uma resposta vazia.{cut}")
            parsed = json.loads(clean_json(raw))
            if not isinstance(parsed, dict) or not parsed:
                return self._fail("A resposta não trouxe um objeto JSON com conteúdo")
        except Exception as e:
            logger.warning(f"Minha IA {self.client_id}: {type(e).__name__}: {str(e)[:200]}")
            return self._fail(f"{type(e).__name__}: {str(e)[:250]}")
        usage = data.get("usage") or {}
        parsed.update({
            "ia": self.client_id,
            "ia_nome": self.name,
            "success": True,
            "usage": {
                "prompt_tokens": usage.get("prompt_tokens", 0) or 0,
                "completion_tokens": usage.get("completion_tokens", 0) or 0,
            },
        })
        return parsed


# ── Banco ─────────────────────────────────────────────────────────────────────

async def list_providers() -> List[UserAIProvider]:
    async with AsyncSessionLocal() as s:
        return list((await s.execute(select(UserAIProvider).order_by(UserAIProvider.id))).scalars())


async def add_provider(name: str, provider: str, model: str, api_key: str) -> UserAIProvider:
    row = UserAIProvider(
        name=name, provider=provider, model=model,
        api_key_enc=encrypt_key(api_key), key_last4=api_key[-4:],
        enabled=True, created_at=datetime.now(UTC),
    )
    async with AsyncSessionLocal() as s, s.begin():
        s.add(row)
    return row


async def get_provider(provider_id: int) -> Optional[UserAIProvider]:
    async with AsyncSessionLocal() as s:
        return await s.get(UserAIProvider, provider_id)


async def set_enabled(provider_id: int, enabled: bool) -> Optional[UserAIProvider]:
    async with AsyncSessionLocal() as s, s.begin():
        row = await s.get(UserAIProvider, provider_id)
        if row:
            row.enabled = enabled
    return row


async def delete_provider(provider_id: int) -> bool:
    async with AsyncSessionLocal() as s, s.begin():
        row = await s.get(UserAIProvider, provider_id)
        if not row:
            return False
        await s.delete(row)
    return True


async def test_provider(provider_id: int) -> Optional[UserAIProvider]:
    """Chamada curta para validar chave e modelo; grava o resultado."""
    row = await get_provider(provider_id)
    if not row:
        return None
    key = decrypt_key(row.api_key_enc)
    t0 = time.monotonic()
    if key is None:
        ok, err = False, "Chave ilegível (o SECRET_KEY mudou?). Cadastre a IA de novo."
    else:
        res = await UserAIClient(client_id_for(row), row.provider, row.model, key).analyze(TEST_PROMPT, max_tokens=TEST_MAX_TOKENS)
        ok, err = res.get("success", False), res.get("error")
    logger.info(f"Teste Minha IA {client_id_for(row)}: ok={ok} em {time.monotonic() - t0:.1f}s")
    async with AsyncSessionLocal() as s, s.begin():
        row = await s.get(UserAIProvider, provider_id)
        row.last_test_at = datetime.now(UTC)
        row.last_test_ok = ok
        row.last_error = None if ok else (err or "erro desconhecido")[:300]
    return row


async def load_enabled_clients() -> Dict[str, UserAIClient]:
    """Clientes das IAs ativas, para entrarem no consenso do orchestrator."""
    try:
        rows = await list_providers()
    except Exception as e:  # tabela ausente/banco fora: segue sem as IAs do usuário
        logger.warning(f"Minhas IAs: não foi possível carregar ({e})")
        return {}
    clients = {}
    for row in rows:
        if not row.enabled or row.provider not in PRESETS:
            continue
        key = decrypt_key(row.api_key_enc)
        if key is None:
            logger.warning(f"Minha IA {client_id_for(row)}: chave ilegível — ignorada")
            continue
        clients[client_id_for(row)] = UserAIClient(client_id_for(row), row.provider, row.model, key, name=row.name)
    return clients
