"""Cliente para a API da Anthropic (Claude).

Nota: Claude entrega system message como parâmetro top-level da API
(`client.messages.create(..., system="...")`), diferente de OpenAI-compatible.
O conteúdo é idêntico aos demais provedores para comparação justa.
"""

import json
import anthropic
import logging
import os
from typing import Dict, Any

logger = logging.getLogger(__name__)


class ClaudeClient:
    def __init__(self):
        self.api_key = os.environ.get("ANTHROPIC_API_KEY")
        self.model  = "claude-sonnet-4-20250514"
        self.max_tokens = 4096

    async def analyze(self, prompt: str) -> Dict[str, Any]:
        """Envia prompt para Claude e retorna JSON analisado."""
        if not self.api_key or "your_key" in self.api_key:
            return {"error": "API Key missing or placeholder", "ia": "claude", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
            
        try:
            client = anthropic.AsyncAnthropic(api_key=self.api_key, timeout=120)
            message = await client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                temperature=0.3,
                messages=[{"role": "user", "content": prompt}],
                system=(
                    "Você é um analista financeiro quantitativo sênior. "
                    "Sempre retorne apenas JSON válido, sem markdown, sem texto adicional."
                ),
            )
            
            raw_text = message.content[0].text.strip()
            from .validation import clean_json
            parsed = json.loads(clean_json(raw_text))
            parsed["ia"] = "claude"
            parsed["success"] = True
            parsed["usage"] = {
                "prompt_tokens": message.usage.input_tokens if message.usage else 0,
                "completion_tokens": message.usage.output_tokens if message.usage else 0,
            }
            return parsed
            
        except Exception as e:
            logger.error(f"Erro Claude API: {e}")
            return {"error": str(e), "ia": "claude", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
