"""Log de execução em um lugar só: junta o que cada automação de cada conta registrou."""
from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager

SOURCES = (("huntmode", "Hunt automática"), ("towerraid", "Torre e Raid"), ("antiwipe", "Anti-wipe"),
           ("autoevo", "Auto-evolução"), ("autosell", "Venda no Market"), ("shop", "Loja"),
           ("pokedex", "Auto-Pokédex"), ("bestiary", "Bestiário"), ("activities", "Atividades"))


def _ms(ts) -> int:
    """O anti-wipe grava em segundos; os outros, em milissegundos."""
    return int(ts * 1000) if ts < 100_000_000_000 else int(ts)


def merged_events(conns, limit: int) -> list[dict]:
    out = []
    for conn in conns:
        for attr, label in SOURCES:
            for e in list(getattr(getattr(conn, attr, None), "events", None) or []):
                out.append({"ts": _ms(e["ts"]), "text": e["text"], "source": label,
                            "account": f"acc{conn.acc.index}", "nick": conn.acc.nick})
    out.sort(key=lambda e: e["ts"], reverse=True)
    return out[:limit]


def register_log_routes(app: FastAPI, manager: "AccountManager", auth: "Auth") -> None:
    @app.get("/api/logs")
    async def get_logs(request: Request, limit: int = Query(200, ge=1, le=500),
                       tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        return {"events": merged_events(manager.connections(), limit)}
