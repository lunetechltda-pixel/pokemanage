"""Auto-evolução: evolui sozinho os Pokémon que já têm o nível e a pedra certa.

Regras de segurança (evoluir não tem volta e gasta a pedra):
  * só espécies com UM caminho de evolução: as que ramificam (Eevee, Pikachu...) ficam para você escolher;
  * nunca mexe em Shiny (usam Shiny Stone, e perder a forma shiny é caro);
  * por padrão não mexe em quem está no time; ligue "incluir o time" para isso;
  * "potência mínima" deixa de fora os Pokémon fracos;
  * pedra que falta só é comprada se você ligar "comprar a pedra": no Market, em ouro, até o preço máximo
    por pedra. A evolução acontece no ciclo seguinte, quando a pedra chega.
Configuração por conta em `settings`: `autoevo:{n}` (JSON). Cada passo vai para `events`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Awaitable, Callable

from evolucoes_ramificadas import RAMIFICADAS
from evolution_stones import PEDRA_POR_TIPO, TIPO_DA_PEDRA_POR_ESPECIE
from game_data import ITEM_NAMES
from market_buy import buy_cheapest

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("auto_evolve")

CHECK_S = 60.0
PAUSE_S = 2.0
BUY_RETRY_S = 600          # entre duas compras da mesma pedra
ARRIVAL_WAIT_S = 900       # tempo que a pedra comprada pode levar para aparecer no inventário
MAX_STONES_PER_BUY = 10
_ITEM_ID = {}
for _id, _name in ITEM_NAMES.items():
    _ITEM_ID.setdefault(_name, int(_id))


@dataclass
class Plan:
    ready: list[dict] = field(default_factory=list)
    missing: dict[str, int] = field(default_factory=dict)   # nome da pedra -> quantos Pokémon ficaram sem


def stone_for(esp: dict) -> tuple[int, str] | None:
    tipo = TIPO_DA_PEDRA_POR_ESPECIE.get(int(esp["pokeId"])) or str(esp.get("type1") or "").upper()
    nome = PEDRA_POR_TIPO.get(tipo)
    iid = _ITEM_ID.get(nome) if nome else None
    return (iid, nome) if iid else None


def candidates(pokemons: list[dict], items: dict, species: dict[int, dict], *, min_potency: int = 0,
               include_team: bool = False, branching: set[int] | frozenset[int] | None = None) -> Plan:
    branching = set(RAMIFICADAS) if branching is None else branching
    stock = {int(k): int(v) for k, v in (items or {}).items()}
    plan = Plan()
    for p in pokemons:
        if not isinstance(p, dict) or p.get("shiny"):
            continue
        if p.get("slot") is not None and not include_team:
            continue
        if (p.get("potencia") or 0) < min_potency:
            continue
        esp = species.get(int(p.get("speciesId") or 0))
        target = int((esp or {}).get("evolvesToId") or 0)
        if not esp or not target or int(esp["pokeId"]) in branching or target not in species:
            continue
        if (p.get("level") or 1) < int(esp.get("evolveLevel") or 1):
            continue
        stone = stone_for(esp)
        if stone is None:
            continue
        sid, sname = stone
        if stock.get(sid, 0) < 1:
            plan.missing[sname] = plan.missing.get(sname, 0) + 1
            continue
        stock[sid] -= 1
        plan.ready.append({"pokemonId": p["id"], "targetId": target, "stoneId": sid, "stone": sname,
                           "from": esp.get("name") or str(esp["pokeId"]), "to": species[target].get("name") or str(target)})
    return plan


class AutoEvolve:
    def __init__(self, conn: "AccountConnection", store: "Store", *,
                 species_loader: Callable[[], Awaitable[dict[int, dict]]] | None = None,
                 pause_s: float = PAUSE_S, clock: Callable[[], float] = time.time) -> None:
        self.conn, self.store, self.pause_s, self.clock = conn, store, pause_s, clock
        self._bought_at: dict[int, float] = {}
        self._arriving: dict[int, tuple[int, float]] = {}     # pedra -> (estoque esperado, até quando esperar)
        self.events: deque[dict] = deque(maxlen=50)
        self._loader = species_loader or _catalog_species
        self._warned_missing: dict[str, int] = {}

    @property
    def _key(self) -> str:
        return f"autoevo:{self.conn.acc.index}"

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        return {"on": bool(raw.get("on")), "minPotency": int(raw.get("minPotency") or 0),
                "includeTeam": bool(raw.get("includeTeam")), "buyStones": bool(raw.get("buyStones")),
                "maxStonePrice": int(raw.get("maxStonePrice") or 0)}

    def configure(self, *, on: bool, min_potency: int, include_team: bool,
                  buy_stones: bool | None = None, max_stone_price: int | None = None) -> None:
        if not 0 <= min_potency <= 5:
            raise ValueError("A potência mínima vai de 0 a 5.")
        old = self.config()
        buy = old["buyStones"] if buy_stones is None else buy_stones
        cap = old["maxStonePrice"] if max_stone_price is None else max_stone_price
        if cap < 0 or (buy and cap < 1):
            raise ValueError("Para comprar pedras, defina o preço máximo em ouro por pedra.")
        self.store.set_setting(self._key, json.dumps({"on": on, "minPotency": min_potency, "includeTeam": include_team,
                                                      "buyStones": buy, "maxStonePrice": cap}))
        self._warned_missing.clear()
        self._log(f"Auto-evolução {'ligada' if on else 'desligada'}.")

    def _log(self, text: str) -> None:
        self.events.append({"ts": int(self.clock() * 1000), "text": text})

    def card(self) -> dict:
        return {**self.config(), "log": list(self.events)[-15:]}

    async def run_once(self) -> int:
        cfg = self.config()
        if not cfg["on"] or not self.conn.can_send:
            return 0
        species = await self._loader()
        if not species:
            return 0
        plan = candidates(self.conn.estado.get("pokemons") or [], self.conn.estado.get("items") or {}, species,
                          min_potency=cfg["minPotency"], include_team=cfg["includeTeam"])
        for stone, n in plan.missing.items():
            if self._warned_missing.get(stone) != n:
                self._warned_missing[stone] = n
                self._log(f"{n} Pokémon prontos para evoluir, mas faltam {stone}.")
        sent = 0
        for c in plan.ready:
            await self.conn.hunt._ws.send(json.dumps(
                {"t": "pokemon.evoluir", "pokemonId": c["pokemonId"], "alvoId": c["targetId"]}))
            self._log(f"Evoluindo {c['from']} → {c['to']} ({c['stone']}).")
            sent += 1
            await asyncio.sleep(self.pause_s)
        # Num ciclo em que algo evoluiu o inventário ainda está mudando: a compra fica para o próximo.
        if cfg["buyStones"] and not sent:
            for stone, n in plan.missing.items():
                await self._buy_stone(stone, n, cfg["maxStonePrice"])
        return sent

    async def _buy_stone(self, stone: str, wanted: int, max_price: int) -> None:
        sid = _ITEM_ID.get(stone)
        if sid is None:
            return
        now = self.clock()
        stock = int((self.conn.estado.get("items") or {}).get(str(sid), 0) or 0)
        expected, until = self._arriving.get(sid, (0, 0.0))
        if stock < expected and now < until:
            return
        if now - self._bought_at.get(sid, float("-inf")) < BUY_RETRY_S:
            return
        self._bought_at[sid] = now
        got = 0
        for qty, price in await buy_cheapest(self.conn, sid, min(wanted, MAX_STONES_PER_BUY), max_price):
            got += qty
            self._log(f"Comprei {qty}× {stone} a {price} de ouro cada.")
        if got:
            self._arriving[sid] = (stock + got, now + ARRIVAL_WAIT_S)
        else:
            self._log(f"Não achei {stone} até {max_price} de ouro: tento de novo em 10 min.")

    async def run_forever(self) -> None:
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("[acc%s] falha na auto-evolução", self.conn.acc.index)
            await asyncio.sleep(CHECK_S)


async def _catalog_species() -> dict[int, dict]:
    from actions_api import load_catalog

    cat = await load_catalog()
    return cat["full"] if cat else {}
