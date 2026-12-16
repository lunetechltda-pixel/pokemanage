"""Venda automática no Market: ler regras/log e salvar as regras de uma conta."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import sale_profiles as sp

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager


class RuleIn(BaseModel):
    itemId: int
    strategy: str = "undercut"
    value: int = 1
    reserve: int = 0
    minPrice: int = 0
    moeda: str = "gold"
    period: str | None = None          # janela da média das regras em %: 24h | 3d | 7d
    confirmed: dict | None = None      # venda abaixo de 70% do mercado que a pessoa já confirmou


class MarketSellIn(BaseModel):
    on: bool
    rules: list[RuleIn]


class ConfirmIn(BaseModel):
    itemId: int = Field(ge=1)
    price: int = Field(ge=1)
    ref: int | None = None
    moeda: str = "gold"


def register_marketsell_routes(app: FastAPI, manager: "AccountManager", auth: "Auth") -> None:
    def as_of(acc_id: int):
        conn = manager.get(acc_id)
        return getattr(conn, "autosell", None) if conn is not None else None

    @app.get("/api/accounts/{acc_id}/market-sell")
    async def get_ms(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        a = as_of(acc_id)
        if a is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        return a.card()

    @app.put("/api/accounts/{acc_id}/market-sell")
    async def put_ms(acc_id: int, body: MarketSellIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        a = as_of(acc_id)
        if a is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        try:
            a.configure(on=body.on, rules=[r.model_dump() for r in body.rules])
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        sp.detach_if_edited(a.store, acc_id, a.config()["rules"])
        return {"ok": True, **a.card()}

    @app.post("/api/accounts/{acc_id}/market-sell/confirm")
    async def confirm(acc_id: int, body: ConfirmIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        a = as_of(acc_id)
        if a is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        if not a.confirm(body.itemId, price=body.price, ref=body.ref, moeda=body.moeda):
            return JSONResponse({"error": "esta conta não tem mais essa regra de venda"}, status_code=404)
        sp.confirm(a.store, acc_id, body.itemId, {"price": body.price, "ref": body.ref}, body.moeda)
        return {"ok": True, **a.card()}
