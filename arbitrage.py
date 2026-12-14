"""Arbitragem ouro → Gema: compra no Market, em ouro, o que se revende por Gemas.

O ranking compara, item a item, o menor preço em ouro com o menor preço em Gemas e mostra quanto ouro custa cada
Gema (`preço em ouro ÷ preço em Gemas`): quanto menor, mais barato sai a Gema por esse caminho.

O bot é opcional e nasce DESLIGADO. As travas são todas do usuário:
  items          só estes itens podem ser comprados
  maxCostPerGem  teto de ouro por Gema: nunca compra acima dele (o preço de revenda entra na conta)
  reserveGold    ouro que fica intocado em cada conta
  accounts       só estas contas compram e revendem
  resell         mode "floor_pct" (X% do menor preço em Gemas agora) ou "fixed" (preço fixo em Gemas)
  maxQty         unidades por compra
Gemas NUNCA são gastas: a compra é só em ouro. Config em `settings`: `arbitrage` (JSON).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

from game_data import item_name
from item_labels import is_retired
from market_buy import buy_cheapest
from market_sell import GUARD_RATIO, MAX_LISTINGS, reference_price

if TYPE_CHECKING:
    from manager import AccountManager
    from market_service import MarketService
    from store import Store

log = logging.getLogger("arbitrage")

KEY = "arbitrage"
RESELL_MODES = ("floor_pct", "fixed")
MAX_ITEMS = 40
MAX_ACCOUNTS = 8
MAX_QTY = 1000
CHECK_S = 60.0
FACADE = 0.1          # preço abaixo de 10% da média não é oferta (anúncio de fachada), como no resto do painel
DEFAULT_CAP = 5_500_000


def _price(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and v > 0 else None


def rank(items: list[dict]) -> list[dict]:
    """Itens com preço em ouro E em Gemas, do que sai mais barato por Gema ao mais caro."""
    rows = []
    for it in items or []:
        gold, orb = _price(it.get("minGold")), _price(it.get("minOrb"))
        if gold is None or orb is None or is_retired(it.get("name")):
            continue                                   # sem os dois preços, ou item que o jogo não negocia mais
        avg_gold, avg_orb = _price(it.get("avgGold")), _price(it.get("avgOrb"))
        if (avg_gold and gold < avg_gold * FACADE) or (avg_orb and orb < avg_orb * FACADE):
            continue                                   # anúncio de fachada, não vale como preço
        rows.append({"id": it["id"], "name": it.get("name") or item_name(it["id"]), "icon": it.get("icon"),
                     "category": it.get("category"), "ads": it.get("ads", 0), "units": it.get("units", 0),
                     "minGold": int(gold), "minOrb": int(orb), "avgGold": avg_gold, "avgOrb": avg_orb,
                     "costPerGem": gold / orb,
                     "avgCostPerGem": (avg_gold / avg_orb) if avg_gold and avg_orb else None})
    rows.sort(key=lambda r: (r["costPerGem"], r["id"]))
    return rows


def _int(raw, what: str, low: int, high: int, default: int | None = None) -> int:
    if raw is None and default is not None:
        return default
    try:
        n = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"{what}: digite um número.") from None
    if not low <= n <= high:
        raise ValueError(f"{what}: use um valor de {low} a {high}.")
    return n


def normalize_config(raw: dict | None) -> dict:
    """Valida a configuração. Desligada, pode ficar incompleta; ligada, precisa estar segura."""
    raw = raw if isinstance(raw, dict) else {}
    on = bool(raw.get("on"))
    items = list(dict.fromkeys(int(i) for i in raw.get("items") or [] if str(i).lstrip("-").isdigit()))
    accounts = list(dict.fromkeys(int(i) for i in raw.get("accounts") or [] if str(i).lstrip("-").isdigit()))
    if len(items) > MAX_ITEMS:
        raise ValueError(f"No máximo {MAX_ITEMS} itens.")
    if len(accounts) > MAX_ACCOUNTS:
        raise ValueError(f"No máximo {MAX_ACCOUNTS} contas.")
    cap = _int(raw.get("maxCostPerGem"), "O teto de custo por Gema", 0 if not on else 1, 10**12, DEFAULT_CAP)
    reserve = _int(raw.get("reserveGold"), "A reserva de ouro", 0, 10**13, 0)
    resell = raw.get("resell") if isinstance(raw.get("resell"), dict) else {}
    mode = resell.get("mode", "floor_pct")
    if mode not in RESELL_MODES:
        raise ValueError("Regra de revenda inválida.")
    value = _int(resell.get("value"), "Regra de revenda", 1, 200 if mode == "floor_pct" else 10**9, 100 if mode == "floor_pct" else 1)
    qty = _int(raw.get("maxQty"), "A quantidade por compra", 1, MAX_QTY, 10)
    if on:
        if not items:
            raise ValueError("Escolha ao menos um item para o bot comprar.")
        if not accounts:
            raise ValueError("Escolha ao menos uma conta para o bot usar.")
        if cap < 1:
            raise ValueError("O teto de custo por Gema precisa ser maior que zero.")
    return {"on": on, "items": items, "accounts": accounts, "maxCostPerGem": cap, "reserveGold": reserve,
            "resell": {"mode": mode, "value": value}, "maxQty": qty}


def resell_price(cfg: dict, floor: float | None) -> int | None:
    """Preço de revenda por unidade, em Gemas, ou None se não dá para decidir (sem referência)."""
    r = cfg["resell"]
    if r["mode"] == "fixed":
        return int(r["value"])
    if not floor:
        return None
    return max(1, round(floor * r["value"] / 100))


def _stock(conn, iid: int) -> int:
    return int((conn.estado.get("items") or {}).get(str(iid), 0) or 0)


class ArbitrageBot:
    def __init__(self, manager: "AccountManager", svc: "MarketService", store: "Store", *,
                 clock: Callable[[], float] = time.time, pause_s: float = 3.0, settle_s: float = 12.0) -> None:
        self.manager, self.svc, self.store, self.clock = manager, svc, store, clock
        self.pause_s, self.settle_s = pause_s, settle_s
        self.events: deque[dict] = deque(maxlen=60)
        self._pending: dict[tuple[int, int], int] = {}      # (conta, item) -> comprado e ainda não anunciado
        self._quiet: dict[str, float] = {}                  # mensagem repetida: não enche o registro

    # ---------------------------------------------------------------- config
    def config(self) -> dict:
        try:
            return normalize_config(json.loads(self.store.get_setting(KEY) or "{}"))
        except ValueError:
            return normalize_config({})

    def configure(self, raw: dict) -> dict:
        cfg = normalize_config(raw)
        self.store.set_setting(KEY, json.dumps(cfg))
        self._log(f"Auto-Arbitragem {'ATIVA' if cfg['on'] else 'inativa'} "
                  f"({len(cfg['items'])} item(ns), {len(cfg['accounts'])} conta(s)).")
        return cfg

    def _log(self, text: str, *, once: bool = False) -> None:
        if once:
            if self._quiet.get(text, 0) > self.clock() - 600:
                return
            self._quiet[text] = self.clock()
        self.events.append({"ts": int(self.clock() * 1000), "text": text})

    def card_view(self) -> dict:
        """O que o painel mostra: a configuração e o registro do que o bot fez."""
        return {"config": self.config(), "log": list(self.events)[-25:]}

    # ---------------------------------------------------------------- uma rodada
    async def run_once(self) -> dict:
        totals = {"bought": 0, "listed": 0}
        cfg = self.config()
        if not cfg["on"] or not cfg["items"] or not cfg["accounts"]:
            return totals
        ov = await self.svc.overview()
        rows = [r for r in rank(ov.get("items") or []) if r["id"] in cfg["items"]]
        for acc_id in cfg["accounts"]:
            conn = self.manager.get(acc_id)
            if conn is None or not conn.can_send:
                continue
            try:
                await self._account(cfg, rows, conn, totals)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - uma conta com problema não para as outras
                self._log(f"{conn.acc.nick}: {e}", once=True)
                log.exception("[acc%s] arbitragem", acc_id)
        return totals

    async def _account(self, cfg: dict, rows: list[dict], conn, totals: dict) -> None:
        idx, nick = conn.acc.index, conn.acc.nick
        await self._list_pending(cfg, conn, totals)
        mine = (await conn.market.meus()).get("linhas") or []
        if len(mine) >= MAX_LISTINGS:
            self._log(f"{nick}: sem vaga para anúncios; não compro até algo vender.", once=True)
            return
        budget = int(conn.estado.get("gold") or 0) - cfg["reserveGold"]
        for row in rows:
            resell = resell_price(cfg, row["minOrb"])
            if not resell:
                continue
            cap = int(cfg["maxCostPerGem"] * resell)          # o mais caro (por unidade) que ainda respeita o teto
            if row["minGold"] > cap:
                continue
            qty = min(cfg["maxQty"], budget // cap if cap else 0)
            if qty < 1:
                self._log(f"{nick}: ouro acima da reserva insuficiente para {row['name']}.", once=True)
                continue
            bought = await buy_cheapest(conn, row["id"], qty, cap)
            n = sum(q for q, _ in bought)
            if n < 1:
                continue
            spent = sum(q * p for q, p in bought)
            totals["bought"] += n
            self._pending[(idx, row["id"])] = self._pending.get((idx, row["id"]), 0) + n
            self._log(f"{nick}: comprei {n}× {row['name']} por {spent:,} ouro "
                      f"({spent / n / resell:,.0f} ouro por Gema).".replace(",", "."))
            await self._list_pending(cfg, conn, totals)
            return                                            # uma compra por conta a cada rodada

    async def _list_pending(self, cfg: dict, conn, totals: dict) -> None:
        idx, nick = conn.acc.index, conn.acc.nick
        market = conn.market
        for (acc, iid), qty in list(self._pending.items()):
            if acc != idx:
                continue
            await self._wait_stock(conn, iid, qty)
            have = min(qty, _stock(conn, iid))
            if have < 1:
                continue                                      # o item ainda não chegou à mochila: tenta na próxima
            lines = (await market.item(iid, "orb")).get("linhas") or []
            me = str(getattr(conn.acc, "nick", "") or "").lower()
            others = [int(a["preco"]) for a in lines
                      if str(a.get("vendedor") or "").lower() != me and a.get("estado") in (None, "aberto")
                      and isinstance(a.get("preco"), (int, float))]
            lowest = min(others) if others else None
            price = resell_price(cfg, lowest)
            if not price:
                self._log(f"{nick}: sem preço de referência em Gemas para {item_name(iid)}; não anunciei.", once=True)
                continue
            medias = (await market.medias()).get("medias") or {}
            avg = ((medias.get(str(iid)) or {}).get("orb") or {}).get("media")
            ref = reference_price(lowest, avg if isinstance(avg, (int, float)) and avg > 0 else None)
            if ref is None or price < ref * GUARD_RATIO:                  # mesma trava da venda automática
                why = f"menos de 70% do mercado ({ref} Gemas)" if ref else "sem preço de mercado para conferir"
                self._log(f"ALERTA DE PREJUÍZO: {nick}: {item_name(iid)} a {price} Gemas é {why}. Não anunciei.",
                          once=True)
                continue
            await market._send({"t": "market.criar", "tipo": "item", "itemId": iid, "pokemonId": None, "casaId": None,
                                "bicicletaId": None, "qtd": have, "preco": price, "moeda": "orb", "dias": None,
                                "dm": False})
            totals["listed"] += have
            left = qty - have
            if left > 0:
                self._pending[(acc, iid)] = left
            else:
                del self._pending[(acc, iid)]
            self._log(f"{nick}: anunciei {have}× {item_name(iid)} a {price} Gemas cada.")
            await asyncio.sleep(self.pause_s)

    async def _wait_stock(self, conn, iid: int, need: int) -> None:
        end = self.clock() + self.settle_s
        while _stock(conn, iid) < need and self.clock() < end:
            await asyncio.sleep(min(0.05, self.settle_s))

    async def run_forever(self) -> None:
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - sem conta online / mercado fora: volta sozinho
                self._log(f"Rodada adiada: {e}", once=True)
            await asyncio.sleep(CHECK_S)
