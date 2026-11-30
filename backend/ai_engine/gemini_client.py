"""Cliente para a API do Gemini (Google AI) — Versão Lite 2026.

Nota: Gemini entrega system_instruction como campo separado da API
(`system_instruction.parts[0].text`), diferente de OpenAI-compatible
que usam `messages[0].role="system"`. O conteúdo é idêntico aos demais
provedores para garantir comparação justa entre modelos.
"""

import json
import httpx
import logging
import os
from typing import Dict, Any

logger = logging.getLogger(__name__)


class GeminiClient:
    def __init__(self):
        self.api_key  = os.environ.get("GOOGLE_AI_API_KEY")
        # Gemini 2.5 Flash — mais rápido e com free tier generoso (~1500 req/dia)
        self.model    = "gemini-2.5-flash"
        self.base_url = "https://generativelanguage.googleapis.com/v1beta"

    async def analyze(self, prompt: str) -> Dict[str, Any]:
        """Envia prompt para Gemini 2.0 Lite e retorna JSON analisado."""
        if not self.api_key or "your_key" in self.api_key:
            return {"error": "API Key missing or placeholder", "ia": "gemini", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

        url = f"{self.base_url}/models/{self.model}:generateContent"
        
        system_instruction = "Você é um analista financeiro quantitativo sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional."

        payload = {
            "system_instruction": {
                "parts": [{"text": system_instruction}]
            },
            "contents": [{
                "parts": [{"text": prompt}]
            }],
            "generationConfig": {
                "temperature": 0.3,
                "maxOutputTokens": 4096,
                "responseMimeType": "application/json",
            }
        }
        
        try:
            async with httpx.AsyncClient(timeout=120) as client:
                response = await client.post(url, json=payload, headers={"x-goog-api-key": self.api_key})
                
                if response.status_code == 429:
                    return {"error": "Quota exceeded (Rate Limit)", "ia": "gemini", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

                if response.status_code != 200:
                    logger.error(f"Erro Gemini API ({response.status_code}): {response.text}")
                    return {"error": f"Status {response.status_code}", "ia": "gemini", "success": False}
                
                data = response.json()
                try:
                    raw_text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                    from .validation import clean_json
                    parsed = json.loads(clean_json(raw_text))
                    parsed["ia"] = "gemini"
                    parsed["success"] = True
                    usage_meta = data.get("usageMetadata", {}) or {}
                    parsed["usage"] = {
                        "prompt_tokens": usage_meta.get("promptTokenCount", 0) or 0,
                        "completion_tokens": usage_meta.get("candidatesTokenCount", 0) or 0,
                    }
                    return parsed
                except (KeyError, IndexError, json.JSONDecodeError) as e:
                    logger.error(f"Erro ao parsear resposta Gemini: {e}")
                    return {"error": "Invalid JSON response", "ia": "gemini", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
                
        except Exception as e:
            logger.error(f"Erro de conexão Gemini: {e}")
            return {"error": str(e), "ia": "gemini", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}
