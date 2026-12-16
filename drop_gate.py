"""Só vale como drop o que o jogo disse que caiu de um abate.

Os contadores da sessão (Boss Token, Chave, Shiny Stone, Bicicleta...) olhavam o inventário: qualquer aumento de
quantidade virava "drop". Só que o inventário também sobe quando a conta compra no Market ou quando um anúncio
cancelado devolve o item. O Dashboard mostrava, por exemplo, 8 Boss Tokens de uma sessão que só dropou 2.

O jogo avisa cada drop no próprio abate (`morte` de selvagem e `bossMorto` trazem a lista `drops`). O `DropGate`
guarda essas "fichas" por alguns segundos, e o aumento no inventário só conta enquanto houver uma ficha do mesmo item:
  1. por id do item, quando o jogo o informa;
  2. pelo nome (o jogo escreve "Boss Token" no abate e "Bronze Boss Token" no inventário: um contém o outro);
O que sobra (compra, devolução de anúncio, prêmio do Passe) NÃO entra. Cada contador (sessão, itens do dia,
avisos de item raro) gasta as fichas por conta própria, para um não roubar a ficha do outro.
"""
from __future__ import annotations

import time
from typing import Callable

CREDIT_TTL_S = 15.0     # quanto tempo uma ficha de abate vale
HOLD_S = 4.0            # o aumento pode chegar um pouco antes do aviso do abate: espera este tempo por uma ficha


def norm(name: object) -> str:
    return " ".join(str(name or "").casefold().split())


def same_name(a: str, b: str) -> bool:
    if not a or not b:
        return False
    return a == b or (min(len(a), len(b)) >= 4 and (a in b or b in a))


def _int(v: object) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


class _Credit:
    __slots__ = ("at", "item_id", "name", "qty", "used")

    def __init__(self, at: float, item_id: int | None, name: str, qty: int) -> None:
        self.at, self.item_id, self.name, self.qty = at, item_id, name, qty
        self.used: dict[str, int] = {}


class DropGate:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._credits: list[_Credit] = []

    def credit(self, drops: object, now: float | None = None) -> int:
        """Registra os drops de um abate (lista de {itemId?, nome, qtd?}). Devolve quantas fichas entraram."""
        now = self.clock() if now is None else now
        n = 0
        for d in drops if isinstance(drops, (list, tuple)) else []:
            if isinstance(d, str):
                d = {"nome": d}
            if not isinstance(d, dict):
                continue
            name = norm(d.get("nome") or d.get("name"))
            iid = _int(d.get("itemId", d.get("id")))
            qty = _int(d.get("qtd", d.get("qty", d.get("quantidade")))) or 1
            if not name and iid is None:
                continue
            self._credits.append(_Credit(now, iid, name, max(1, qty)))
            n += 1
        self._expire(now)
        return n

    def _expire(self, now: float) -> None:
        self._credits = [c for c in self._credits if now - c.at <= CREDIT_TTL_S]

    def take(self, who: str, item_id: int, name: str, want: int, now: float | None = None) -> int:
        """Quanto de `want` (aumento de `item_id`) tem ficha de abate para `who`. Gasta as fichas usadas."""
        now = self.clock() if now is None else now
        self._expire(now)
        mine, got = norm(name), 0
        tiers = (
            lambda c: c.item_id is not None and c.item_id == item_id,
            lambda c: c.item_id is None and same_name(c.name, mine),
        )
        for match in tiers:
            for c in self._credits:
                if got >= want:
                    return got
                left = c.qty - c.used.get(who, 0)
                if left > 0 and match(c):
                    use = min(left, want - got)
                    c.used[who] = c.used.get(who, 0) + use
                    got += use
        return got


class Gains:
    """Os aumentos de um contador à espera de ficha. `settle` devolve o que já tem ficha e solta o que venceu."""

    def __init__(self, gate: DropGate, who: str) -> None:
        self.gate, self.who = gate, who
        self._held: list[list] = []        # [instante, chave, item_id, nome, quantidade]
        self.refused: list[tuple[str, str, int]] = []   # (chave, nome, quantidade) que venceu sem ficha: compra/devolução

    def add(self, key: str, item_id: int, name: str, n: int, now: float | None = None) -> None:
        if n > 0:
            self._held.append([self.gate.clock() if now is None else now, key, item_id, name, n])

    def settle(self, now: float | None = None) -> dict[str, int]:
        now = self.gate.clock() if now is None else now
        out: dict[str, int] = {}
        keep: list[list] = []
        for entry in self._held:
            at, key, iid, name, n = entry
            got = self.gate.take(self.who, iid, name, n, now)
            if got:
                out[key] = out.get(key, 0) + got
            if n - got > 0:
                if now - at < HOLD_S:
                    entry[4] = n - got
                    keep.append(entry)
                else:
                    self.refused.append((key, name, n - got))
        self._held = keep
        return out

    def clear(self) -> None:
        self._held.clear()

