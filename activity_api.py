"""Aba Automação › Atividades e eventos: perfis de atividades e o horário da Torre de cada conta."""
from __future__ import annotations

import logging

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import activity_profiles as ap
from tower_raid import KNOWN_OPTIONS, TARGETS

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager
    from store import Store

log = logging.getLogger("activity_api")


class ActivityProfileIn(BaseModel):
    name: str
    data: dict


class ActivityApplyIn(BaseModel):
    profileId: int


class TowerTimeIn(BaseModel):
    hour: int | None = None
    minute: int | None = None


def _tower_options(conns) -> list[str]:
    """As opções de escolha da Torre para a lista: as conhecidas e as que o jogo já ofereceu a alguma conta."""
    ids = list(KNOWN_OPTIONS)
    for c in conns:
        tr = getattr(c, "towerraid", None)
        for i in (tr.seen_options() if tr is not None else []):
            if i not in ids:
                ids.append(i)
    return ids


def _bosses(conns: list) -> list[dict]:
    """Os bosses com arena que alguma conta conhece, do mais acessível ao mais forte."""
    out: dict[str, dict] = {}
    for c in conns:
        names = {b.get("key"): b for b in c.boss_catalog}
        for card in c.boss_playable:
            key = card.get("key")
            info = names.get(key) or {}
            if key and key not in out:
                out[key] = {"key": key, "name": info.get("name") or card.get("nome") or key,
                            "level": card.get("minNivelTreinador") or info.get("level") or 0}
    return sorted(out.values(), key=lambda b: (b["level"], b["name"]))


def register_activity_routes(app: FastAPI, manager: "AccountManager", store: "Store", auth: "Auth") -> None:
    def err(e: ap.ActivityError) -> JSONResponse:
        return JSONResponse({"error": str(e)}, status_code=e.status)

    def view(p: dict) -> dict:
        data = ap.clean(p["data"])
        return {"id": p["id"], "name": p["name"], "data": data, "summary": ap.summary(data)}

    @app.get("/api/activities/profiles")
    async def list_profiles(request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        return {"profiles": [view(p) for p in ap.load(store)], "active": ap.active_map(store),
                "custom": ap.custom_accounts(store), "times": ap.times(store), "default": ap.default_data(),
                "targets": list(TARGETS), "bosses": _bosses(manager.connections()),
                "towerOptions": _tower_options(manager.connections())}

    @app.post("/api/activities/profiles")
    async def create_profile(body: ActivityProfileIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            p = ap.add(store, body.name, body.data)
        except ap.ActivityError as e:
            return err(e)
        return {"ok": True, "profile": view(p)}

    @app.put("/api/activities/profiles/{profile_id}")
    async def edit_profile(profile_id: int, body: ActivityProfileIn, request: Request,
                           tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            p = ap.update(store, profile_id, body.name, body.data, manager.get)
        except ap.ActivityError as e:
            return err(e)
        return {"ok": True, "profile": view(p)}

    @app.delete("/api/activities/profiles/{profile_id}")
    async def delete_profile(profile_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            ap.delete(store, profile_id, manager.get)
        except ap.ActivityError as e:
            return err(e)
        return {"ok": True}

    @app.post("/api/accounts/{acc_id}/activity-profile")
    async def apply_profile(acc_id: int, body: ActivityApplyIn, request: Request,
                            tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        conn = manager.get(acc_id)
        try:
            ap.apply(store, acc_id, body.profileId, conn)
        except ap.ActivityError as e:
            return err(e)
        if body.profileId == 0 and conn is not None:          # "Nenhum": a luta em andamento também para
            try:
                await conn.boss.stop()
            except Exception as e:  # noqa: BLE001 - o perfil já está desligado; só a parada imediata falhou
                log.warning("[acc%s] não consegui parar o boss (%s)", conn.acc.index, type(e).__name__)
        return {"ok": True}

    @app.put("/api/accounts/{acc_id}/tower-time")
    async def tower_time(acc_id: int, body: TowerTimeIn, request: Request,
                         tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            ap.set_time(store, acc_id, body.hour, body.minute, manager.get(acc_id))
        except ap.ActivityError as e:
            return err(e)
        return {"ok": True}
