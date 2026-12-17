"""Aba Venda Automática: catálogo de itens com preço do Market e os perfis de venda."""
from __future__ import annotations

import logging
import time
from types import SimpleNamespace
from typing import TYPE_CHECKING

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import market_stats
import sale_profiles as sp
from drop_table import STONE_BY_TYPE
from game_data import ITEM_NAMES, item_meta
from session_stats import TRACKED
from marketsell_api import RuleIn

if TYPE_CHECKING:
    from auth import Auth
    from manager import AccountManager
    from store import Store

log = logging.getLogger("sales")

PRICES_TTL_S = 5 * 60
LIVE_TTL_S = 60          # menor anúncio e "o que estou vendendo": a lista se atualiza sozinha
CATEGORIES = [{"id": "stones", "label": "Pedras elementais"}, {"id": "tokens", "label": "Boss Tokens"},
              {"id": "fragments", "label": "Fragmentos"}, {"id": "rare", "label": "Itens raros"},
              {"id": "other", "label": "Outros itens"}]
_FRAGMENT_WORDS = ("fragment", "piece", "shard")
# Itens principais (os drops que o Dashboard acompanha). Os 70xxx são do servidor: aparecem mesmo sem conta online.
_SERVER_NAMES = {70011: "Fragmento de Chave", 70012: "Fragmento de Shiny Stone", 70014: "Fragmento de Mega Stone",
                 70015: "Fragmento de Mega Shiny Stone"}
_CORE_IDS = frozenset({70000, 40530, 59194, *_SERVER_NAMES})
_CORE_WORDS = (("boss", "token"), ("fragmento de chave",), ("shiny stone",), ("ovo shiny",), ("osso", "santu"),
               ("osso", "sacrif"), ("mega", "stone"), ("aoe tm disk piece",), ("fragmento de z-move",))
_EVOLUTION_STONES = frozenset(STONE_BY_TYPE.values()) | {"Moon Stone"}


class SaleProfileIn(BaseModel):
    name: str
    rules: list[RuleIn]


class SaleApplyIn(BaseModel):
    profileId: int


class SaleSwitchIn(BaseModel):
    on: bool


# Os itens que o Dashboard acompanha (contadores da sessão): Boss Token e os fragmentos de Chave, Shiny Stone e Bicicleta.
_DASHBOARD_IDS = frozenset(i for ids in TRACKED.values() for i in ids)


def is_core(row: dict) -> bool:
    """Item do jogo que sempre vale mostrar (os drops raros), mesmo sem conta que tenha ou preço do Market."""
    low = row["name"].casefold()
    return row["id"] in _CORE_IDS or any(all(w in low for w in words) for words in _CORE_WORDS)


def groups_of(row: dict) -> list[str]:
    """As abas da lista em que o item aparece. Um item pode estar em mais de uma (o Boss Token do Dashboard também
    é Boss Token); "Itens no Mercado" é acrescentado depois, quando se sabe o que está à venda lá."""
    low = row["name"].casefold()
    out = []
    if row["id"] in _DASHBOARD_IDS:
        out.append("dashboard")
    if row["name"] in _EVOLUTION_STONES or (row["category"] == "stones" and low.endswith(" stone")):
        out.append("stones")
    if "token" in low:
        out.append("tokens")
    if any(w in low for w in _FRAGMENT_WORDS) or "fragmento" in low:
        out.append("fragments")
    return out or ["other"]


def is_real(item: dict, *, server: set, market: set, keep: set) -> bool:
    """Item que ainda existe no jogo. O loot antigo (asas, rabos, dentes...) não cai mais de nenhum Pokémon: só
    aparece para quem ainda tem sobra guardada, ou se já está num perfil (para dar para desligar)."""
    if is_core(item) or item["stock"] > 0 or item["id"] in keep or item["name"] in _EVOLUTION_STONES:
        return True
    if item["id"] not in server and item_meta(item["id"])[0] == "loot":
        return False
    return item["id"] in server or item["id"] in market


def category_of(row: dict) -> str:
    name = row["name"].lower()
    if row["category"] == "stone":
        return "stones"
    if "token" in name:
        return "tokens"
    if any(w in name for w in _FRAGMENT_WORDS):
        return "fragments"
    return "rare" if row["rare"] else "other"


