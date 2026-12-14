"""Filtro de captura por espécie: ler e salvar, por conta."""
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
