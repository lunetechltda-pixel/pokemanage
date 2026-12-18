"""Quem pode mandar a conta caçar, por conta.

Toda automação que troca de hunt passa por `blocker()`:

  * pedido manual (clique no painel) sempre passa, e encerra o que estivesse segurando a conta;
  * perfil de hunt "Nenhum": nada automático caça (só a Prey, que a pessoa liga por vontade própria);
  * pausa por desistência do combate na janela do jogo: nada automático caça até o tempo acabar;
  * Prey ativa: só a própria Prey escolhe a hunt (ela vale mais que o perfil de estratégia).

Tudo fica em `settings`, então sobrevive a reiniciar o app: `hunt_off:{n}`, `huntpause:{n}`, `prey:{n}`,
e o tempo da pausa (global) em `surrender_pause_min`.
"""
from __future__ import annotations

import json
import time
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

DEFAULT_PAUSE_MIN = 3.0
MAX_PAUSE_MIN = 24 * 60.0

OFF_REASON = "Perfil de Hunt: Nenhum. A conta não caça."
PAUSE_REASON = "Pausa manual: você desistiu do combate na janela do jogo."
TOPCATCH_REASON = "Top Catch em andamento: a conta caça as espécies da semana."
CENTER_PAUSE_REASON = "Pausa no Centro Pokémon: a automação espera para você mexer na conta."
DEFAULT_CENTER_PAUSE_MIN = 2.0
PREY_REASON = "A conta está caçando o Pokémon da Prey."


def parse_pause_minutes(raw) -> float:
    """Minutos de pausa ao desistir do combate (0 desliga). Valor ruim = o padrão."""
    try:
        v = float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        return DEFAULT_PAUSE_MIN
    return v if 0 <= v <= MAX_PAUSE_MIN else DEFAULT_PAUSE_MIN


class HuntControl:
    def __init__(self, conn: "AccountConnection", store: "Store", *, clock: Callable[[], float] = time.time) -> None:
        self.conn, self.store, self.clock = conn, store, clock
        # Lidos uma vez e mantidos na memória: blocker() é chamado a cada volta das automações.
        self._off = store.get_flag(self._key("hunt_off"))
        self._pause = self._json("huntpause")
        self._prey = self._json("prey")
        self.topcatch_on = False          # uma run do Top Catch está em andamento (não é gravado: some ao reiniciar)
        self.topcatch_over_prey = False   # regra da agenda da Prey: o Top Catch pode rodar com a Prey ativa (a Prey espera)

    def _key(self, name: str) -> str:
        return f"{name}:{self.conn.acc.index}"

    def _json(self, name: str) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key(name)) or "{}")
        except ValueError:
            return {}
        return raw if isinstance(raw, dict) else {}

    def _save(self, name: str, value: dict) -> None:
        self.store.set_setting(self._key(name), json.dumps(value) if value else "")

    # ------------------------------------------------------------ perfil "Nenhum"
    @property
    def off(self) -> bool:
        return self._off

    def set_off(self, on: bool) -> None:
        self._off = bool(on)
        self.store.set_flag(self._key("hunt_off"), self._off)

    # ------------------------------------------------------------ pausa manual
    def pause_minutes(self) -> float:
        return parse_pause_minutes(self.store.get_setting("surrender_pause_min") or DEFAULT_PAUSE_MIN)

    def center_pause_minutes(self) -> float:
        return parse_pause_minutes(self.store.get_setting("center_pause_min") or DEFAULT_CENTER_PAUSE_MIN)

    def pause(self, resume_slug: str | None, *, center: bool = False) -> bool:
        """Começa (ou renova) a pausa. False se a pausa está desligada (0 minutos). `center`: a pessoa foi ao Centro
        Pokémon, pausa curta (2 min) para mexer na Torre ou no Depot com calma."""
        minutes = self.center_pause_minutes() if center else self.pause_minutes()
        if minutes <= 0:
            return False
        keep = resume_slug or self._pause.get("resume")      # desistiu de novo durante a pausa
        until = self.clock() + minutes * 60
        if self._pause.get("kind") == "desistir" and center and self._pause.get("until", 0) > until:
            return True                                      # a pausa de desistência é maior: fica ela
        self._pause = {"until": until, "resume": keep, "kind": "centro" if center else "desistir"}
        self._save("huntpause", self._pause)
        return True

    def pause_left(self) -> int:
        """Segundos que faltam (0 = sem pausa)."""
        until = self._pause.get("until")
        if not isinstance(until, (int, float)):
            return 0
        return max(0, int(round(until - self.clock())))

    @property
    def paused(self) -> bool:
        return self.pause_left() > 0

    def pause_kind(self) -> str | None:
        """"centro" (foi ao Centro Pokémon) ou "desistir" (desistiu do combate) enquanto há pausa."""
        return self._pause.get("kind", "desistir") if self.paused else None

    def pause_until_ms(self) -> int | None:
        """Hora (ms) em que a pausa acaba, ou None. Fixa durante a pausa: o painel faz a contagem."""
        return int(self._pause["until"] * 1000) if self.paused else None

    def pause_expired(self) -> bool:
        return bool(self._pause) and not self.paused

    def resume(self) -> str | None:
        """Encerra a pausa e devolve a hunt em que a conta estava antes dela."""
        slug = self._pause.get("resume")
        self._pause = {}
        self._save("huntpause", self._pause)
        return slug

    # ------------------------------------------------------------ Prey
    @property
    def prey(self) -> dict:
        return dict(self._prey)

    @property
    def prey_on(self) -> bool:
        return bool(self._prey.get("on"))

    def set_prey(self, value: dict) -> None:
        self._prey = dict(value or {})
        self._save("prey", self._prey)

    # ------------------------------------------------------------ portão
    def blocker(self, source: str = "auto") -> str | None:
        """Por que `source` ("auto", "prey" ou "manual") não pode trocar a hunt agora; None se pode."""
        if source == "manual":
            return None
        if self.paused:
            return CENTER_PAUSE_REASON if self._pause.get("kind") == "centro" else PAUSE_REASON
        if source == "prey":
            return None
        if self.prey_on and not (source == "topcatch" and self.topcatch_over_prey):
            return PREY_REASON
        if source == "topcatch":
            return None
        if self.topcatch_on:
            return TOPCATCH_REASON
        if self._off:
            return OFF_REASON
        return None

    def manual(self) -> None:
        """O usuário escolheu uma hunt no painel: isso vale mais que "Nenhum", pausa e Prey."""
        if self._off:
            self.set_off(False)
        if self._pause:
            self.resume()
        if self.prey_on:
            self.set_prey({**self._prey, "on": False})
