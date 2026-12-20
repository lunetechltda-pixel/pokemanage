"""Aba Prey (cartelas do dia, rolar, escolher, caçar) e a pausa manual ("Retomar Agora")."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from prey import PreyError

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager


class RollIn(BaseModel):
    card: int = Field(ge=0, le=1)
    category: str = Field(max_length=12)


class ChooseIn(BaseModel):
    card: int = Field(ge=0, le=1)
    pk: int = Field(ge=1)


class WindowIn(BaseModel):
    start: int = Field(alias="from")
    to: int

    model_config = {"populate_by_name": True}


class ScheduleIn(BaseModel):
    windows: list[WindowIn] = Field(default_factory=list, max_length=6)
    noTopCatch: bool = True
    noTower: bool = False
    card: int | None = Field(default=None, ge=0, le=1)
    back: bool | None = None


class AreaIn(BaseModel):
    card: int = Field(ge=0, le=1)
    areas: list[str] = Field(default_factory=list, max_length=20)


class HuntPreyIn(BaseModel):
    card: int = Field(ge=0, le=1)
    back: bool = True


def register_prey_routes(app: FastAPI, manager: "AccountManager", auth: "Auth") -> None:
    def fail(message: str, status: int) -> JSONResponse:
        return JSONResponse({"error": message}, status_code=status)

    def prey_of(acc_id: int):
        conn = manager.get(acc_id)
        return getattr(conn, "prey", None) if conn is not None else None

    async def act(acc_id: int, request: Request, tok: str | None, action, *, changes: bool = True):
        if (r := auth.guard(request, tok)):
            return r
        prey = prey_of(acc_id)
        if prey is None:
            return fail("conta não encontrada ou desligada", 404)
        if changes and getattr(manager.get(acc_id), "tower_busy", False):
            return fail("Pokémon na Torre: a Prey fica bloqueada até a Torre acabar.", 409)
        try:
            await action(prey)
        except PreyError as e:
            return fail(str(e), e.status)
        return {"ok": True, "prey": prey.view()}

    @app.get("/api/accounts/{acc_id}/prey")
    async def view(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        async def nothing(_prey):
            return None
        return await act(acc_id, request, tok, nothing, changes=False)

    @app.post("/api/accounts/{acc_id}/prey/roll")
    async def roll(acc_id: int, body: RollIn, request: Request, tok: str | None = Query(None, alias="token")):
        return await act(acc_id, request, tok, lambda p: p.roll(body.card, body.category))

    @app.post("/api/accounts/{acc_id}/prey/choose")
    async def choose(acc_id: int, body: ChooseIn, request: Request, tok: str | None = Query(None, alias="token")):
        return await act(acc_id, request, tok, lambda p: p.choose(body.card, body.pk))

    @app.post("/api/accounts/{acc_id}/prey/hunt")
    async def hunt(acc_id: int, body: HuntPreyIn, request: Request, tok: str | None = Query(None, alias="token")):
        async def start(p):
            p.start(body.card, back=body.back)
        return await act(acc_id, request, tok, start)

    @app.put("/api/accounts/{acc_id}/prey/schedule")
    async def schedule(acc_id: int, body: ScheduleIn, request: Request, tok: str | None = Query(None, alias="token")):
        async def save(p):
            p.configure_schedule([{"from": w.start, "to": w.to} for w in body.windows], body.noTopCatch, body.noTower, body.card, body.back)
        return await act(acc_id, request, tok, save, changes=False)

    @app.put("/api/accounts/{acc_id}/prey/area")
    async def area(acc_id: int, body: AreaIn, request: Request, tok: str | None = Query(None, alias="token")):
        async def save(p):
            p.set_area(body.card, body.areas)
        return await act(acc_id, request, tok, save)

    @app.post("/api/accounts/{acc_id}/prey/launch")
    async def launch(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        async def go(p):
            p.launch()
        return await act(acc_id, request, tok, go, changes=False)

    @app.delete("/api/accounts/{acc_id}/prey/launch")
    async def cancel(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        async def end(p):
            p.cancel()
        return await act(acc_id, request, tok, end, changes=False)

    @app.delete("/api/accounts/{acc_id}/prey/hunt")
    async def stop(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        async def end(p):
            p.stop()
        return await act(acc_id, request, tok, end, changes=False)

    @app.post("/api/accounts/{acc_id}/hunt-pause/resume")
    async def resume(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        conn = manager.get(acc_id)
        if conn is None:
            return fail("conta não encontrada ou desligada", 404)
        conn.resume_hunt()
        return {"ok": True}
