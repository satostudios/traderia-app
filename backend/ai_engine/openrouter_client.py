"""
Cliente OpenAI-compatible para OpenRouter.

Nota: usa messages[0].role="system" (formato OpenAI-compatible).
Conteúdo idêntico aos demais provedores para comparação justa.
Uma instância por modelo, registrado dinamicamente no orchestrator.
"""

import json
import os
import logging
from typing import Dict, Any

import httpx

logger = logging.getLogger(__name__)


class OpenRouterClient:
    def __init__(self, model_name: str = "deepseek/deepseek-v3.2:free", client_id: str = "openrouter"):
        self.api_key = os.environ.get("OPENROUTER_API_KEY", "")
        self.model = os.environ.get("OPENROUTER_MODEL", model_name)
        self.client_id = client_id
        self.base_url = "https://openrouter.ai/api/v1"

    async def analyze(self, prompt: str) -> Dict[str, Any]:
        if not self.api_key or "your_key" in self.api_key:
            return {"error": "OPENROUTER_API_KEY missing or placeholder", "ia": self.client_id, "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

        try:
            async with httpx.AsyncClient(timeout=120) as http:
                r = await http.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "HTTP-Referer": "https://traderia.app",
                        "X-Title": "Traderia",
                    },
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": "Você é um analista financeiro quantitativo sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional."},
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.3,
                        "max_tokens": 4096,
                        "response_format": {"type": "json_object"},
                    },
                )

                if r.status_code == 429:
                    return {"error": "Quota exceeded (Rate Limit)", "ia": self.client_id, "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

                r.raise_for_status()
                data = r.json()
                raw_text = data["choices"][0]["message"]["content"]

                from .validation import clean_json
                cleaned = clean_json(raw_text)
                parsed = json.loads(cleaned)

                parsed["ia"] = self.client_id
                parsed["success"] = True
                parsed["usage"] = {
                    "prompt_tokens": data.get("usage", {}).get("prompt_tokens", 0) or 0,
                    "completion_tokens": data.get("usage", {}).get("completion_tokens", 0) or 0,
                }
                return parsed

        except Exception as e:
            logger.error(f"Erro {self.client_id} API: {e}")
            return {"error": str(e), "ia": self.client_id, "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
