"""Perfis de automação: criar a partir de uma conta, listar, renomear, apagar e aplicar numa conta."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import actions_api
import profile_form
import profiles as pf
from game_data import BALL_NAMES, POKEMON_NAMES, item_icon_path, item_name
from inventory import POTION_NAMES
from maps import REGION_LABELS
from shop import BUYABLE_BALL_IDS

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager
    from store import Store


class CreateIn(BaseModel):
    name: str
    fromAccount: int | None = None
    form: dict | None = None


class UpdateIn(BaseModel):
    name: str
    form: dict


class RenameIn(BaseModel):
    name: str


class ApplyIn(BaseModel):
    profileId: int


def register_profile_routes(app: FastAPI, manager: "AccountManager", store: "Store", auth: "Auth") -> None:
    def err(e: pf.ProfileError) -> JSONResponse:
        return JSONResponse({"error": str(e)}, status_code=e.status)

    def view(p: dict) -> dict:
        return {"id": p["id"], "name": p["name"], "summary": pf.summary(p["data"])}

    @app.get("/api/profiles")
    async def list_profiles(request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        return {"profiles": [view(p) for p in pf.load(store)], "active": pf.active_map(store), "max": pf.MAX_PROFILES,
                "off": pf.off_accounts(store)}

    def missing() -> JSONResponse:
        return JSONResponse({"error": "perfil não encontrado"}, status_code=404)

    def bad(e: ValueError) -> JSONResponse:
        return JSONResponse({"error": str(e)}, status_code=400)

    @app.get("/api/profiles/options")
    async def editor_options(request: Request, tok: str | None = Query(None, alias="token")):
        """Listas que o editor oferece. Os drops vêm do catálogo do jogo (vazio se o site não respondeu)."""
        if (r := auth.guard(request, tok)):
            return r
        catalog = await actions_api.load_catalog()
        drops = {str(l.get("name")) for c in ((catalog or {}).get("full") or {}).values()
                 for l in c.get("loot") or [] if isinstance(l, dict) and l.get("name")}
        from telemetry import BALL_ICONS, _abs  # o painel mostra o sprite real de cada item
        return {"species": sorted({n for n in POKEMON_NAMES.values() if n}), "drops": sorted(drops),
                "potions": [{"id": i, "name": n, "icon": _abs(item_icon_path(i))} for i, n in sorted(POTION_NAMES.items())],
                "balls": [{"id": i, "name": BALL_NAMES[i], "icon": _abs(BALL_ICONS.get(i))} for i in sorted(BUYABLE_BALL_IDS)],
                "revives": [{"id": i, "name": item_name(i), "icon": _abs(item_icon_path(i))} for i in (205, 206)],
                "regions": [{"id": k, "label": v} for k, v in REGION_LABELS.items()],
                "defaults": profile_form.default_form()}

    @app.get("/api/profiles/{profile_id}")
    async def read_profile(profile_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        p = pf.find(store, profile_id)
        if p is None:
            return missing()
        return {**view(p), "form": profile_form.to_form(p["data"])}

    @app.post("/api/profiles")
    async def create_profile(body: CreateIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            if body.form is not None:
                data = profile_form.from_form(body.form)
            else:
                conn = manager.get(body.fromAccount) if body.fromAccount is not None else None
                if conn is None:
                    return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
                data = pf.capture(conn, store)
            p = pf.add(store, body.name, data)
        except pf.ProfileError as e:
            return err(e)
        except ValueError as e:
            return bad(e)
        return {"ok": True, "profile": view(p)}

    @app.put("/api/profiles/{profile_id}")
    async def edit_profile(profile_id: int, body: UpdateIn, request: Request,
                           tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            p = pf.update(store, profile_id, body.name, profile_form.from_form(body.form))
        except pf.ProfileError as e:
            return err(e)
        except ValueError as e:
            return bad(e)
        return {"ok": True, "profile": view(p)} if p else missing()

    @app.patch("/api/profiles/{profile_id}")
    async def rename_profile(profile_id: int, body: RenameIn, request: Request,
                             tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            ok = pf.rename(store, profile_id, body.name)
        except pf.ProfileError as e:
            return err(e)
        return {"ok": True} if ok else JSONResponse({"error": "perfil não encontrado"}, status_code=404)

    @app.delete("/api/profiles/{profile_id}")
    async def delete_profile(profile_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        return {"ok": True} if pf.delete(store, profile_id) else \
            JSONResponse({"error": "perfil não encontrado"}, status_code=404)

    @app.post("/api/accounts/{acc_id}/profile")
    async def apply_profile(acc_id: int, body: ApplyIn, request: Request,
                            tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            if body.profileId == 0:                      # "Nenhum"
                return await pf.disable(manager, store, acc_id)
            p = pf.find(store, body.profileId)
            if p is None:
                return JSONResponse({"error": "perfil não encontrado"}, status_code=404)
            return await pf.apply(manager, store, acc_id, p)
        except pf.ProfileError as e:
            return err(e)
