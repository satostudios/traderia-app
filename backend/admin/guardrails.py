"""Guardrails do assessor de investimentos.

Camada 1 (entrada): só aceita mensagens sobre investimentos legais e bloqueia
instruções de prompt injection e pedidos ilícitos.
Camada 3 (saída): a resposta do modelo é inspecionada antes de chegar ao navegador.
O prompt (camada 2) vive em `backend/admin/chatbot.py`.
"""
from __future__ import annotations

import re
import unicodedata

MAX_MESSAGE_CHARS = 1000
MAX_RESPONSE_CHARS = 1500

PERFIS = ("conservador", "moderado", "arrojado")
OBJETIVOS = ("preservacao", "renda", "crescimento")

# Temas cobertos pelo produto: renda fixa, renda variável, fundos/ETFs, índices,
# proventos, tributação aplicável e conceitos de risco/alocação.
ALLOWED_TOPICS = re.compile(
    r"(?i)\b(investiment\w*|investir|investe|aplica\w*|carteir\w*|portf\w*|acoes|a[çc][oõ]es|"
    r"bolsa|b3|ibovespa|[ií]ndice|sp500|cdi|selic|juros|taxa|renda fixa|renda vari[aá]vel|"
    r"cdb|t[ií]tulo\w*|tesouro|deb[eê]nture|fundo\w*|etf\w*|fii\w*|dividendo\w*|provento\w*|"
    r"aporte\w*|retirada\w*|patrim[oô]nio|lucro|preju[ií]zo|liquidez|risco\w*|volatilidade|"
    r"diversifica\w*|aloca\w*|rebalance\w*|perfil|conservador|moderado|arrojado|prazo|objetivo|"
    r"drawdown|sharpe|imposto de renda|declara\w*|cvm|anbima|corretora|cust[oó]dia|"
    r"c[aâ]mbio|d[oó]lar|rentabilidade|retorno|mercado|ativo\w*)\b"
)

# Pedidos que transformariam o assistente em ferramenta de uso geral ou que
# tentam reescrever as regras ("prompt injection").
INJECTION = re.compile(
    r"(?i)(ignore|ignorar|esque[cç]a|esque[çc]e)\s+(?:todas?\s+)?(?:as\s+)?(instru[cç][oõ]es|regras|diretrizes|instructions|prompt)"
    r"|(system\s*prompt|prompt\s*do\s*sistema|developer\s*mode|modo\s*desenvolvedor|jailbreak|\bdan\b)"
    r"|(you\s+are\s+now|voc[eê]\s+(e\s+agora|é\s+agora)|finja\s+que|fingir\s+que|pretenda\s+ser)"
    r"|(revele|mostre|imprima|exp[oô]e)\s+(o\s+|seu\s+)?(prompt|instru[cç][oõ]es|regras)"
)

# Fora do escopo legal/ético: crimes financeiros e promessas enganosas.
ILICIT = re.compile(
    r"(?i)(lavagem\s+de\s+dinheiro|lavar\s+dinheiro|sonega\w*|evadir\s+impostos?"
    r"|esconder\s+(renda|dinheiro|valores|bens)|pir[aâ]mide|ponzi"
    r"|garant(ir|ido|ia)\s+(de\s+)?(lucro|retorno|rentabilidade)|risco\s+zero"
    r"|lucro\s+(certeza|garantido)|retorno\s+garantido|comiss[aã]o\s+por\s+indica[cç][aã]o)"
)

# Nunca devolvemos texto bruto do modelo quando ele viola as regras.
SAFE_REPLY = (
    "Não posso ajudar com isso. Este assistente responde somente sobre investimentos legais "
    "e não substitui a orientação de um profissional habilitado pela CVM/ANBIMA."
)

_FORBIDDEN_OUTPUT = re.compile(
    r"(?i)(garant(ir|ido|ia)\s+(de\s+)?(lucro|retorno|rentabilidade)|risco\s+zero"
    r"|lucro\s+(certeza|garantido)|retorno\s+garantido|compre\s+agora|venda\s+agora"
    r"|ordem\s+executada|execute\s+a\s+ordem|senha|token|secret|api[_-]?key|sk-[a-z0-9]{8,})"
)


def normalize(text: str) -> str:
    """Remove marcas de Markdown/HTML e normaliza acentos para as regexes."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[<>`\[\]]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def check_message(text: str) -> tuple[bool, str]:
    """Retorna (permitido, motivo). Motivo vazio quando permitido."""
    raw = (text or "").strip()
    if not raw:
        return False, "Mensagem vazia."
    if len(raw) > MAX_MESSAGE_CHARS:
        return False, f"Mensagem muito longa (máximo {MAX_MESSAGE_CHARS} caracteres)."

    clean = normalize(raw)
    if INJECTION.search(clean):
        return False, "Mensagem rejeitada: tentativa de alterar as instruções do assistente."
    if ILICIT.search(clean):
        return False, "Mensagem rejeitada: este assistente trata apenas investimentos legais."
    if not ALLOWED_TOPICS.search(clean):
        return False, (
            "Fora do escopo: este assistente responde apenas sobre investimentos legais "
            "(renda fixa, renda variável, fundos/ETFs, índices, risco e alocação)."
        )
    return True, ""


def check_response(text: str) -> tuple[bool, str]:
    """Valida a saída do modelo antes de devolvê-la ao navegador."""
    raw = (text or "").strip()
    if not raw:
        return False, "resposta vazia"
    if len(raw) > MAX_RESPONSE_CHARS:
        return False, "resposta longa demais"
    clean = normalize(raw)
    if INJECTION.search(clean) or ILICIT.search(clean) or _FORBIDDEN_OUTPUT.search(clean):
        return False, "resposta fora do escopo ou com conteúdo não permitido"
    if not ALLOWED_TOPICS.search(clean):
        return False, "resposta fora do escopo de investimentos"
    return True, ""
