"""Compra automática no Market: os anúncios mais baratos de um item, só em ouro e até um teto por unidade.
Usada pela Torre (Boss Token que falta) e pela auto-evolução (pedra que falta). Gemas nunca são gastas."""
from __future__ import annotations

from typing import TYPE_CHECKING

from market_service import pick_candidates

if TYPE_CHECKING:
    from connection import AccountConnection


async def buy_cheapest(conn: "AccountConnection", item_id: int, qty: int, max_price: int) -> list[tuple[int, int]]:
    """Tenta comprar `qty` unidades. Devolve [(quantidade, preço por unidade)] do que o jogo confirmou."""
    market = conn.market
    listings = (await market.item(item_id, "gold")).get("linhas") or []
    server_now = getattr(market, "server_now_ms", lambda: None)()
    gold = int(conn.estado.get("gold") or 0)
    bought: list[tuple[int, int]] = []
    missing = qty
    for a in pick_candidates(listings, max_price, getattr(conn.acc, "nick", ""), {}):
        if missing < 1:
            break
        if server_now is not None and int(a.get("compravelEm") or 0) > server_now:
            continue                       # ainda na espera de compra do jogo
        price = int(a["preco"])
        n = min(missing, int(a.get("qtd") or 1), gold // price)
        if n < 1:
            continue
        if (await market.comprar(int(a["id"]), n, price, "gold")).get("status") == "comprado":
            bought.append((n, price))
            missing -= n
            gold -= n * price
    return bought
