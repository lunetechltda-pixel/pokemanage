"""Quanto de um item a conta tem de verdade: no inventário + anunciado no Market, e quanto disso está guardado.

Por que existe: o inventário do jogo NÃO inclui o que está anunciado (o item sai da mochila ao anunciar), então o
número da mochila sozinho parece "sumir" com o que foi à loja. O total real é
    total = quantidade no inventário + quantidade atualmente anunciada.

"Guardado" é o que a automação foi mandada a não vender nem gastar, e fica na mochila:
  - regra de venda do item (`reserve`, em Mercado & Vendas);
  - Boss Token: o que o perfil de Atividades manda guardar para o Boss (`keepTokens`) e o token do Raid.
Vale o MAIOR dos dois (os dois protegem as mesmas unidades), nunca mais do que há na mochila.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from connection import AccountConnection

log = logging.getLogger("holdings")

BOSS_TOKEN_ID = 70000


def inventory_qty(conn: "AccountConnection", item_id: int) -> int:
    items = conn.estado.get("items") or {}
    try:
        return max(0, int(items.get(str(item_id), items.get(item_id, 0)) or 0))
    except (TypeError, ValueError):
        return 0


def sell_reserve(conn: "AccountConnection", item_id: int) -> int:
    """A reserva da regra de venda automática deste item (0 se não há regra)."""
    sell = getattr(conn, "autosell", None)
    if sell is None:
        return 0
    try:
        for r in sell.config().get("rules") or []:
            if r.get("itemId") == item_id:
                return max(0, int(r.get("reserve") or 0))
    except Exception:  # noqa: BLE001 - leitura de configuração nunca derruba a tela
        log.exception("[%s] não consegui ler a reserva da venda", conn.acc.name)
    return 0


def activity_keep(conn: "AccountConnection", item_id: int) -> int:
    """Quanto o perfil de Atividades manda guardar deste item (só o Boss Token tem isso) e o token do Raid."""
    acts = getattr(conn, "activities", None)
    if acts is None or item_id != BOSS_TOKEN_ID:
        return 0
    try:
        return max(0, int(acts.keep_for(item_id)))
    except Exception:  # noqa: BLE001
        log.exception("[%s] não consegui ler o que guardar para o Boss", conn.acc.name)
        return 0


def _reason(conn: "AccountConnection", item_id: int) -> str:
    """Por que o que sobra acima do guardado ainda está na mochila (para a tela e para o bot.log)."""
    sell = getattr(conn, "autosell", None)
    if sell is None:
        return "a venda automática não está ativa nesta conta"
    cfg = sell.config()
    if not any(r.get("itemId") == item_id for r in cfg.get("rules") or []):
        return "esta conta não tem regra de venda para este item, então o bot não anuncia"
    if not cfg.get("on"):
        return "a venda automática desta conta está desligada"
    if not conn.can_send:
        return "a conta está offline"
    return sell.reasons.get(item_id) or "ainda não chegou a vez dele: o bot confere a cada 5 minutos"


def holding(conn: "AccountConnection", item_id: int) -> dict:
    """O retrato de um item numa conta. `listedKnown` é falso enquanto o Market ainda não foi consultado."""
    inv = inventory_qty(conn, item_id)
    market = getattr(conn, "market", None)
    listed = market.listed_qty(item_id) if market is not None else None
    sale, keep = sell_reserve(conn, item_id), activity_keep(conn, item_id)
    required = max(sale, keep)
    guarded = min(inv, required)
    surplus = max(0, inv - required)
    return {
        "surplus": surplus,
        "reason": _reason(conn, item_id) if surplus else None,
        "itemId": item_id,
        "inventory": inv,
        "listed": listed or 0,
        "listedKnown": listed is not None,
        "total": inv + (listed or 0),
        "guarded": guarded,
        "saleReserve": sale,
        "activityKeep": keep,
    }


def describe(nick: str, h: dict, name: str) -> str:
    """A linha de log/diagnóstico: onde estão as unidades e quanto está guardado."""
    listed = f"{h['listed']} anunciados" if h["listedKnown"] else "anunciados ainda não consultados"
    extra = f"; sobram {h['surplus']} acima do guardado ({h['reason']})" if h.get("surplus") else ""
    return (f"[{nick}] {name}: total {h['total']} = {h['inventory']} no inventário + {listed}; "
            f"guardados {h['guarded']} (reserva da venda {h['saleReserve']}, Boss/Raid {h['activityKeep']}){extra}")


def log_if_changed(conn: "AccountConnection", item_id: int, name: str) -> dict:
    """Escreve no log (bot.log) a linha do item só quando algum número mudou: é o rastro para entender a contagem."""
    h = holding(conn, item_id)
    key = (h["inventory"], h["listed"], h["listedKnown"], h["guarded"], h["saleReserve"], h["activityKeep"], h["surplus"])
    seen = conn.__dict__.setdefault("_holdings_logged", {})
    if seen.get(item_id) != key:
        seen[item_id] = key
        log.info(describe(conn.acc.name, h, name))
    return h
