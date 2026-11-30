"""Cliente para a API da Groq (groq.com) — Alta performance Assíncrona.

Nota: usa formato OpenAI-compatible (messages[0].role="system").
Conteúdo idêntico aos demais provedores para comparação justa.
"""

import json
import os
import logging
from typing import Dict, Any
from groq import AsyncGroq

logger = logging.getLogger(__name__)

class GroqClient:
    def __init__(self):
        self.api_key = os.environ.get("GROQ_API_KEY")
        self.model = "openai/gpt-oss-120b"

    async def analyze(self, prompt: str) -> Dict[str, Any]:
        """Envia prompt para Groq e retorna JSON analisado de forma assíncrona."""
        if not self.api_key or "your_key" in self.api_key:
            return {"error": "API Key missing or placeholder", "ia": "groq", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

        try:
            client = AsyncGroq(api_key=self.api_key)
            
            completion = await client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "Você é um analista financeiro quantitativo sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional."
                    },
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,
                max_tokens=4096,
                response_format={"type": "json_object"},
                timeout=120,
            )
            
            raw_text = completion.choices[0].message.content

            from .validation import clean_json
            cleaned = clean_json(raw_text)
            parsed = json.loads(cleaned)

            parsed["ia"] = "groq"
            parsed["success"] = True
            usage = getattr(completion, "usage", None) or {}
            parsed["usage"] = {
                "prompt_tokens": getattr(usage, "prompt_tokens", 0) or 0,
                "completion_tokens": getattr(usage, "completion_tokens", 0) or 0,
            }
            return parsed
            
        except Exception as e:
            logger.error(f"Erro Groq API: {e}")
            return {"error": str(e), "ia": "groq", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
