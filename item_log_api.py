"""Histórico de itens de uma conta (aba Inventário > Histórico)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request

from item_log import LABELS

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager
    from store import Store


def register_item_log_routes(app: FastAPI, manager: "AccountManager", store: "Store", auth: "Auth") -> None:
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
