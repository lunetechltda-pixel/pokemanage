"""Pokémon Foco e proteção anti-wipe: escolher o Foco, o modo e ler o log de execução."""
from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from anti_wipe import MODES, pokemon_view as _view, team_of

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager
    from store import Store


class FocusIn(BaseModel):
    focusId: int | None = None
    mode: Literal["off", "revive", "center"]


def register_focus_routes(app: FastAPI, manager: "AccountManager", store: "Store", auth: "Auth") -> None:
    def not_found():
        return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)

    @app.get("/api/accounts/{acc_id}/focus")
    async def get_focus(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        conn = manager.get(acc_id)
        if conn is None:
            return not_found()
        raw = store.get_setting(f"focus_id:{acc_id}").strip()
        mode = store.get_setting(f"antiwipe_mode:{acc_id}").strip()
        aw = getattr(conn, "antiwipe", None)
        return {"focusId": int(raw) if raw.isdigit() else None, "mode": mode if mode in MODES else "off",
                "team": [_view(p) for p in team_of(conn.estado)],
                "log": list(aw.events) if aw else [], "state": aw.state if aw else "idle"}

    @app.put("/api/accounts/{acc_id}/focus")
    async def put_focus(acc_id: int, body: FocusIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        conn = manager.get(acc_id)
        if conn is None:
            return not_found()
        if body.focusId is None and body.mode != "off":
            return JSONResponse({"error": "Escolha o Pokémon Foco antes de ligar a proteção."}, status_code=400)
        if body.focusId is not None and not any(p.get("id") == body.focusId for p in team_of(conn.estado)):
            return JSONResponse({"error": "O Pokémon Foco precisa estar na equipe da conta."}, status_code=400)
        previous = store.get_setting(f"focus_id:{acc_id}").strip()
        new = "" if body.focusId is None else str(body.focusId)
        store.set_setting(f"focus_id:{acc_id}", new)
        store.set_setting(f"antiwipe_mode:{acc_id}", body.mode)
        # Escolha explícita do Pokémon principal (guarda do líder). Só trocar o modo, com o mesmo Foco, não conta:
        # o Foco pode ter vindo sozinho de um perfil e não é a escolha da pessoa.
        if body.focusId is None:
            store.set_setting(f"lead_id:{acc_id}", "")
        elif new != previous:
            store.set_setting(f"lead_id:{acc_id}", new)
        return {"ok": True}
