"""Modo Auto-Pokédex: caça, um por um, as espécies que a conta ainda não capturou.

A lista vai da hunt de menor nível para a de maior, só com o que o nível da conta libera. Se o time
desmaia no alvo, ou passa SKIP_NO_KILL_S sem derrubar nenhum selvagem, o alvo é pulado neste ciclo e a
conta segue para o próximo. Acabada a lista, o ciclo recomeça pelo mais fraco que ainda falta.

Roda no motor (não depende da tela aberta). `tick()` só decide a hunt; `run_forever()` pede a troca pela
fila de hunt da conexão. Capturadas e puladas ficam em `settings`: `pokedex:{n}` (JSON).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

import config
from game_data import POKEMON_NAMES

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("pokedex_hunt")

SKIP_NO_KILL_S = 4 * 60     # sem derrubar nenhum selvagem por isto: o time não aguenta o alvo
ASK_AGAIN_S = 15            # não repete o pedido de troca antes disso
VARIANT_ID = 10_000         # ids daqui para cima são variantes de Outland, fora da Pokédex


def wild_species(hunts: list, level: int) -> list[dict]:
    """Espécies que aparecem nas hunts liberadas para o nível, da mais acessível para a mais forte.
    Cada uma com a hunt onde procurar: a de menor nível e, no empate, onde ela mais aparece."""
    best: dict[int, tuple] = {}
    for h in hunts:
        if not isinstance(h, dict) or not h.get("slug") or int(h.get("nivel") or 0) > level:
            continue
        spawns = [e for e in h.get("especies") or [] if isinstance(e, dict) and e.get("pokeId")]
        total = sum(float(e.get("pontos") or 1) for e in spawns)
        for e in spawns:
            pid = int(e["pokeId"])
            name = e.get("nome") or POKEMON_NAMES.get(pid)
            if pid >= VARIANT_ID or not name:
                continue
            rank = (int(h.get("nivel") or 0), -float(e.get("pontos") or 1) / total)
            if pid not in best or rank < best[pid][0]:
                best[pid] = (rank, {"pokeId": pid, "name": str(name), "level": rank[0], "slug": h["slug"]})
    return [entry for _, entry in sorted(best.values(), key=lambda b: (b[1]["level"], b[1]["pokeId"]))]


class PokedexHunter:
    LABEL = "Auto-Pokédex"

    def __init__(self, conn: "AccountConnection", store: "Store", *,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.conn, self.store, self.clock = conn, store, clock
        self.events: deque[dict] = deque(maxlen=50)
        self.target: dict | None = None
        self._arrived: float | None = None      # quando chegou na hunt do alvo
        self._last_kill = 0.0
        self._died = False
        self._asked = ("", float("-inf"))
        self._done_said = False

    # ------------------------------------------------------------ estado guardado
    @property
    def _key(self) -> str:
        return f"pokedex:{self.conn.acc.index}"

    def _state(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        return {k: [int(i) for i in raw.get(k) or []] for k in ("caught", "skipped")}

    def _save(self, state: dict) -> None:
        self.store.set_setting(self._key, json.dumps(state))

    def _log(self, text: str) -> None:
        self.events.append({"ts": int(time.time() * 1000), "text": text})
        log.info("[%s] %s", self.conn.acc.name, text)

    # ------------------------------------------------------------ Pokédex
    def active(self) -> bool:
        mode = getattr(self.conn, "huntmode", None)
        return mode is not None and mode.config()["mode"] == "pokedex"

    def species(self) -> list[dict]:
        return wild_species(self.conn.hunts, int(self.conn.estado.get("level") or 0))

    def missing(self) -> list[dict]:
        dex = self.conn.estado.get("pokedex") or {}
        caught = set(self._state()["caught"])
        return [s for s in self.species()
                if s["pokeId"] not in caught and not (dex.get(str(s["pokeId"])) or {}).get("c")]

    def wants(self, name: str | None) -> bool:
        """Vale jogar bola neste selvagem? Só no que ainda falta."""
        key = str(name or "").strip().casefold()
        return any(s["name"].casefold() == key for s in self.missing())

    def on_caught(self, name: str | None) -> None:
        key = str(name or "").strip().casefold()
        ids = [s["pokeId"] for s in self.species() if s["name"].casefold() == key]
        if ids:
            state = self._state()
            state["caught"] = sorted(set(state["caught"]) | set(ids))
            self._save(state)

    def card(self) -> dict | None:
        if not self.active():
            return None
        return {"target": self.target["name"] if self.target else None,
                "missing": len(self.missing()), "skipped": len(self._state()["skipped"])}

    # ------------------------------------------------------------ frames
    def handle_frame(self, msg: dict) -> None:
        if self.target is None or self._arrived is None or msg.get("t") != "batalha":
            return
        for ev in msg.get("ev", []):
            k, who = ev.get("k"), ev.get("quem")
            if k == "morte" and who == "selvagem":
                self._last_kill = self.clock()
            elif (k == "morte" and who is not None and not ev.get("safari")) \
                    or (k == "centro" and ev.get("motivo") == "morte"):
                self._died = True

    # ------------------------------------------------------------ decisão
    def _skip(self, why: str) -> None:
        """Pula o alvo e tudo o que mora na mesma hunt (é a hunt que o time não aguenta)."""
        target = self.target
        state = self._state()
        same = {s["pokeId"] for s in self.species() if s["slug"] == target["slug"]}
        state["skipped"] = sorted(set(state["skipped"]) | same)
        self._save(state)
        self._log(f"{self.LABEL}: pulando {target['name']} neste ciclo ({why}).")
        self.target = None

    def _done_text(self, target: dict) -> str:
        return f"{self.LABEL}: {target['name']} capturado."

    def _pick(self) -> dict | None:
        missing = self.missing()
        if not missing:
            if not self._done_said:
                self._done_said = True
                self._log("Auto-Pokédex: Pokédex completa nas hunts liberadas para o seu nível.")
            return None
        self._done_said = False
        state = self._state()
        todo = [s for s in missing if s["pokeId"] not in state["skipped"]]
        if not todo:
            state["skipped"] = []
            self._save(state)
            self._log("Auto-Pokédex: fim da lista. Recomeçando pelo mais fraco que ainda falta.")
            todo = missing
        self._log(f"Auto-Pokédex: caçando {todo[0]['name']} ({len(missing)} faltando).")
        return todo[0]

    def tick(self) -> str | None:
        """Devolve a hunt para onde ir agora, ou None."""
        c = self.conn
        if not self.active():
            self.target = None
            return None
        boss = getattr(c, "boss", None)
        if not c.can_send or c.tower_busy or (boss is not None and (boss.busy or boss.active())):
            self._arrived = None
            return None
        now, in_center = self.clock(), bool(c.estado.get("noCentro"))
        if self.target and self.target["pokeId"] not in {s["pokeId"] for s in self.missing()}:
            self._log(self._done_text(self.target))
            self.target = None
        if self.target and self._died:
            self._skip("o time desmaiou")
        elif self.target and self._arrived is not None and not in_center \
                and now - max(self._arrived, self._last_kill) > SKIP_NO_KILL_S:
            self._skip("sem conseguir derrubar nenhum")
        if self.target is None:
            self._arrived, self._died = None, False
            self.target = self._pick()
            if self.target is None:
                return None
        slug = self.target["slug"]
        # A proteção do principal e o "voltar à hunt" têm de voltar para o alvo atual, não para o que matou.
        antiwipe, returner = getattr(c, "antiwipe", None), getattr(c, "return_to_hunt", None)
        if antiwipe is not None:
            antiwipe.resume_slug = slug
        if returner is not None:
            returner.last_slug = slug
        if getattr(antiwipe, "state", "idle") != "idle":
            return None
        session = c.hunt.session
        current = None if in_center else (session.slug if session else c.estado.get("huntSlug"))
        if current == slug:
            if self._arrived is None:
                self._arrived = now
            return None
        self._arrived = None
        if c.pending_hunt == slug or (self._asked[0] == slug and now - self._asked[1] < ASK_AGAIN_S):
            return None
        self._asked = (slug, now)
        return slug

    async def run_forever(self) -> None:
        self._arrived = None
        while True:
            try:
                slug = self.tick()
                if slug:
                    self.conn.queue_hunt(slug)
            except Exception:  # noqa: BLE001 - nunca derruba a conta
                log.exception("[%s] erro no modo %s", self.conn.acc.name, self.LABEL)
            await asyncio.sleep(3 if config.economy_mode() else 1)
