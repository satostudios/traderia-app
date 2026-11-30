"""Cliente para a API da DeepSeek (API direta via deepseek.com).

Nota: usa formato OpenAI-compatible (messages[0].role="system").
Conteúdo idêntico aos demais provedores para comparação justa.
API Key gratuita em https://platform.deepseek.com
"""

import json
import os
import logging
from typing import Dict, Any

import httpx

logger = logging.getLogger(__name__)


class DeepSeekClient:
    def __init__(self):
        self.api_key = os.environ.get("DEEPSEEK_API_KEY", "")
        self.model = os.environ.get("DEEPSEEK_MODEL", "deepseek-v3.2")
        self.base_url = "https://api.deepseek.com/v1"

    async def analyze(self, prompt: str) -> Dict[str, Any]:
        if not self.api_key or "your_key" in self.api_key:
            return {"error": "DEEPSEEK_API_KEY missing or placeholder", "ia": "deepseek", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

        try:
            async with httpx.AsyncClient(timeout=120) as http:
                r = await http.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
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
                    return {"error": "Quota exceeded (Rate Limit)", "ia": "deepseek", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

                r.raise_for_status()
                data = r.json()
                raw_text = data["choices"][0]["message"]["content"]

                from .validation import clean_json
                cleaned = clean_json(raw_text)
                parsed = json.loads(cleaned)

                parsed["ia"] = "deepseek"
                parsed["success"] = True
                parsed["usage"] = {
                    "prompt_tokens": data.get("usage", {}).get("prompt_tokens", 0) or 0,
                    "completion_tokens": data.get("usage", {}).get("completion_tokens", 0) or 0,
                }
                return parsed

        except Exception as e:
            logger.error(f"Erro DeepSeek API: {e}")
            return {"error": str(e), "ia": "deepseek", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
