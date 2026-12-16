"""Histórico de itens de uma conta (aba Inventário > Histórico)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request

import holdings
from item_labels import item_name
from item_log import LABELS

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager
    from store import Store


def register_item_log_routes(app: FastAPI, manager: "AccountManager", store: "Store", auth: "Auth") -> None:
    @app.get("/api/item-holdings")
    async def item_holdings(request: Request, tok: str | None = Query(None, alias="token"),
                            item: int = holdings.BOSS_TOKEN_ID):
        """Total real de um item por conta: no inventário + anunciado no Market, e quanto está guardado."""
        if (r := auth.guard(request, tok)):
            return r
        rows = []
        for c in manager.connections():
            rows.append({"id": c.acc.index, "nick": c.acc.nick, "online": bool(c.can_send), **holdings.holding(c, item)})
        totals = {k: sum(r[k] for r in rows) for k in ("inventory", "listed", "total", "guarded")}
        return {"item": {"id": item, "name": item_name(item)}, "accounts": rows, "totals": totals}

    @app.get("/api/item-log")
    async def item_log(request: Request, tok: str | None = Query(None, alias="token"),
                       account: str = "all", limit: int = 300, item: int | None = None):
        """As últimas linhas do histórico: de uma conta (`account` = id) ou de todas (`all`)."""
        if (r := auth.guard(request, tok)):
            return r
        acc_id = int(account) if account.isdigit() else None
        rows = store.item_log(acc_id, limit, item)
        nicks = {c.acc.index: c.acc.nick for c in manager.connections()}
        return {"labels": LABELS,
                "entries": [{**r, "nick": nicks.get(r["accountId"], f"conta {r['accountId']}")} for r in rows]}
