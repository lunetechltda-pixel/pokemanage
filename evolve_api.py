"""Auto-evolução: ler o estado e o log, ligar/desligar e ajustar as regras de uma conta."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager


class EvolveIn(BaseModel):
    on: bool
    minPotency: int = Field(0, ge=0, le=5)
    includeTeam: bool = False
    buyStones: bool | None = None          # sem valor: mantém o que estava salvo
    maxStonePrice: int | None = None


def register_evolve_routes(app: FastAPI, manager: "AccountManager", auth: "Auth") -> None:
    def ae_of(acc_id: int):
        conn = manager.get(acc_id)
        return getattr(conn, "autoevo", None) if conn is not None else None

    @app.get("/api/accounts/{acc_id}/evolve")
    async def get_evolve(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        ae = ae_of(acc_id)
        if ae is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        return ae.card()

    @app.put("/api/accounts/{acc_id}/evolve")
    async def put_evolve(acc_id: int, body: EvolveIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        ae = ae_of(acc_id)
        if ae is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        try:
            ae.configure(on=body.on, min_potency=body.minPotency, include_team=body.includeTeam,
                         buy_stones=body.buyStones, max_stone_price=body.maxStonePrice)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"ok": True, **ae.card()}
