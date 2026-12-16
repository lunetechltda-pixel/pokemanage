"""Arbitragem sob demanda: compra em ouro, no Market, só o que está DISPONÍVEL e revende em ouro por mais.

Cada arbitragem é um item escolhido pela pessoa, com o período de referência do preço justo (24h, 3 dias ou
7 dias), "Comprar até" (X) e "Vender por" (Y). O painel mostra lado a lado o menor preço RETIDO (ordens presas na
espera de compra do jogo, `compravelEm` no futuro) e o menor DISPONÍVEL (pronto para comprar agora); o bot mira
só nos disponíveis. O lucro líquido desconta a taxa da loja na venda.

O bot é opcional e nasce DESLIGADO. As travas são todas do usuário:
  deals        só estes itens podem ser comprados, cada um com seu teto de compra e preço de venda
  feePct       taxa (%) que a loja cobra na venda; sem ela não há como saber o lucro, então não liga
  reserveGold  ouro que fica intocado em cada conta
  accounts     só estas contas compram e revendem
  maxQty       unidades por compra
Só liga se TODAS as arbitragens dão lucro líquido positivo depois da taxa. Gemas NUNCA são gastas: a compra é só
em ouro. A revenda tem a mesma trava de 70% do mercado da venda automática. Config em `settings`: `arbitrage`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import statistics
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

from game_data import item_name
from market_buy import buy_cheapest
from market_sell import GUARD_RATIO, MAX_LISTINGS, reference_price
from market_stats import REFERENCE_PERIODS, robust_average

if TYPE_CHECKING:
    from manager import AccountManager
    from market_service import MarketService
    from store import Store

log = logging.getLogger("arbitrage")

KEY = "arbitrage"
PERIODS = tuple(REFERENCE_PERIODS)
MAX_DEALS = 12
MAX_ACCOUNTS = 8
MAX_QTY = 1000
MAX_FEE = 50.0
CHECK_S = 60.0
FEE_TTL_S = 600.0


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


# ---------------------------------------------------------------- retidos x disponíveis
def split_listings(listings: list[dict], my_nick: str, server_now: float) -> dict:
    """O menor preço RETIDO (na espera de compra do jogo) e o menor DISPONÍVEL (comprável agora), com as
    unidades que há nesse preço. Não contam: anúncio meu, já vendido ou com comprador, e preço inválido."""
    me = (my_nick or "").lower()
    best: dict[str, dict | None] = {"available": None, "retained": None}
    for a in listings or []:
        try:
            price, qty = int(a["preco"]), int(a.get("qtd") or 1)
        except (KeyError, TypeError, ValueError):
            continue
        if price < 1 or a.get("estado") not in (None, "aberto") or a.get("comprador"):
            continue
        if str(a.get("vendedor") or "").lower() == me:
            continue
        kind = "retained" if int(a.get("compravelEm") or 0) > server_now else "available"
        cur = best[kind]
        if cur is None or price < cur["price"]:
            best[kind] = {"price": price, "qty": qty}
        elif price == cur["price"]:
            cur["qty"] += qty
    return best


def net_profit(buy: float, sell: float, fee_pct: float) -> dict:
    """Lucro por unidade ao comprar por `buy` e vender por `sell`, depois da taxa da loja sobre a venda."""
    fee = int(sell * fee_pct / 100 + 0.5)
    net = int(sell) - fee - int(buy)
    pct = round(net / buy * 100, 1) if buy else 0.0
    return {"fee": fee, "net": net, "pct": pct, "ok": net > 0}


def detect_fee(rows: list[dict]) -> float | None:
    """A taxa da loja (%), vista nas vendas da própria conta: 1 - líquido ÷ bruto. None sem vendas para olhar."""
    rates = []
    for r in rows or []:
        gross, net = _num((r or {}).get("bruto")), _num((r or {}).get("liquido"))
        if gross and gross > 0 and net is not None and 0 <= net <= gross:
            rates.append((1 - net / gross) * 100)
    return round(statistics.median(rates), 1) if rates else None


# ---------------------------------------------------------------- configuração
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


def _deal(raw: dict) -> dict:
    return {"itemId": _int(raw.get("itemId"), "Escolha o item da arbitragem", 1, 10**9),
            "period": raw.get("period") if raw.get("period") in PERIODS else _bad_period(),
            "buyUpTo": _int(raw.get("buyUpTo"), "Comprar até", 1, 10**13),
            "sellFor": _int(raw.get("sellFor"), "Vender por", 1, 10**13)}


def _bad_period():
    raise ValueError("Escolha o período de referência: 24 horas, 3 dias ou 7 dias.")


def normalize_config(raw: dict | None) -> dict:
    """Valida a configuração. Desligada, pode ficar incompleta; ligada, precisa estar segura."""
    raw = raw if isinstance(raw, dict) else {}
    on = bool(raw.get("on"))
    accounts = list(dict.fromkeys(int(i) for i in raw.get("accounts") or [] if str(i).lstrip("-").isdigit()))
    if len(accounts) > MAX_ACCOUNTS:
        raise ValueError(f"No máximo {MAX_ACCOUNTS} contas.")
    deals: list[dict] = []
    for d in raw.get("deals") or []:
        item = _deal(d if isinstance(d, dict) else {})
        if all(x["itemId"] != item["itemId"] for x in deals):          # um item, uma arbitragem
            deals.append(item)
    if len(deals) > MAX_DEALS:
        raise ValueError(f"No máximo {MAX_DEALS} arbitragens.")
    fee = _num(raw.get("feePct"))
    if fee is not None and not 0 <= fee <= MAX_FEE:
        raise ValueError(f"A taxa da loja deve ficar entre 0% e {MAX_FEE:.0f}%.")
    reserve = _int(raw.get("reserveGold"), "A reserva de ouro", 0, 10**13, 0)
    qty = _int(raw.get("maxQty"), "A quantidade por compra", 1, MAX_QTY, 10)
    if on:
        if not deals:
            raise ValueError("Adicione ao menos uma arbitragem para o bot trabalhar.")
        if not accounts:
            raise ValueError("Escolha ao menos uma conta para o bot usar.")
        if fee is None:
            raise ValueError("Informe a taxa da loja na venda: sem ela não dá para saber o lucro.")
        for d in deals:
            if not net_profit(d["buyUpTo"], d["sellFor"], fee)["ok"]:
                raise ValueError(f"{item_name(d['itemId'])}: sem lucro depois da taxa de {fee:g}%. "
                                 "Compre por menos ou venda por mais.")
    return {"on": on, "accounts": accounts, "reserveGold": reserve, "maxQty": qty,
            "feePct": fee, "deals": deals}


def _stock(conn, iid: int) -> int:
    return int((conn.estado.get("items") or {}).get(str(iid), 0) or 0)


def fmt(n: float) -> str:
    return f"{int(n):,}".replace(",", ".")


class ArbitrageBot:
    def __init__(self, manager: "AccountManager", svc: "MarketService | None", store: "Store", *,
                 clock: Callable[[], float] = time.time, pause_s: float = 3.0, settle_s: float = 12.0) -> None:
        self.manager, self.svc, self.store, self.clock = manager, svc, store, clock
        self.pause_s, self.settle_s = pause_s, settle_s
        self.events: deque[dict] = deque(maxlen=60)
        self._pending: dict[tuple[int, int], int] = {}      # (conta, item) -> comprado e ainda não anunciado
        self._quiet: dict[str, float] = {}                  # mensagem repetida: não enche o registro
        self._fee: tuple[float, float | None] = (float("-inf"), None)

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
                  f"({len(cfg['deals'])} arbitragem(ns), {len(cfg['accounts'])} conta(s)).")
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

    # ---------------------------------------------------------------- o que o painel consulta
    async def detected_fee(self) -> float | None:
        """A taxa da loja vista nas vendas de uma conta online (em cache por 10 min)."""
        if self.clock() - self._fee[0] < FEE_TTL_S:
            return self._fee[1]
        fee = None
        for conn in self.manager.connections():
            if not getattr(conn, "can_send", False):
                continue
            try:
                res = await asyncio.wait_for(conn.market.historico("vendas", 0, {}), 6)
            except Exception:  # noqa: BLE001 - sem histórico: o painel pede a taxa
                continue
            fee = detect_fee(res.get("linhas") or [])
            if fee is not None:
                break
        self._fee = (self.clock(), fee)
        return fee

    def period_average(self, item_id: int, period: str) -> dict | None:
        """Preço justo do período: média das vendas do servidor, sem as que fogem do padrão (ex.: a 2 de ouro)."""
        return robust_average(self.store, item_name(item_id), "gold", REFERENCE_PERIODS[period], int(self.clock() * 1000))

    # ---------------------------------------------------------------- uma rodada
    async def run_once(self) -> dict:
        totals = {"bought": 0, "listed": 0}
        cfg = self.config()
        if not cfg["on"] or not cfg["deals"] or not cfg["accounts"]:
            return totals
        for acc_id in cfg["accounts"]:
            conn = self.manager.get(acc_id)
            if conn is None or not conn.can_send:
                continue
            try:
                await self._account(cfg, conn, totals)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001 - uma conta com problema não para as outras
                self._log(f"{conn.acc.nick}: {e}", once=True)
                log.exception("[acc%s] arbitragem", acc_id)
        return totals

    async def _account(self, cfg: dict, conn, totals: dict) -> None:
        idx, nick = conn.acc.index, conn.acc.nick
        await self._list_pending(cfg, conn, totals)
        mine = (await conn.market.meus()).get("linhas") or []
        if len(mine) >= MAX_LISTINGS:
            self._log(f"{nick}: sem vaga para anúncios; não compro até algo vender.", once=True)
            return
        budget = int(conn.estado.get("gold") or 0) - cfg["reserveGold"]
        for d in cfg["deals"]:
            qty = min(cfg["maxQty"], budget // d["buyUpTo"])
            if qty < 1:
                self._log(f"{nick}: ouro acima da reserva insuficiente para {item_name(d['itemId'])}.", once=True)
                continue
            # buy_cheapest só considera anúncios abertos e já compráveis (sem a espera do jogo) e até o teto
            bought = await buy_cheapest(conn, d["itemId"], qty, d["buyUpTo"])
            n = sum(q for q, _ in bought)
            if n < 1:
                continue
            spent = sum(q * p for q, p in bought)
            totals["bought"] += n
            self._pending[(idx, d["itemId"])] = self._pending.get((idx, d["itemId"]), 0) + n
            mean = spent / n
            gain = net_profit(mean, d["sellFor"], cfg["feePct"])
            self._log(f"{nick}: comprei {n}× {item_name(d['itemId'])} por {fmt(spent)} ouro. Lucro líquido esperado: "
                      f"{fmt(gain['net'] * n)} ouro ({gain['pct']:g}%) já descontando a taxa de {cfg['feePct']:g}%.")
            await self._list_pending(cfg, conn, totals)
            return                                            # uma compra por conta a cada rodada

    async def _list_pending(self, cfg: dict, conn, totals: dict) -> None:
        idx, nick = conn.acc.index, conn.acc.nick
        market = conn.market
        deals = {d["itemId"]: d for d in cfg["deals"]}
        for (acc, iid), qty in list(self._pending.items()):
            if acc != idx:
                continue
            deal = deals.get(iid)
            if deal is None:
                self._log(f"{nick}: {item_name(iid)} não está mais nas arbitragens; não anunciei.", once=True)
                continue
            await self._wait_stock(conn, iid, qty)
            have = min(qty, _stock(conn, iid))
            if have < 1:
                continue                                      # o item ainda não chegou à mochila: tenta na próxima
            lines = (await market.item(iid, "gold")).get("linhas") or []
            lowest = (split_listings(lines, getattr(conn.acc, "nick", ""), _server_now(market))["available"] or {}).get("price")
            fair = self.period_average(iid, deal["period"])
            if fair:
                avg = fair["avg"]
            else:
                medias = (await market.medias()).get("medias") or {}
                avg = ((medias.get(str(iid)) or {}).get("gold") or {}).get("media")
                avg = avg if isinstance(avg, (int, float)) and avg > 0 else None
            ref = reference_price(lowest, avg)
            price = deal["sellFor"]
            if ref is None or price < ref * GUARD_RATIO:                  # mesma trava da venda automática
                why = f"menos de 70% do mercado ({fmt(ref)} ouro)" if ref else "sem preço de mercado para conferir"
                self._log(f"ALERTA DE PREJUÍZO: {nick}: {item_name(iid)} a {fmt(price)} ouro é {why}. Não anunciei.",
                          once=True)
                continue
            await market._send({"t": "market.criar", "tipo": "item", "itemId": iid, "pokemonId": None, "casaId": None,
                                "bicicletaId": None, "qtd": have, "preco": price, "moeda": "gold", "dias": None,
                                "dm": False})
            totals["listed"] += have
            left = qty - have
            if left > 0:
                self._pending[(acc, iid)] = left
            else:
                del self._pending[(acc, iid)]
            self._log(f"{nick}: anunciei {have}× {item_name(iid)} a {fmt(price)} ouro cada.")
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


def _server_now(market) -> float:
    """A hora do servidor, para saber o que ainda está na espera; sem ela, nada conta como retido."""
    now = getattr(market, "server_now_ms", lambda: None)()
    return float(now) if isinstance(now, (int, float)) else float("inf")
