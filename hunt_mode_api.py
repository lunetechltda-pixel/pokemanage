"""Modos automáticos de hunt: ler/ajustar o modo e receber o ranking calculado pelo painel."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager


class HuntModeIn(BaseModel):
    mode: str
    maxDeaths: float | None = None
    species: str | None = None
    drop: str | None = None
    regions: list[str] | None = None


class RankingLine(BaseModel):
    slug: str
    xpPokemonH: float = 0
    ouroH: float = 0
    kph: float = 0
    mortesH: float = 0
    inviavel: bool = False


class RankingIn(BaseModel):
    lines: list[RankingLine] = Field(max_length=2000)


def register_huntmode_routes(app: FastAPI, manager: "AccountManager", auth: "Auth") -> None:
    def hm_of(acc_id: int):
        conn = manager.get(acc_id)
        return getattr(conn, "huntmode", None) if conn is not None else None

    def not_found():
        return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)

    @app.get("/api/accounts/{acc_id}/hunt-mode")
    async def get_mode(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        hm = hm_of(acc_id)
        return hm.card() if hm is not None else not_found()

    @app.put("/api/accounts/{acc_id}/hunt-mode")
    async def put_mode(acc_id: int, body: HuntModeIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        hm = hm_of(acc_id)
        if hm is None:
            return not_found()
        try:
            hm.configure(mode=body.mode, max_deaths=body.maxDeaths, species=body.species, drop=body.drop,
                         regions=body.regions)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"ok": True, **hm.card()}

    @app.post("/api/accounts/{acc_id}/hunt-mode/ranking")
    async def ranking(acc_id: int, body: RankingIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        hm = hm_of(acc_id)
        if hm is None:
            return not_found()
        return await hm.consider([l.model_dump() for l in body.lines])
