"""Filtro de captura por espécie e aviso de captura (Shiny, P4+, nota): ler e salvar, por conta."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from game_data import POKEMON_NAMES

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager


class FilterIn(BaseModel):
    mode: str
    species: list[str] = []
    once: bool = False


class AlertsIn(BaseModel):
    on: bool = False
    species: list[str] = []
    p4: bool = False
    p45: bool = False
    shiny: bool = False
    minGrade: str | float | None = None      # "3,8" ou 4.3: a vírgula é aceita


def register_capture_filter_routes(app: FastAPI, manager: "AccountManager", auth: "Auth") -> None:
    names = sorted({n for n in POKEMON_NAMES.values() if n})

    def f_of(acc_id: int):
        conn = manager.get(acc_id)
        return getattr(conn, "capfilter", None) if conn is not None else None

    @app.get("/api/accounts/{acc_id}/capture-filter")
    async def get_cf(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        f = f_of(acc_id)
        if f is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        return {**f.config(), "suggestions": names}

    def alerts_of(acc_id: int):
        conn = manager.get(acc_id)
        return getattr(conn, "capalerts", None) if conn is not None else None

    @app.get("/api/accounts/{acc_id}/capture-alerts")
    async def get_ca(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        a = alerts_of(acc_id)
        if a is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        return {**a.config(), "suggestions": names}

    @app.put("/api/accounts/{acc_id}/capture-alerts")
    async def put_ca(acc_id: int, body: AlertsIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        a = alerts_of(acc_id)
        if a is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        try:
            a.configure(on=body.on, species=body.species, p4=body.p4, p45=body.p45, shiny=body.shiny, min_grade=body.minGrade)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"ok": True, **a.config()}

    @app.get("/api/accounts/{acc_id}/captured-listed")
    async def get_listed(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        """O mini-inventário da Pokébola: o que bateu nos avisos nesta sessão, do mais novo para o mais antigo."""
        if (r := auth.guard(request, tok)):
            return r
        conn = manager.get(acc_id)
        if conn is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        return {"items": conn.captures.listed()}

    @app.put("/api/accounts/{acc_id}/capture-filter")
    async def put_cf(acc_id: int, body: FilterIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        f = f_of(acc_id)
        if f is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        try:
            f.configure(mode=body.mode, species=body.species, once=body.once)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"ok": True, **f.config()}
