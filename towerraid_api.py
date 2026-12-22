"""Raid e Torre automáticos: ler o estado/log e ajustar as regras de uma conta."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager


class TowerRaidIn(BaseModel):
    raid: bool | None = None       # o que não vem fica como estava (dá para mandar só `smart` ou só `targets`)
    tower: bool | None = None
    target: int | None = None
    hour: int | None = None
    keepRaidToken: bool = True
    minute: int = 0
    jitter: int = 20
    onShortage: str = "skip"
    maxTokenPrice: int = 0
    choices: dict[str, list[str]] | None = None
    smart: bool = False
    targets: dict[str, int] | None = None
    boss: dict | None = None
    strategy: str | None = None             # "dano" | "defesa": o lado dos andares sem escolha própria
    floors: dict[str, str] | None = None    # {"3": "defesa"}
    bossBlocks: dict[str, dict] | None = None


# O que "Aplicar em todas as contas" leva para outra conta. Ficam de fora os alvos (são ids de Pokémon da conta) e o
# Raid, que não é a Torre.
_SCHEDULE = ("tower", "target", "hour", "minute", "jitter")
_COPIED = (*_SCHEDULE, "keepRaidToken", "onShortage", "maxTokenPrice", "choices", "smart", "strategy", "floors",
           "bossBlocks")


class CopyIn(BaseModel):
    model_config = {"populate_by_name": True}

    source: int = Field(alias="from")


def register_towerraid_routes(app: FastAPI, manager: "AccountManager", auth: "Auth") -> None:
    def tr_of(acc_id: int):
        conn = manager.get(acc_id)
        return getattr(conn, "towerraid", None) if conn is not None else None

    @app.get("/api/accounts/{acc_id}/tower-raid")
    async def get_tr(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        tr = tr_of(acc_id)
        if tr is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        return tr.card()

    @app.put("/api/accounts/{acc_id}/tower-raid")
    async def put_tr(acc_id: int, body: TowerRaidIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        tr = tr_of(acc_id)
        if tr is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        changes = body.model_dump(exclude_unset=True)
        topcatch = getattr(manager.get(acc_id), "topcatch", None)
        if topcatch is not None and changes.keys() & {"tower", "target", "hour", "minute", "jitter"}:
            from top_catch import conflict

            if (text := conflict(topcatch.config(), {**tr.config(), **changes})):
                return JSONResponse({"error": text}, status_code=400)
        try:
            tr.configure(**changes)      # o que não veio fica como estava
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        return {"ok": True, **tr.card()}

    @app.post("/api/accounts/{acc_id}/tower-raid/copy")
    async def copy_tr(acc_id: int, body: CopyIn, request: Request, tok: str | None = Query(None, alias="token")):
        """Repete nesta conta a Torre inteira da conta `from`."""
        if (r := auth.guard(request, tok)):
            return r
        tr, source = tr_of(acc_id), tr_of(body.source)
        if tr is None or source is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        cfg = source.config()
        changes = {k: cfg[k] for k in _COPIED}
        topcatch = getattr(manager.get(acc_id), "topcatch", None)
        clash = None
        if topcatch is not None:
            from top_catch import conflict

            clash = conflict(topcatch.config(), {**tr.config(), **changes})
        if clash:                       # o resto vale; o horário desta conta não muda para não bater
            changes = {k: v for k, v in changes.items() if k not in _SCHEDULE}
        tr._remember(source.seen_options())      # uma opção que só a outra conta já viu continua válida aqui
        try:
            tr.configure(**changes)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        if clash:
            return JSONResponse({"error": f"copiei o resto, mas o horário, o andar e o liga/desliga ficaram como "
                                          f"estavam. {clash}"}, status_code=409)
        return {"ok": True, **tr.card()}

    @app.get("/api/top-catch/species")
    async def top_catch_species(request: Request, tok: str | None = Query(None, alias="token")):
        """As espécies capturáveis nas hunts das contas online, para marcar no Top Catch sem digitar nomes."""
        if (r := auth.guard(request, tok)):
            return r
        from top_catch import capturable

        return {"species": capturable(manager.connections())}

    @app.put("/api/accounts/{acc_id}/top-catch")
    async def put_top_catch(acc_id: int, body: dict, request: Request, tok: str | None = Query(None, alias="token")):
        """O Top Catch desta conta (aba Atividades). O que não vem fica como estava."""
        if (r := auth.guard(request, tok)):
            return r
        from top_catch import DEFAULTS

        tc = getattr(manager.get(acc_id), "topcatch", None)
        if tc is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        try:
            tc.configure(**{k: v for k, v in body.items() if k in DEFAULTS})
        except (ValueError, TypeError) as e:
            return JSONResponse({"error": str(e) or "Valor inválido no Top Catch."}, status_code=400)
        return tc.card()

    @app.get("/api/accounts/{acc_id}/top-catch")
    async def get_top_catch(acc_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        conn = manager.get(acc_id)
        tc = getattr(conn, "topcatch", None) if conn is not None else None
        if tc is None:
            return JSONResponse({"error": "conta não encontrada ou desligada"}, status_code=404)
        return tc.card()
