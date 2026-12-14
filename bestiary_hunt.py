"""Modo Bestiário: leva cada espécie até uma meta de abates e passa para a próxima.

O jogo guarda os abates de cada espécie em `estado.pokedex[id]["k"]` e dá bônus nos degraus de 25 mil,
50 mil e 100 mil (shared/bestiario.mjs). Outland não conta.

Para a troca não cair sempre no mesmo número, a meta de cada espécie é sorteada entre o mínimo e o máximo
escolhidos, e a próxima espécie é sorteada entre as PICK_AMONG mais acessíveis que ainda estão abaixo do
mínimo. Se o time não aguenta o alvo, ele é pulado, como na Auto-Pokédex. Alvo, meta e puladas ficam em
`settings`: `bestiary:{n}` (JSON), para a meta não mudar quando o app reinicia.
"""
from __future__ import annotations

import json
import random
import time
from typing import TYPE_CHECKING, Callable

from maps import region_of_hunt
from pokedex_hunt import PokedexHunter, wild_species

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

PICK_AMONG = 5


def bestiary_species(hunts: list, level: int) -> list[dict]:
    """As espécies que contam para o Bestiário e o nível da conta já libera, da mais acessível para a mais forte."""
    return wild_species([h for h in hunts if region_of_hunt(h) != "outland"], level)


def _n(value: int) -> str:
    return f"{value:,}".replace(",", ".")


class BestiaryHunter(PokedexHunter):
    LABEL = "Bestiário"

    def __init__(self, conn: "AccountConnection", store: "Store", *,
                 clock: Callable[[], float] = time.monotonic, rng: random.Random | None = None) -> None:
        super().__init__(conn, store, clock=clock)
        self.rng = rng or random.Random()

    # ------------------------------------------------------------ estado guardado
    @property
    def _key(self) -> str:
        return f"bestiary:{self.conn.acc.index}"

    def _state(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        goal = raw.get("goal") if isinstance(raw.get("goal"), dict) else None
        return {"skipped": [int(i) for i in raw.get("skipped") or []], "goal": goal}

    # ------------------------------------------------------------ Bestiário
    def active(self) -> bool:
        mode = getattr(self.conn, "huntmode", None)
        return mode is not None and mode.config()["mode"] == "bestiary"

    def limits(self) -> tuple[int, int]:
        config = self.conn.huntmode.config()
        return config["bestiaryMin"], config["bestiaryMax"]

    def species(self) -> list[dict]:
        return bestiary_species(self.conn.hunts, int(self.conn.estado.get("level") or 0))

    def kills(self, poke_id: int) -> int:
        entry = (self.conn.estado.get("pokedex") or {}).get(str(poke_id)) or {}
        return int(entry.get("k") or 0)

    def _goal(self) -> dict | None:
        """A meta sorteada, se ainda couber na faixa escolhida."""
        goal = self._state()["goal"]
        low, high = self.limits()
        return goal if goal and low <= int(goal.get("kills") or 0) <= high else None

    def _draw(self, target: dict) -> int:
        low, high = self.limits()
        kills = self.rng.randint(low, high)
        state = self._state()
        state["goal"] = {"pokeId": target["pokeId"], "kills": kills}
        self._save(state)
        return kills

    def missing(self) -> list[dict]:
        """Abaixo do mínimo; o alvo atual continua na lista até bater a meta sorteada."""
        low, _ = self.limits()
        goal = self._goal()
        out = []
        for s in self.species():
            limit = goal["kills"] if goal and goal["pokeId"] == s["pokeId"] else low
            if self.kills(s["pokeId"]) < limit:
                out.append(s)
        return out

    def card(self) -> dict | None:
        if not self.active():
            return None
        target, goal = self.target, self._goal()
        mine = bool(target and goal and goal["pokeId"] == target["pokeId"])
        return {"target": target["name"] if target else None,
                "kills": self.kills(target["pokeId"]) if target else 0,
                "goal": goal["kills"] if mine else None,
                "missing": len(self.missing()), "skipped": len(self._state()["skipped"])}

    # ------------------------------------------------------------ decisão
    def _done_text(self, target: dict) -> str:
        return f"{self.LABEL}: {target['name']} bateu a meta ({_n(self.kills(target['pokeId']))} abates)."

    def _pick(self) -> dict | None:
        missing = self.missing()
        if not missing:
            if not self._done_said:
                self._done_said = True
                self._log(f"{self.LABEL}: completo até {_n(self.limits()[0])} abates nas hunts liberadas para o seu nível.")
            return None
        self._done_said = False
        state = self._state()
        todo = [s for s in missing if s["pokeId"] not in state["skipped"]]
        if not todo:
            state["skipped"] = []
            self._save(state)
            self._log(f"{self.LABEL}: fim da lista. Tentando de novo as que foram puladas.")
            todo = missing
        goal = self._goal()
        target = next((s for s in todo if goal and s["pokeId"] == goal["pokeId"]), None)
        if target is None:
            target = self.rng.choice(todo[:PICK_AMONG])
            kills = self._draw(target)
        else:
            kills = goal["kills"]
        self._log(f"{self.LABEL}: caçando {target['name']} até {_n(kills)} abates "
                  f"(está em {_n(self.kills(target['pokeId']))}).")
        return target

    def tick(self) -> str | None:
        if self.active() and self.target is not None:
            goal = self._goal()
            if goal is None or goal["pokeId"] != self.target["pokeId"]:
                self._draw(self.target)             # a faixa mudou com o alvo em andamento
        return super().tick()
