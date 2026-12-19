"""Capturas da sessão para o cartão compacto: todas, P4 (quatro IVs 32) e nota acima de 4.

O evento de batalha só diz que a bola deu certo; os IVs vêm no Pokémon que aparece em `estado.pokemons`.
Os dois são casados pela hora (um pode chegar antes do outro). Pokémon que aparece sem captura (Market, troca)
não entra, e o que é vendido sozinho antes de chegar à mochila só conta no total.
"""
from __future__ import annotations

import logging
import time
from collections import deque
from typing import Callable

from game_data import POKEMON_NAMES

log = logging.getLogger("capture_tracker")

MATCH_S = 15.0
PERFECT_IV = 32
GOOD_GRADE = 4.0
TOP_GRADE = 8.5          # a nota do selo dourado do jogo (o jogo não tem letras S/SS)
_KEYS = ("total", "checked", "p4", "p5", "good", "top", "alert")
MAX_LISTED = 100


def catalog_grade(pk: dict) -> float | None:
    """Nota 0–10 do Pokémon (a da ficha, ou calculada como na aba Calculadora). None = catálogo ainda não veio."""
    if isinstance(pk.get("nota"), (int, float)):
        return float(pk["nota"])
    import actions_api                                    # tarde: evita ciclo e só importa quando precisa
    from pokemon_calc import ancestrais_de, bases_da_especie, nota_pokemon

    species = actions_api._catalog.get("full")
    if not species:
        return None
    esp = species.get(pk.get("speciesId"))
    if esp is None:
        return 0.0
    return nota_pokemon(ivs=pk.get("ivs"), qualidade=pk.get("quality"), potencia=pk.get("potencia"),
                        shiny=bool(pk.get("shiny")), bases=bases_da_especie(esp),
                        ancestrais=ancestrais_de(esp, species))["nota"]


class CaptureTracker:
    def __init__(self, *, grade: Callable[[dict], float | None] = catalog_grade,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.grade, self.clock = grade, clock
        # (Pokémon, nota, IVs perfeitos) -> True se bateu nos critérios de "Captura e avisos" (o contador do cartão)
        self.on_pokemon: Callable[[dict, float | None, int], bool | None] | None = None
        self._n = dict.fromkeys(_KEYS, 0)
        self._listed: deque[dict] = deque(maxlen=MAX_LISTED)       # os que bateram nos avisos
        self._known: set = set()
        self._caught: deque[float] = deque(maxlen=50)              # capturas sem Pokémon ainda
        self._arrived: deque[tuple[float, dict]] = deque(maxlen=50)  # Pokémon novos sem captura ainda
        self._ungraded: deque[dict] = deque(maxlen=200)            # esperando o catálogo de espécies

    def counts(self) -> dict:
        return dict(self._n)

    def listed(self) -> list[dict]:
        return list(reversed(self._listed))

    def dump(self) -> dict:
        return {**self._n, "listed": list(self._listed)}

    def load(self, data) -> None:
        if isinstance(data, dict):
            for key in _KEYS:
                if type(data.get(key)) is int and data[key] >= 0:
                    self._n[key] = data[key]
            self._listed.clear()
            self._listed.extend(x for x in data.get("listed") or [] if isinstance(x, dict) and x.get("speciesId"))

    def reset(self, estado: dict) -> None:
        """Novo ponto de partida (welcome): o que já está na mochila não é captura."""
        self._known = {p.get("id") for p in estado.get("pokemons") or [] if isinstance(p, dict)}
        self._arrived.clear()

    def clear(self) -> None:
        self._n = dict.fromkeys(_KEYS, 0)
        self._caught.clear()
        self._arrived.clear()
        self._ungraded.clear()
        self._listed.clear()

    def _expire(self) -> None:
        cut = self.clock() - MATCH_S
        while self._caught and self._caught[0] < cut:
            self._caught.popleft()
        while self._arrived and self._arrived[0][0] < cut:
            self._arrived.popleft()

    def caught(self) -> None:
        self._expire()
        self._n["total"] += 1
        if self._arrived:
            self._classify(self._arrived.popleft()[1])
        else:
            self._caught.append(self.clock())

    def update(self, estado: dict) -> bool:
        """Olha os Pokémon novos; True se algum contador mudou."""
        before = dict(self._n)
        self._expire()
        current = set()
        for p in estado.get("pokemons") or []:
            if not isinstance(p, dict):
                continue
            current.add(p.get("id"))
            if p.get("id") in self._known:
                continue
            if self._caught:
                self._caught.popleft()
                self._classify(p)
            else:
                self._arrived.append((self.clock(), p))
        self._known = current
        for _ in range(len(self._ungraded)):
            self._classify(self._ungraded.popleft())
        return self._n != before

    def _classify(self, pk: dict) -> None:
        ivs = pk.get("ivs")
        if not isinstance(ivs, dict):
            return
        grade = self.grade(pk)
        if grade is None:
            self._ungraded.append(pk)
            return
        self._n["checked"] += 1
        perfect = sum(1 for v in ivs.values() if isinstance(v, (int, float)) and v >= PERFECT_IV)
        self._n["p4"] += perfect >= 4
        self._n["p5"] += perfect >= 5
        self._n["good"] += grade > GOOD_GRADE
        self._n["top"] += grade >= TOP_GRADE
        if self.on_pokemon is not None:
            try:
                if self.on_pokemon(pk, grade, perfect):
                    self._n["alert"] += 1
                    self._listed.append({"id": pk.get("id"), "speciesId": pk.get("speciesId"), "looktype": pk.get("looktype"),
                                         "name": pk.get("name") or POKEMON_NAMES.get(pk.get("speciesId")) or "",
                                         "grade": round(grade, 2), "shiny": bool(pk.get("shiny")),
                                         "ts": int(time.time() * 1000)})
            except Exception:  # noqa: BLE001 - um aviso que falha nunca pode parar a contagem
                log.exception("aviso de captura falhou")
