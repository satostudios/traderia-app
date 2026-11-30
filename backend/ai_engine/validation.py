import json
import logging
import re
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)


def _is_valid_json(text: str) -> bool:
    try:
        json.loads(text)
        return True
    except (ValueError, json.JSONDecodeError):
        return False


def _salvage_json(text: str) -> str:
    """Recupera o primeiro objeto JSON válido mesmo com lixo antes/depois ou JSONs concatenados."""
    decoder = json.JSONDecoder()
    idx = 0
    while True:
        try:
            obj, _ = decoder.raw_decode(text, idx)
            if isinstance(obj, dict):
                return json.dumps(obj, ensure_ascii=False)
        except (ValueError, json.JSONDecodeError):
            pass
        try:
            idx = text.index("{", idx + 1)
        except ValueError:
            break
    return ""


def clean_json(text: str) -> str:
    """
    Limpa o texto retornado pela IA para extrair apenas o JSON válido.
    Remove backticks de markdown, textos antes/depois do JSON e tenta corrigir erros comuns.
    """
    if not text:
        return "{}"
    
    # Remove blocos de código markdown (```json ... ``` ou ``` ... ```)
    text = re.sub(r'```(?:json)?\s*(.*?)\s*```', r'\1', text, flags=re.DOTALL)
    
    # Tenta encontrar o primeiro '{' e o último '}'
    start = text.find('{')
    end = text.rfind('}')
    
    if start != -1 and end != -1:
        text = text[start:end+1]
    
    # Remove comentários estilo // ou # (comuns em outputs de IAs)
    text = re.sub(r'^\s*//.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*#.*$', '', text, flags=re.MULTILINE)
    
    # Tenta remover vírgulas extras no final de arrays ou objetos [1, 2, ] -> [1, 2]
    text = re.sub(r',\s*([\]}])', r'\1', text)
    
    candidate = text.strip()
    if _is_valid_json(candidate):
        return candidate

    # Fallback: extrair o primeiro objeto JSON válido do texto original
    return _salvage_json(text) or candidate


class MercadoAnalysis(BaseModel):
    sentimento: str = "neutro"
    score: int = 50
    resumo: str = ""
    oportunidades: List[str] = []
    riscos: List[str] = []

    @field_validator("sentimento")
    @classmethod
    def sentimento_valido(cls, v):
        if v not in ("otimista", "neutro", "pessimista"):
            return "neutro"
        return v

    @field_validator("score")
    @classmethod
    def score_valido(cls, v):
        return max(0, min(100, v if isinstance(v, (int, float)) else 50))


class VolatilidadeGlobal(BaseModel):
    nivel: str = "moderado"
    resumo: str = ""

    @field_validator("nivel")
    @classmethod
    def nivel_valido(cls, v):
        if v not in ("baixo", "moderado", "alto", "muito_alto"):
            return "moderado"
        return v


class Recomendacao(BaseModel):
    tipo: str = "aguardar"
    ativo: str = ""
    mercado: str = ""
    motivo: str = ""

    @field_validator("tipo")
    @classmethod
    def tipo_valido(cls, v):
        if v not in ("compra", "venda", "aguardar"):
            return "aguardar"
        return v


class RiscoGlobal(BaseModel):
    risco: str = ""
    probabilidade: str = "media"
    impacto: str = "medio"

    @field_validator("probabilidade")
    @classmethod
    def prob_valida(cls, v):
        return v if v in ("baixa", "media", "alta") else "media"

    @field_validator("impacto")
    @classmethod
    def impacto_valido(cls, v):
        return v if v in ("baixo", "medio", "alto") else "medio"


class AnaliseCompleta(BaseModel):
    sentimento_geral: str = "neutro"
    score_confianca: int = 50
    mercados: dict = {}
    volatilidade_global: dict = {}
    recomendacoes_top3: List[dict] = []
    riscos_globais: List[dict] = []
    resumo_executivo: str = ""

    @field_validator("sentimento_geral")
    @classmethod
    def sentimento_geral_valido(cls, v):
        if v not in ("otimista", "neutro", "pessimista"):
            return "neutro"
        return v

    @field_validator("score_confianca")
    @classmethod
    def score_confianca_valido(cls, v):
        return max(0, min(100, v if isinstance(v, (int, float)) else 50))


def validate_trade_consistency(setup: dict) -> dict:
    """Validates LONG/SHORT trade setup consistency.
    - LONG (compra): stop < entrada < alvo1 <= alvo2
    - SHORT (venda): stop > entrada > alvo1 >= alvo2
    Returns the setup with 'consistente' flag added.
    """
    direcao = setup.get("direcao", "compra")
    entrada = setup.get("entrada")
    stop = setup.get("stop") or setup.get("stop_loss")
    alvo1 = setup.get("alvo1")
    alvo2 = setup.get("alvo2")

    if not all(isinstance(v, (int, float)) for v in [entrada, stop, alvo1]):
        setup["consistente"] = False
        return setup

    if direcao == "venda":
        setup["consistente"] = stop > entrada > alvo1 >= (alvo2 if alvo2 else alvo1)
    else:
        setup["consistente"] = stop < entrada < alvo1 <= (alvo2 if alvo2 else alvo1)

    return setup


def validate_analysis_response(raw: dict) -> dict:
    """Validate and sanitize an AI analysis response."""
    try:
        validated = AnaliseCompleta(**raw)
        result = validated.model_dump()

        result["mercados"] = {
            mk: MercadoAnalysis(**v).model_dump() if isinstance(v, dict) else MercadoAnalysis().model_dump()
            for mk, v in raw.get("mercados", {}).items()
        }
        result["volatilidade_global"] = VolatilidadeGlobal(**raw.get("volatilidade_global", {})).model_dump()
        result["recomendacoes_top3"] = [
            Recomendacao(**r).model_dump() if isinstance(r, dict) else Recomendacao().model_dump()
            for r in raw.get("recomendacoes_top3", [])
        ]
        result["riscos_globais"] = [
            RiscoGlobal(**r).model_dump() if isinstance(r, dict) else RiscoGlobal().model_dump()
            for r in raw.get("riscos_globais", [])
        ]

        return result
    except Exception as e:
        logger.warning(f"Validation error, returning sanitized default: {e}")
        return AnaliseCompleta().model_dump()
