"""API das rotas de evolução e da opção "voltar à hunt ao morrer/resetar" (por conta)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager
    from store import Store


class RouteStepIn(BaseModel):
    level: int
    slug: str


class RouteIn(BaseModel):
    enabled: bool
    steps: list[RouteStepIn]


class CopyIn(BaseModel):
    targets: list[int]


class FlagIn(BaseModel):
    on: bool


def _check_steps(steps: list[RouteStepIn], hunt_slugs: set[str]) -> str | None:
    """Mensagem de erro (pt-BR) ou None se a rota é válida."""
    last = 0
    for st in steps:
        if st.level < 1:
            return "O nível de cada degrau precisa ser 1 ou mais."
        if st.level <= last:
            return "Os níveis precisam ser crescentes (sem repetir)."
        if st.slug not in hunt_slugs:
            return f"Hunt desconhecida para esta conta: {st.slug}."
        last = st.level
    return None


def register_route_routes(app: FastAPI, manager: "AccountManager", store: "Store", auth: "Auth") -> None:
    def guard(request: Request, tok: str | None):
        return auth.guard(request, tok)

    def slugs_of(conn) -> set[str]:
        return {h["slug"] for h in conn.hunts if isinstance(h, dict) and h.get("slug")}

    def not_found():
        return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)

    @app.get("/api/accounts/{acc_id}/route")
    async def get_route(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        conn = manager.get(acc_id)
        if conn is None:
            return not_found()
        pk = conn.hunt.active_pokemon()
        lv = pk.get("level") if pk else None
        enabled = store.get_flag(f"route_enabled:{acc_id}")
        status = conn.route.status() if conn.route is not None else {"enabled": enabled, "next": None, "blocked": None}
        return {
            "enabled": enabled,
            "returnToHunt": store.get_flag(f"return_to_hunt:{acc_id}"),
            "steps": [{"id": s["id"], "level": s["level"], "slug": s["slug"], "done": s["done"]}
                      for s in store.list_route(acc_id)],
            "status": status,
            "pokemonLevel": int(lv) if isinstance(lv, (int, float)) else None,
        }

    @app.put("/api/accounts/{acc_id}/route")
    async def put_route(acc_id: int, body: RouteIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        conn = manager.get(acc_id)
        if conn is None:
            return not_found()
        if (err := _check_steps(body.steps, slugs_of(conn))):
            return JSONResponse({"error": err}, status_code=400)
        store.set_route(acc_id, [{"level": s.level, "slug": s.slug} for s in body.steps])
        store.set_flag(f"route_enabled:{acc_id}", body.enabled)
        if conn.route is not None:
            conn.route.reset()
        return {"ok": True}

    @app.put("/api/accounts/{acc_id}/return-to-hunt")
    async def put_return_to_hunt(acc_id: int, body: FlagIn, request: Request,
                                 tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        if manager.get(acc_id) is None:
            return not_found()
        store.set_flag(f"return_to_hunt:{acc_id}", body.on)
        return {"ok": True, "on": body.on}

    @app.post("/api/accounts/{acc_id}/route/copy")
    async def copy_route(acc_id: int, body: CopyIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := guard(request, tok)):
            return r
        if manager.get(acc_id) is None:
            return not_found()
        steps = [{"level": s["level"], "slug": s["slug"]} for s in store.list_route(acc_id)]
        targets = [t for t in dict.fromkeys(body.targets) if t != acc_id]
        conns = []
        for t in targets:
            c = manager.get(t)
            if c is None:
                return not_found()
            missing = [s["slug"] for s in steps if s["slug"] not in slugs_of(c)]
            if missing:
                return JSONResponse({"error": f"A conta {c.acc.nick} não tem a hunt {missing[0]}."}, status_code=400)
            conns.append((t, c))
        for t, c in conns:
            store.set_route(t, steps)
            if c.route is not None:
                c.route.reset()
        return {"ok": True, "copied": len(conns)}
