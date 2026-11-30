"""Cliente para a API da Mistral AI.

Nota: usa formato OpenAI-compatible (messages[0].role="system").
Conteúdo idêntico aos demais provedores para comparação justa.
"""

import json
import os
import logging
from typing import Dict, Any
from mistralai.client.sdk import Mistral

logger = logging.getLogger(__name__)


class MistralClient:
    def __init__(self):
        self.api_key = os.environ.get("MISTRAL_API_KEY", "")
        self.model   = "mistral-small-latest"

    async def analyze(self, prompt: str) -> Dict[str, Any]:
        if not self.api_key or "your_key" in self.api_key:
            return {"error": "MISTRAL_API_KEY não configurada", "ia": "mistral", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

        try:
            client = Mistral(api_key=self.api_key, timeout=120)
            response = await client.chat.complete_async(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "Você é um analista financeiro quantitativo sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional.",
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3,
                max_tokens=4096,
                response_format={"type": "json_object"},
            )
            raw = response.choices[0].message.content
            from .validation import clean_json
            parsed = json.loads(clean_json(raw))
            parsed["ia"] = "mistral"
            parsed["success"] = True
            usage = getattr(response, "usage", None) or {}
            parsed["usage"] = {
                "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
            }
            return parsed
        except Exception as e:
            logger.error(f"Erro Mistral API: {e}")
            return {"error": str(e), "ia": "mistral", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
