"""
Entrypoint principal da API FastAPI - Traderia.
Production-hardened: JWT auth, strict CORS, rate limiting, no public /docs.
"""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Depends, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from backend.config import settings
from backend.api.routes import router as market_router
from backend.api.portfolio_routes import router as portfolio_router
from backend.api.legal_routes import public_router as legal_public_router, account_router as legal_account_router
from backend.api.admin_routes import router as admin_router
from backend.api.limits import limiter
from backend.api.auth import get_current_user, login, refresh, Token, RefreshRequest
from backend.pipeline import PIPELINE_LOCK, run_daily_pipeline
from backend.db.postgres import create_tables, engine
from backend.db.redis_client import close_redis
from backend.scheduler import setup_scheduler
from backend.reserve.service import autoload as reserve_autoload

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── Rate limiter (instância compartilhada com rotas com limites específicos) ──

# ── Pipeline lock — shared with backend/pipeline.py + backend/scheduler.py (H8) ─────
# PIPELINE_LOCK imported from pipeline; alias for backwards compat if needed
_pipeline_lock = PIPELINE_LOCK

# ── App — docs only in development ───────────────────────────────────────────
is_dev = settings.environment != "production"

app = FastAPI(
    title="Traderia API",
    version="1.0.0",
    docs_url="/docs"    if is_dev else None,
    redoc_url="/redoc"  if is_dev else None,
    openapi_url="/openapi.json" if is_dev else None,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ── CORS — strict in production ───────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)

# ── Auth endpoint ─────────────────────────────────────────────────────────────
@app.post("/auth/token", response_model=Token, tags=["auth"])
@limiter.limit("10/minute")
async def token(form: OAuth2PasswordRequestForm = Depends(), request: Request = None):
    return await login(form, request)


@app.post("/auth/refresh", response_model=Token, tags=["auth"])
@limiter.limit("10/minute")
async def refresh_token(body: RefreshRequest, request: Request = None):
    return await refresh(body, request)

# ── Manual pipeline trigger (dev/test only) ───────────────────────────────────
if is_dev:
    @app.post("/run-now", tags=["dev"], dependencies=[Depends(get_current_user)])
    @limiter.limit("1/minute")
    async def run_now(request: Request):
        """Triggers the full pipeline immediately. Only available in development."""
        if _pipeline_lock.locked():
            return {"status": "busy", "detail": "Pipeline já está em execução"}
        async with _pipeline_lock:
            result = await run_daily_pipeline()
            return {"status": "ok", "pipeline_id": result["pipeline_id"], "elapsed_seconds": result["elapsed_seconds"]}

# ── Protected market routes ───────────────────────────────────────────────────
app.include_router(
    market_router,
    dependencies=[Depends(get_current_user)],
)

# ── Carteiras comparativas (cada rota recebe o usuário do token) ──────────────
app.include_router(portfolio_router, dependencies=[Depends(get_current_user)])

# ── LGPD: informações do operador (públicas) e direitos do titular (com login) ──
app.include_router(legal_public_router)
app.include_router(legal_account_router, dependencies=[Depends(get_current_user)])
app.include_router(admin_router, dependencies=[Depends(get_current_user)])

# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Iniciando API Traderia...")
    try:
        await create_tables()
    except Exception as e:
        logger.error(f"Erro ao inicializar PostgreSQL: {e}")
    try:
        from backend.api.auth import _load_extra_users
        from backend.admin.service import ensure_seed_users
        await ensure_seed_users(_load_extra_users())
    except Exception as e:
        logger.warning(f"Bootstrap de usuários extras falhou: {e}")
    # Banco reserva em segundo plano: a API já responde enquanto carrega.
    reserve_task = asyncio.create_task(reserve_autoload())
    scheduler = setup_scheduler()
    scheduler.start()
    logger.info("Scheduler iniciado.")
    yield
    scheduler.shutdown(wait=False)
    if not reserve_task.done():
        reserve_task.cancel()
    logger.info("Encerrando API Traderia...")
    await close_redis()
    await engine.dispose()

app.router.lifespan_context = lifespan

@app.get("/", tags=["health"])
async def root():
    return {"status": "online"}

@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok"}
