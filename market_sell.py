"""Venda automática no Market: anuncia o que passa da reserva, por regra de preço, item a item.

Cada regra (por conta) diz: qual item, quanto manter de reserva e como precificar:
  undercut    menor preço de outro jogador menos `value` (padrão 1)
  market_pct  `value`% da média de vendas do `period` escolhido (24h, 3 dias ou 7 dias)
  avg_pct   o mesmo: `value`% da média do `period`
  fixed     preço fixo `value`
A média sai das vendas guardadas do servidor, sem as que fogem do padrão (um anúncio de isca a 2 de ouro não vira
preço); com poucas vendas no período, vale a média de 7 dias do próprio jogo. Menor anúncio não entra na conta.
`moeda` é "gold" ou "orb" (Gemas): a regra olha os anúncios e a média daquela moeda e anuncia nela.
`minPrice` é o piso, na mesma moeda: se o preço calculado ficar abaixo dele, NÃO anuncia (e avisa no log).
Anuncia sem prazo (itens), uma regra por vez, com pausa. Depois de anunciar um item, espera 10 min
antes de tentar o mesmo de novo: o que cair nesse meio-tempo junta num anúncio só (um anúncio por unidade gastaria
os 20 espaços do Market) e, se o jogo recusar, o bot não insiste a cada ciclo. Não reajusta anúncios antigos.
Trava de prejuízo: preço abaixo de 70% do preço de mercado (ou sem preço de mercado para conferir) não é
anunciado; vira um alerta, e só anuncia depois de a pessoa confirmar no painel (`confirmed` na regra).

Config em `settings`: `marketsell:{n}` (JSON).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

import holdings
from game_data import item_name
from market_stats import REFERENCE_PERIODS, robust_average
from tasks import dropped

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("market_sell")

STRATEGIES = ("undercut", "market_pct", "avg_pct", "fixed")
PERCENT_STRATEGIES = ("market_pct", "avg_pct")
PERIODS = REFERENCE_PERIODS                  # "24h" | "3d" | "7d" -> dias
PERIOD_LABELS = {"24h": "24 horas", "3d": "3 dias", "7d": "7 dias"}
DEFAULT_PERIOD = "7d"
CURRENCIES = {"gold": "ouro", "orb": "Gemas"}
COOLDOWN_S = 10 * 60
CROWDED_COOLDOWN_S = 30 * 60   # com metade dos espaços ou mais ocupada, junta mais por anúncio
CHECK_S = 300.0
MAX_LISTINGS = 20            # limite de anúncios do próprio jogo
MAX_PERCENT = 1000
GUARD_RATIO = 0.70


def normalize_rule(r: dict) -> dict:
    try:
        item_id = int(r.get("itemId") or 0)
        value = int(r.get("value") if r.get("value") is not None else 1)
        reserve = int(r.get("reserve") or 0)
        floor = int(r.get("minPrice") or 0)
    except (TypeError, ValueError):
        raise ValueError("Valores da regra inválidos.") from None
    strategy = r.get("strategy", "undercut")
    if item_id < 1:
        raise ValueError("Escolha o item da regra.")
    if strategy not in STRATEGIES:
        raise ValueError("Estratégia de preço inválida.")
    moeda = r.get("moeda") or "gold"
    if moeda not in CURRENCIES:
        raise ValueError("A moeda da regra deve ser ouro ou Gemas.")
    period = r.get("period") or DEFAULT_PERIOD
    if period not in PERIODS:
        raise ValueError("O período da média deve ser 24 horas, 3 dias ou 7 dias.")
    if value < 1:
        raise ValueError("O valor da regra precisa ser maior que zero.")
    if strategy in ("avg_pct", "market_pct") and value > MAX_PERCENT:
        raise ValueError(f"A porcentagem vai até {MAX_PERCENT}%.")
    if reserve < 0 or floor < 0:
        raise ValueError("Reserva e preço mínimo não podem ser negativos.")
    out = {"itemId": item_id, "strategy": strategy, "value": value, "reserve": reserve, "minPrice": floor,
           "moeda": moeda}
    if strategy in PERCENT_STRATEGIES:
        out["period"] = period
    if (ok := _clean_confirmed(r.get("confirmed"))) is not None:
        out["confirmed"] = ok
    return out


def _clean_confirmed(raw) -> dict | None:
    """O que a pessoa confirmou no alerta de prejuízo: o preço e o mercado daquele momento."""
    if not isinstance(raw, dict):
        return None
    price, ref = raw.get("price"), raw.get("ref")
    if not isinstance(price, (int, float)) or price < 1:
        return None
    return {"price": int(price), "ref": int(ref) if isinstance(ref, (int, float)) and ref > 0 else None}


def reference_price(lowest: int | None, avg: float | None) -> int | None:
    """Preço de mercado para a trava: o maior entre o menor anúncio de outros e a média de vendas.
    Anúncio muito acima da média (mais de 50%) é pedida, não preço: aí vale a média."""
    if not avg:
        return int(lowest) if lowest else None
    if not lowest or lowest > avg * 1.5:
        return round(avg)
    return round(max(lowest, avg))


def is_loss(rule: dict, price: int, ref: int | None) -> bool:
    """True quando anunciar por `price` precisa de confirmação."""
    ok = rule.get("confirmed")
    if ref is not None and price >= ref * GUARD_RATIO:
        return False
    if ref is None and rule["strategy"] != "fixed":
        return False                  # porcentagem/desconto saem do próprio mercado
    if not ok:
        return True
    if rule["strategy"] == "fixed":
        return not (price >= ok["price"] and (ref is None or (ok["ref"] is not None and ref <= ok["ref"] * 1.15)))
    if ok["ref"] is None or ref is None:
        return True
    return price / ref < ok["price"] / ok["ref"] - 0.01


def price_for(rule: dict, *, lowest: int | None, avg: float | None) -> int | None:
    """Preço por unidade, ou None quando não dá para decidir com segurança (sem dados ou abaixo do piso)."""
    s, v = rule["strategy"], rule["value"]
    if s == "fixed":
        price = v
    elif s in PERCENT_STRATEGIES:
        price = round(avg * v / 100) if avg else None      # `avg`: a média do período, nunca o menor anúncio
    else:
        price = lowest - v if lowest else None
    if price is None or price < 1 or price < rule["minPrice"]:
        return None
    return int(price)


class AutoSell:
    def __init__(self, conn: "AccountConnection", store: "Store", *, clock: Callable[[], float] = time.time,
                 pause_s: float = 3.0) -> None:
        self.conn, self.store, self.clock, self.pause_s = conn, store, clock, pause_s
        self.events: deque[dict] = deque(maxlen=50)
        self.max_listings = MAX_LISTINGS
        self._last: dict[int, float] = {}
        self._alerts: dict[int, dict] = {}       # itemId -> venda segurada pela trava de prejuízo
        self._seen: dict[int, dict] = {}         # itemId -> regra do último ciclo (perfil de venda grava direto)
        self.reasons: dict[int, str] = {}        # itemId -> por que o que sobra da reserva ainda não foi anunciado
        self._reason_code: dict[int, str] = {}   # idem, o código estável (o texto muda com a contagem de minutos)
        self._refused: dict[int, str] = {}       # itemId -> o que o jogo disse ao recusar o último anúncio

    @property
    def _key(self) -> str:
        return f"marketsell:{self.conn.acc.index}"

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        rules = []
        for r in raw.get("rules") or []:
            try:
                rules.append(normalize_rule(r))
            except ValueError:
                continue
        return {"on": bool(raw.get("on")), "rules": rules}

    def configure(self, *, on: bool, rules: list[dict]) -> None:
        clean = [normalize_rule(r) for r in rules]
        if len({r["itemId"] for r in clean}) != len(clean):
            raise ValueError("Há dois itens repetidos nas regras.")
        before = {r["itemId"]: r for r in self.config()["rules"]}
        self.store.set_setting(self._key, json.dumps({"on": on, "rules": clean}))
        for r in clean:
            if before.get(r["itemId"]) != r:            # regra nova ou mudada: confere de novo já
                self._last.pop(r["itemId"], None)
                self._alerts.pop(r["itemId"], None)
        self._log(f"Venda automática {'ligada' if on else 'desligada'} ({len(clean)} regra(s)).")

    def _log(self, text: str) -> None:
        self.events.append({"ts": int(self.clock() * 1000), "text": text})
        log.info("[%s] venda automática: %s", getattr(self.conn.acc, "name", "?"), text)

    def _why(self, iid: int, name: str, code: str | None, text: str = "") -> None:
        """Anota por que o excedente deste item não foi anunciado agora. Vai ao bot.log só quando o motivo muda."""
        if code is None:
            self.reasons.pop(iid, None)
            self._reason_code.pop(iid, None)
            return
        self.reasons[iid] = text
        if self._reason_code.get(iid) != code:
            self._reason_code[iid] = code
            log.info("[%s] venda automática: %s sobra acima da reserva e não foi anunciado: %s",
                     getattr(self.conn.acc, "name", "?"), name, text)

    def refused(self, iid: int, reason: str) -> None:
        """O jogo recusou o último anúncio deste item: fica registrado como o motivo de ele não estar à venda."""
        self._refused[iid] = reason
        self._log(f"{item_name(iid)}: o jogo recusou o anúncio ({reason}).")

    def card(self) -> dict:
        return {**self.config(), "log": list(self.events)[-15:], "alerts": self.sell_alerts()}

    # ------------------------------------------------------------ trava de prejuízo
    def sell_alerts(self) -> list[dict]:
        if not self._alerts:
            return []
        cfg = self.config()
        if not cfg["on"]:
            return []
        rules = {r["itemId"] for r in cfg["rules"]}
        return [a for iid, a in self._alerts.items() if iid in rules]

    def confirm(self, item_id: int, *, price: int, ref: int | None, moeda: str) -> bool:
        """A pessoa confirmou a venda abaixo do mercado. False se não há regra desse item nessa moeda."""
        cfg = self.config()
        ok = _clean_confirmed({"price": price, "ref": ref})
        rule = next((r for r in cfg["rules"] if r["itemId"] == item_id and r["moeda"] == moeda), None)
        if rule is None or ok is None:
            return False
        rule["confirmed"] = ok
        self.store.set_setting(self._key, json.dumps({"on": cfg["on"], "rules": cfg["rules"]}))
        self._alerts.pop(item_id, None)
        self._last.pop(item_id, None)
        self._log(f"{item_name(item_id)}: venda a {price} {CURRENCIES[moeda]} confirmada por você.")
        return True

    def _period_average(self, rule: dict, name: str, game_avg: float | None) -> tuple[float | None, str | None]:
        """(média base da regra em %, aviso para o log). Média do período pelas vendas do servidor, sem as que
        fogem do padrão; com poucas vendas, a média de 7 dias do jogo."""
        got = None
        if hasattr(self.store, "sales_query"):
            got = robust_average(self.store, name, rule["moeda"], PERIODS[rule["period"]], int(self.clock() * 1000))
        if got:
            return got["avg"], None
        if game_avg:
            return game_avg, (f"{name}: poucas vendas nas últimas {PERIOD_LABELS[rule['period']]}; usei a média de "
                              f"7 dias do jogo ({round(game_avg)}).")
        return None, None

    def _rule_now(self, rule: dict) -> bool:
        """A regra ainda vale? (a pessoa pode ter desligado ou mudado enquanto o ciclo andava)"""
        cfg = self.config()
        return cfg["on"] and rule in cfg["rules"]

    async def run_once(self) -> int:
        cfg = self.config()
        if not cfg["on"] or not cfg["rules"] or not self.conn.can_send:
            return 0
        market = self.conn.market
        mine = (await market.meus()).get("linhas") or []
        slots = self.max_listings - len(mine)
        crowded = len(mine) * 2 >= self.max_listings
        per_item: dict[int, int] = {}
        for line in mine:
            if isinstance(line.get("itemId"), int):
                per_item[line["itemId"]] = per_item.get(line["itemId"], 0) + 1
        medias = None
        listed = 0
        for pos, r in enumerate(cfg["rules"]):
            if slots <= 0:
                self._log(f"Limite de anúncios atingido ({len(mine)}/{self.max_listings}): espero algum vender.")
                for rest in cfg["rules"][pos:]:
                    stock = int((self.conn.estado.get("items") or {}).get(str(rest["itemId"]), 0) or 0)
                    if stock - max(rest["reserve"], holdings.activity_keep(self.conn, rest["itemId"])) >= 1:
                        who = ""
                        if per_item:
                            top = max(per_item, key=per_item.get)
                            who = f"; {item_name(top)} ocupa {per_item[top]}"
                        self._why(rest["itemId"], item_name(rest["itemId"]), "slots",
                                  f"limite de {self.max_listings} anúncios abertos no Market ({len(mine)} agora{who}): espero algum vender")
                break
            iid = r["itemId"]
            if self._seen.get(iid, r) != r:                  # a regra mudou: esquece a espera e o alerta antigos
                self._last.pop(iid, None)
                self._alerts.pop(iid, None)
            self._seen[iid] = r
            stock = int((self.conn.estado.get("items") or {}).get(str(iid), 0) or 0)
            qty = stock - max(r["reserve"], holdings.activity_keep(self.conn, iid))   # e o que o Boss/Raid mandou guardar
            name = item_name(iid)
            if qty < 1:
                self._why(iid, name, None)
                continue
            pause = CROWDED_COOLDOWN_S if crowded else COOLDOWN_S
            wait = pause - (self.clock() - self._last.get(iid, -pause))
            if wait > 0:
                if iid in self._refused:
                    self._why(iid, name, "refused", f"o jogo recusou o último anúncio ({self._refused[iid]}); "
                                                    f"tento de novo em cerca de {max(1, round(wait / 60))} min")
                else:
                    self._why(iid, name, "cooldown", f"pausa de {pause // 60} min entre anúncios do mesmo item: "
                                                     f"anuncio de novo em cerca de {max(1, round(wait / 60))} min")
                continue
            moeda = r["moeda"]
            lines = (await market.item(iid, moeda)).get("linhas") or []
            me = str(getattr(self.conn.acc, "nick", "") or "").lower()
            others = [int(a["preco"]) for a in lines
                      if str(a.get("vendedor") or "").lower() != me and a.get("estado") in (None, "aberto")
                      and isinstance(a.get("preco"), (int, float))]
            medias = medias if medias is not None else (await market.medias()).get("medias") or {}
            m = ((medias.get(str(iid)) or {}).get(moeda) or {}).get("media")
            avg = float(m) if isinstance(m, (int, float)) and m > 0 else None
            lowest = min(others) if others else None
            if r["strategy"] in PERCENT_STRATEGIES:
                avg, note = self._period_average(r, name, avg)
                if note:
                    self._log(note)
            price = price_for(r, lowest=lowest, avg=avg)
            if price is None:
                self._log(f"{name}: sem preço seguro (sem dados ou abaixo do piso de {r['minPrice']}); não anunciei.")
                self._why(iid, name, "noprice", f"sem preço seguro (sem dados ou abaixo do piso de {r['minPrice']})")
                self._last[iid] = self.clock()
                await asyncio.sleep(min(self.pause_s, 0.3))
                continue
            ref = reference_price(lowest, avg)
            if is_loss(r, price, ref):
                self._why(iid, name, "loss", "o preço ficaria abaixo de 70% do mercado: confirme o alerta de prejuízo no painel")
                self._block(r, name, price, ref, qty)
                await asyncio.sleep(min(self.pause_s, 0.3))
                continue
            self._alerts.pop(iid, None)
            if not self._rule_now(r):
                continue
            self._refused.pop(iid, None)                       # a resposta deste anúncio decide de novo
            await market._send({"t": "market.criar", "tipo": "item", "itemId": iid, "pokemonId": None, "casaId": None,
                                "bicicletaId": None, "qtd": qty, "preco": price, "moeda": moeda, "dias": None,
                                "dm": False})
            self._last[iid] = self.clock()
            self._why(iid, name, None)
            slots -= 1
            listed += 1
            self._log(f"Anunciei {qty}× {name} a {price} {CURRENCIES[moeda]} cada (reserva {max(r['reserve'], holdings.activity_keep(self.conn, iid))}).")
            await asyncio.sleep(self.pause_s)
        return listed

    def _block(self, rule: dict, name: str, price: int, ref: int | None, qty: int) -> None:
        iid, moeda = rule["itemId"], rule["moeda"]
        self._alerts[iid] = {"itemId": iid, "name": name, "price": price, "market": ref, "moeda": moeda,
                             "qty": qty, "strategy": rule["strategy"], "value": rule["value"]}
        self._last[iid] = self.clock()
        why = (f"menos de 70% do preço de mercado ({ref} {CURRENCIES[moeda]})" if ref is not None
               else "sem preço de mercado para conferir")
        self._log(f"ALERTA DE PREJUÍZO: {name} a {price} {CURRENCIES[moeda]} é {why}. Não anunciei; confirme no painel.")

    async def run_forever(self) -> None:
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                if dropped(e):
                    log.warning("[acc%s] venda automática adiada: %s", self.conn.acc.index, e)
                else:
                    log.exception("[acc%s] falha na venda automática", self.conn.acc.index)
            await asyncio.sleep(CHECK_S)
