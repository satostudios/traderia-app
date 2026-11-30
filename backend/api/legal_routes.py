"""Rotas LGPD: informações públicas do operador, aceite e direitos do titular."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.api.auth import get_current_user
from backend.legal import service as lg

public_router = APIRouter(prefix="/api/v1/legal", tags=["lgpd"])
account_router = APIRouter(prefix="/api/v1/conta", tags=["lgpd"])


class Accept(BaseModel):
    termos: str = Field(min_length=1, max_length=20)
    privacidade: str = Field(min_length=1, max_length=20)


class DeleteReq(BaseModel):
    confirmacao: str = Field(min_length=1, max_length=40)


@public_router.get("/info")
async def info():
    """Público (a tela de login mostra os documentos antes de entrar)."""
    return lg.public_info()


@account_router.get("/termos")
async def terms_status(user: str = Depends(get_current_user)):
    return await lg.status(user)


@account_router.post("/termos")
async def accept_terms(body: Accept, user: str = Depends(get_current_user)):
    try:
        return await lg.accept(user, body.model_dump())
    except lg.LegalError as e:
        raise HTTPException(409, str(e))


@account_router.get("/meus-dados")
async def export_my_data(user: str = Depends(get_current_user)):
    return await lg.export_data(user)


@account_router.post("/meus-dados/excluir")
async def delete_my_data(body: DeleteReq, user: str = Depends(get_current_user)):
    try:
        return await lg.delete_all(user, body.confirmacao)
    except lg.LegalError as e:
        raise HTTPException(422, str(e))
