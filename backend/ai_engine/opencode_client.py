"""
Cliente OpenAI-compatible para Ollama (ou qualquer endpoint local).

Nota: usa messages[0].role="system" (formato OpenAI-compatible).
Conteúdo idêntico aos demais provedores para comparação justa.
Endpoint configurável via OPENCODE_API_URL.
"""

import json
import logging
from typing import Dict, Any

import httpx

from backend.config import settings

logger = logging.getLogger(__name__)


class OpenCodeClient:
    def __init__(self):
        self.base_url = settings.opencode_api_url.rstrip("/")
        self.model = settings.opencode_model
        self.api_key = settings.opencode_api_key

    async def analyze(self, prompt: str, system_prompt: str | None = None,
                      max_tokens: int = 4096) -> Dict[str, Any]:
        if not self.base_url or "your_opencode_url" in self.base_url:
            return {"error": "OPENCODE_API_URL not configured", "ia": "opencode", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            async with httpx.AsyncClient(timeout=180) as http:
                r = await http.post(
                    f"{self.base_url}/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": self.model or "llama3.2",
                        "messages": [
                            {"role": "system", "content": system_prompt or "Você é um analista financeiro quantitativo sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional."},
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.3,
                        "max_tokens": max_tokens,
                        "response_format": {"type": "json_object"},
                    },
                )

                if r.status_code == 429:
                    return {"error": "OpenCode rate limited", "ia": "opencode", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

                r.raise_for_status()
                data = r.json()
                raw_text = data["choices"][0]["message"]["content"]

                from .validation import clean_json
                cleaned = clean_json(raw_text)
                parsed = json.loads(cleaned)

                parsed["ia"] = "opencode"
                parsed["success"] = True
                parsed["usage"] = {
                    "prompt_tokens": data.get("usage", {}).get("prompt_tokens", 0) or 0,
                    "completion_tokens": data.get("usage", {}).get("completion_tokens", 0) or 0,
                }
                return parsed

        except Exception as e:
            logger.error(f"Erro OpenCode API: {e}")
            return {"error": str(e), "ia": "opencode", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
