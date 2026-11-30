"""Cliente para a API da OpenAI (ChatGPT).

Nota: não registrado no orchestrator atualmente (mantido para referência).
Usaria formato OpenAI-compatible nativo (messages[0].role="system").
"""

import json
import openai
import logging
import os
from typing import Dict, Any

logger = logging.getLogger(__name__)


class OpenAIClient:
    def __init__(self):
        self.api_key = os.environ.get("OPENAI_API_KEY")
        self.model  = "gpt-4o"

    async def analyze(self, prompt: str) -> Dict[str, Any]:
        """Envia prompt para ChatGPT e retorna JSON analisado."""
        if not self.api_key or "your_key" in self.api_key:
            return {"error": "API Key missing or placeholder", "ia": "chatgpt", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

        try:
            client = openai.AsyncOpenAI(api_key=self.api_key)
            response = await client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Você é um analista financeiro quantitativo sênior. "
                            "Sempre retorne apenas JSON válido, sem markdown."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                max_tokens=4096,
                temperature=0.3,
            )
            
            raw_text = response.choices[0].message.content
            parsed = json.loads(raw_text)
            parsed["ia"] = "chatgpt"
            parsed["success"] = True
            usage = getattr(response, "usage", None) or {}
            parsed["usage"] = {
                "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
            }
            return parsed
            
        except Exception as e:
            logger.error(f"Erro OpenAI API: {e}")
            return {"error": str(e), "ia": "chatgpt", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
