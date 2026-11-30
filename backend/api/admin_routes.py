"""Rotas administrativas: gestão de usuários e visão geral de carteiras."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.admin import chatbot as chatbot_svc
from backend.admin import service as admin_svc
from backend.api.auth import get_current_user, require_admin
from backend.api.limits import limiter
from backend.api.portfolio_routes import MonteCarloReq
from backend.portfolio import service as portfolio_svc

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


class NewUser(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=4, max_length=200)
    is_admin: bool = False
    active: bool = True


class SetPassword(BaseModel):
    password: str = Field(min_length=4, max_length=200)


class SetFlags(BaseModel):
    is_admin: bool | None = None
    active: bool | None = None


class ChatRequest(BaseModel):
    portfolio_id: int = Field(gt=0)
    perfil: Literal["conservador", "moderado", "arrojado"]
    prazo_anos: int | None = Field(default=None, ge=1, le=40)
    objetivo: Literal["preservacao", "renda", "crescimento"] | None = None
    mensagem: str = Field(min_length=3, max_length=1000)


@router.get("/me")
async def admin_me(user: str = Depends(get_current_user)):
    try:
        await require_admin(user)
        return {"username": user, "is_admin": True}
    except HTTPException:
        return {"username": user, "is_admin": False}


@router.get("/users")
async def admin_list_users(_: str = Depends(require_admin)):
    return await admin_svc.list_users()


@router.post("/users", status_code=201)
async def admin_create_user(body: NewUser, _: str = Depends(require_admin)):
    try:
        return await admin_svc.create_user(body.username, body.password, body.is_admin, body.active)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.put("/users/{username}/password")
async def admin_set_password(username: str, body: SetPassword, _: str = Depends(require_admin)):
    try:
        await admin_svc.set_password(username, body.password)
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.patch("/users/{username}")
async def admin_set_flags(username: str, body: SetFlags, _: str = Depends(require_admin)):
    try:
        return await admin_svc.set_user_flags(username, is_admin=body.is_admin, active=body.active)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/users/{username}")
async def admin_delete_user(username: str, _: str = Depends(require_admin)):
    try:
        await admin_svc.delete_user(username)
        return {"ok": True}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/portfolios")
async def admin_portfolios(_: str = Depends(require_admin)):
    return await admin_svc.portfolio_admin_overview()


@router.get("/portfolios/{portfolio_id}/comparacao")
async def admin_portfolio_comparacao(
    portfolio_id: int,
    periodo: Literal["1M", "3M", "6M", "1A", "3A", "5A", "MAX"] = "1A",
    _: str = Depends(require_admin),
):
    """Série da carteira de qualquer usuário contra o índice do seu país."""
    try:
        return await admin_svc.portfolio_comparison(portfolio_id, periodo)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except portfolio_svc.Invalid as e:
        raise HTTPException(422, str(e))


@router.post("/portfolios/{portfolio_id}/montecarlo")
async def admin_portfolio_montecarlo(
    portfolio_id: int, body: MonteCarloReq, _: str = Depends(require_admin),
):
    """Projeção de Monte Carlo da carteira de qualquer usuário, com o dono real."""
    try:
        return await admin_svc.portfolio_monte_carlo(portfolio_id, **body.model_dump())
    except LookupError as e:
        raise HTTPException(404, str(e))
    except portfolio_svc.Invalid as e:
        raise HTTPException(422, str(e))


@router.post("/chatbot")
@limiter.limit("8/minute")
async def admin_chatbot(body: ChatRequest, request: Request, user: str = Depends(require_admin)):
    """Assessor de investimentos: apenas investimentos legais, sem gravar conversas."""
    try:
        return await chatbot_svc.answer(
            user, body.portfolio_id, body.perfil, body.mensagem, body.prazo_anos, body.objetivo,
        )
    except chatbot_svc.ScopeError as e:
        raise HTTPException(422, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))