def catalog_items(conns: list) -> list[dict]:
    """Todos os itens conhecidos (os do jogo e os só do servidor), com o total guardado nas contas."""
    from telemetry import item_rows             # tarde: telemetry registra estas rotas

    stock: dict[str, int] = {str(i): 0 for i in ITEM_NAMES}
    ours: dict[int, dict] = {}
    for c in conns:
        ours.update(c.itens_nossos)
        for key, qty in (c.estado.get("items") or {}).items():
            stock[str(key)] = stock.get(str(key), 0) + int(qty or 0)
    for iid in (*ours, *_SERVER_NAMES):
        stock.setdefault(str(iid), 0)
    named = {**{i: {"name": n, "category": "special", "rare": True} for i, n in _SERVER_NAMES.items()}, **ours}
    rows = item_rows(SimpleNamespace(estado={"items": stock}, itens_nossos=named))
    out = [{"id": r["id"], "name": r["name"], "icon": r["icon"], "stock": r["qty"], "category": category_of(r)}
           for r in rows]
    for item in out:
        item["groups"] = groups_of(item)
    out.sort(key=lambda r: r["name"].lower())
    return out


def register_sales_routes(app: FastAPI, manager: "AccountManager", store: "Store", auth: "Auth") -> None:
    cache: dict = {"at": float("-inf"), "medias": {}}
    live: dict = {"at": float("-inf"), "floor": {}, "listed": {}, "by": {}}
    period: dict = {"at": float("-inf"), "tables": {}}

    def err(e: sp.SaleError) -> JSONResponse:
        return JSONResponse({"error": str(e)}, status_code=e.status)

    def view(p: dict) -> dict:
        return {"id": p["id"], "name": p["name"], "rules": p["rules"], "enabled": sp.enabled(p)}

    async def averages() -> dict:
        """Médias de venda do Market, pedidas por uma conta online. {} quando nenhuma conseguiu."""
        if cache["medias"] and time.monotonic() - cache["at"] < PRICES_TTL_S:
            return cache["medias"]
        for conn in manager.connections():
            if not conn.can_send:
                continue
            try:
                medias = (await conn.market.medias()).get("medias") or {}
            except Exception as e:  # noqa: BLE001 - tenta pela próxima conta
                log.warning("[acc%s] sem preços do Market (%s)", conn.acc.index, type(e).__name__)
                continue
            if medias:
                cache.update(at=time.monotonic(), medias=medias)
                return medias
        return cache["medias"]

    async def live_market() -> tuple[dict, dict, dict]:
        """(menor anúncio por item, unidades anunciadas pelas minhas contas, as mesmas por conta). Falha de uma conta
        não derruba a lista."""
        if time.monotonic() - live["at"] < LIVE_TTL_S:
            return live["floor"], live["listed"], live["by"]
        floor: dict = {}
        listed: dict[int, int] = {}
        by: dict[int, dict[int, int]] = {}
        for conn in manager.connections():
            if not conn.can_send:
                continue
            try:
                if not floor:
                    floor = (await conn.market.itens()).get("resumo") or {}
                for line in (await conn.market.meus()).get("linhas") or []:
                    if line.get("tipo") != "pokemon" and isinstance(line.get("itemId"), int):
                        qty = int(line.get("qtd") or 0)
                        listed[line["itemId"]] = listed.get(line["itemId"], 0) + qty
                        mine = by.setdefault(line["itemId"], {})
                        mine[conn.acc.index] = mine.get(conn.acc.index, 0) + qty
            except Exception as e:  # noqa: BLE001 - mostra o que deu para juntar
                log.warning("[acc%s] sem os anúncios do Market (%s)", conn.acc.index, type(e).__name__)
        live.update(at=time.monotonic(), floor=floor or live["floor"], listed=listed, by=by)
        return live["floor"], live["listed"], live["by"]

    def period_tables() -> dict:
        """{moeda: {período: {nome em minúsculas: média confiável}}}, das vendas guardadas do servidor."""
        if time.monotonic() - period["at"] >= LIVE_TTL_S:
            period.update(at=time.monotonic(), tables={m: market_stats.robust_table(store, m) for m in ("gold", "orb")})
        return period["tables"]

    @app.get("/api/sales/catalog")
    async def catalog(request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        medias = await averages()

        def avg(item_id: int, currency: str) -> int | None:
            value = ((medias.get(str(item_id)) or {}).get(currency) or {}).get("media")
            return round(value) if isinstance(value, (int, float)) and value > 0 else None

        floor, listed, by_account = await live_market()

        def cheapest(item_id: int, key: str) -> int | None:
            value = (floor.get(str(item_id)) or {}).get(key)
            return int(value) if isinstance(value, (int, float)) and value > 0 else None

        conns = manager.connections()
        server = {iid for c in conns for iid in c.itens_nossos}
        market = {int(k) for k in (*medias, *floor) if str(k).isdigit()} | set(listed)
        keep = {r["itemId"] for p in sp.load(store) for r in p["rules"]}
        tables = period_tables()

        def by_period(name: str) -> dict:
            """A média confiável de cada período, por moeda (None quando houve poucas vendas)."""
            def one(moeda: str, key: str) -> int | None:
                got = tables[moeda][key].get(name.casefold())
                return round(got["avg"]) if got else None
            return {key: {"gold": one("gold", key), "orb": one("orb", key)} for key in market_stats.REFERENCE_PERIODS}

        def holders(item_id: int) -> list[dict]:
            """O que cada conta tem na mochila e anunciado: a reserva da regra vale POR CONTA, não pela soma."""
            out = []
            for c in conns:
                have = int(((c.estado.get("items") or {}).get(str(item_id)) or 0) or 0)
                on_sale = int((by_account.get(item_id) or {}).get(c.acc.index, 0))
                if have > 0 or on_sale > 0:
                    out.append({"id": c.acc.index, "nick": str(getattr(c.acc, "nick", "") or f"Conta {c.acc.index}"),
                                "stock": have, "listed": on_sale})
            return out

        items = [{**i, "gold": avg(i["id"], "gold"), "orb": avg(i["id"], "orb"), "minGold": cheapest(i["id"], "minGold"),
                  "minOrb": cheapest(i["id"], "minOrb"), "listed": listed.get(i["id"], 0), "avgs": by_period(i["name"]),
                  "accounts": holders(i["id"])}
                 for i in catalog_items(conns) if is_real(i, server=server, market=market, keep=keep)]
        for i in items:                              # "Itens no Mercado": o que tem preço ou anúncio lá, não o que só existe no jogo
            if i["gold"] or i["orb"] or i["minGold"] or i["minOrb"] or i["listed"]:
                i["groups"] = [*i["groups"], "market"]
        return {"categories": CATEGORIES, "items": items, "pricesOk": bool(medias)}

    @app.get("/api/sales/profiles")
    async def list_profiles(request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        return {"profiles": [view(p) for p in sp.load(store)], "active": sp.active_map(store),
                "custom": sp.custom_accounts(store)}

    @app.post("/api/sales/profiles")
    async def create_profile(body: SaleProfileIn, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            p = sp.add(store, body.name, [x.model_dump() for x in body.rules])
        except sp.SaleError as e:
            return err(e)
        return {"ok": True, "profile": view(p)}

    @app.put("/api/sales/profiles/{profile_id}")
    async def edit_profile(profile_id: int, body: SaleProfileIn, request: Request,
                           tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            p = sp.update(store, profile_id, body.name, [x.model_dump() for x in body.rules])
        except sp.SaleError as e:
            return err(e)
        return {"ok": True, "profile": view(p)}

    @app.post("/api/sales/profiles/{profile_id}/enabled")
    async def switch_profile(profile_id: int, body: SaleSwitchIn, request: Request,
                             tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            p = sp.set_enabled(store, profile_id, body.on)
        except sp.SaleError as e:
            return err(e)
        return {"ok": True, "profile": view(p)}

    @app.delete("/api/sales/profiles/{profile_id}")
    async def delete_profile(profile_id: int, request: Request, tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            sp.delete(store, profile_id)
        except sp.SaleError as e:
            return err(e)
        return {"ok": True}

    @app.post("/api/accounts/{acc_id}/sale-profile")
    async def apply_profile(acc_id: int, body: SaleApplyIn, request: Request,
                            tok: str | None = Query(None, alias="token")):
        if (r := auth.guard(request, tok)):
            return r
        try:
            sp.apply(store, acc_id, body.profileId)
        except sp.SaleError as e:
            return err(e)
        return {"ok": True}
