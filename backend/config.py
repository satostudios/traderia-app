"""
Centralised configuration with Pydantic Settings.
All env vars are validated at startup — missing required vars crash fast.
"""

from pydantic_settings import BaseSettings
from pydantic import field_validator
from typing import List
import os


class Settings(BaseSettings):
    # ── App ──────────────────────────────────────────────────────────
    environment: str = "development"          # development | production
    log_level:   str = "INFO"
    secret_key:  str = "change-me-in-production-use-openssl-rand-hex-32"

    # ── CORS ─────────────────────────────────────────────────────────
    allowed_origins: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    # ── Database ─────────────────────────────────────────────────────
    database_url: str = "sqlite+aiosqlite:///./traderia.db"

    # ── Redis ────────────────────────────────────────────────────────
    redis_url:      str = "redis://localhost:6379/0"
    redis_password: str = ""

    # ── AI Keys (at least one required) ──────────────────────────────
    groq_api_key:       str = ""
    mistral_api_key:    str = ""
    google_ai_api_key:  str = ""
    anthropic_api_key:  str = ""
    deepseek_api_key:   str = ""

    # ── JWT ──────────────────────────────────────────────────────────
    jwt_algorithm:        str = "HS256"
    jwt_expire_minutes:        int = 30       # 30 min
    jwt_refresh_expire_minutes: int = 10080   # 7 days

    # ── OpenCode (local AI proxy) ────────────────────────────────────
    opencode_api_url: str = ""
    opencode_api_key: str = ""
    opencode_model:   str = "qwen2.5:3b"   # mesmo modelo padrão de OLLAMA_MODELS no compose

    # ── Auth (usuários adicionais) ───────────────────────────────────
    # JSON: {"usuario": "bcrypt_hash", ...}
    # Gera hash: python -c "from passlib.context import CryptContext; print(CryptContext(['bcrypt']).hash('traderia'))"
    auth_users: str = ""

    # ── LiteLLM Gateway ─────────────────────────────────────────────
    litellm_api_url: str = ""
    litellm_master_key: str = ""

    # ── OpenRouter Models ────────────────────────────────────────────
    # Modelos gratuitos do OpenRouter. nemotron-3-ultra foi renomeada para -550b-a55b;
    # gpt-oss-120b virou paga; ox-alpha/stealth foi removida do OpenRouter.
    openrouter_models: str = (
        "nvidia/nemotron-3-ultra-550b-a55b:free,"
        "nvidia/nemotron-3-super-120b-a12b:free,"
        "google/gemma-4-31b-it:free,"
        "z-ai/glm-5.2:free,"
        "minimax/minimax-m3:free"
    )

    # ── LGPD / identificação do operador (aparece nos Termos e na Política) ──
    # Preencha no .env. Vazio = a página mostra "não informado".
    legal_controller_name: str = ""      # nome ou razão social do controlador
    legal_controller_document: str = ""  # CPF ou CNPJ
    legal_contact_email: str = ""        # canal para o titular exercer direitos
    legal_dpo_name: str = ""             # encarregado (LGPD art. 41)
    legal_dpo_email: str = ""
    legal_city: str = ""                 # foro / cidade do operador
    audit_retention_days: int = 1825     # histórico de alterações das carteiras (5 anos)

    # ── Banco reserva (análises passadas que vêm junto com o código) ─────────
    reserve_autoload: bool = True        # carrega ao subir, sem apagar nem sobrescrever nada
    reserve_file: str = ""               # vazio = backend/data/reserva/traderia_reserva_v1.jsonl.xz

    @property
    def openrouter_model_list(self) -> list[tuple[str, str]]:
        """Returns [(client_id, model_name), ...] garantindo unicidade dos IDs (AUDIT-09)."""
        models = [m.strip() for m in self.openrouter_models.split(",") if m.strip()]
        result = []
        seen_ids: set[str] = set()
        for i, m in enumerate(models):
            # Remove sufixo de tier (:free, :nitro, etc.)
            model_clean = m.split(":")[0]
            parts = model_clean.split("/")
            # Usa "provedor_modelo" como base do ID
            base = f"{parts[0]}_{parts[1]}" if len(parts) >= 2 else model_clean
            # Sanitiza para usar como identificador Python válido
            client_id = f"or_{base.replace('/', '_').replace('-', '_').lower()}"
            # Garante unicidade adicionando índice se houver colisão
            if client_id in seen_ids:
                client_id = f"{client_id}_{i}"
            seen_ids.add(client_id)
            result.append((client_id, m))
        return result

    # ── Rate limiting ────────────────────────────────────────────────
    rate_limit_per_minute: int = 30

    @field_validator("secret_key")
    @classmethod
    def secret_key_must_be_strong(cls, v: str) -> str:
        default = "change-me-in-production-use-openssl-rand-hex-32"
        if v == default:
            env = os.environ.get("ENVIRONMENT", "development")
            if env == "production":
                raise ValueError(
                    "SECRET_KEY must be set in production. "
                    "Generate with: openssl rand -hex 32"
                )
            import logging
            logging.getLogger(__name__).warning(
                "⚠️  SECRET_KEY is using the default value. "
                "Set a strong key: openssl rand -hex 32"
            )
        return v

    model_config = {"env_file": ".env", "case_sensitive": False, "extra": "ignore"}


settings = Settings()
