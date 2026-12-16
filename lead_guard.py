"""Guarda do Pokémon principal: devolve a liderança a quem a pessoa escolheu quando o JOGO a tira.

Por que isto existe: quando o líder desmaia o próprio jogo coloca outro da equipe em campo (evento `troca`,
"Entrou em campo") e, depois do Revive ou da cura, ninguém devolve o lugar ao principal. A conta seguia
caçando com um Pokémon mais fraco.

Regras (todas explícitas, para nunca trocar o líder sem a pessoa ter pedido):
- O principal é o que a PESSOA escolheu (`lead_id`: o "Pokémon principal" de Automações, ou o clique no cartão
  quando já há um principal). O "Pokémon Foco" que um perfil define sozinho NÃO conta: ele só protege contra wipe.
  (Foi o erro da 6.10.0: o Foco padrão era o primeiro slot do time e, ao relogar, a guarda o punha em campo no
  lugar do Pokémon que a pessoa usava. Ex.: Typhlosion virava Tyranitar.)
- Só age depois de VER o principal em campo nesta conexão e de vê-lo desmaiar: é a troca feita pelo jogo.
  Relogar, reconectar ou trocar à mão no jogo nunca mexem no líder.
- Só pede `team.active` para o principal, vivo, na equipe e usável. Nunca escolhe outro Pokémon.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import TYPE_CHECKING, Callable

import config
from anti_wipe import team_of

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("lead_guard")

SETTLE_S = 3.0      # o principal tem de estar vivo e fora de campo por este tempo antes de pedir a troca
RETRY_S = 20.0      # espera entre duas tentativas
MAX_TRIES = 3       # tentativas por episódio; passando disso, para e avisa (o jogo recusou)


class LeadGuard:
    def __init__(self, conn: "AccountConnection", store: "Store", *,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.conn = conn
        self.store = store
        self._clock = clock
        self._since: float | None = None      # desde quando a condição de devolver está de pé
        self._tries = 0
        self._last_try = float("-inf")
        self._gave_up = False
        self._warned_missing = False
        self._seen = False                    # o principal já esteve em campo nesta conexão
        self._fainted = False                 # e desmaiou: a troca que veio depois foi do jogo
        self.restored = 0                     # quantas vezes devolveu (aparece no log de execução)

    # ------------------------------------------------------------ configuração
    def principal_id(self) -> int | None:
        raw = self.store.get_setting(f"lead_id:{self.conn.acc.index}").strip()
        return int(raw) if raw.isdigit() else None

    def _say(self, text: str) -> None:
        aw = getattr(self.conn, "antiwipe", None)
        if aw is not None:
            aw._say(text)                      # entra no mesmo log de execução do cartão do Foco
        else:
            log.info("[%s] %s", self.conn.acc.name, text)

    def _forget(self) -> None:
        """Conexão nova (ou sem principal): nada do que foi visto antes vale."""
        self._seen = self._fainted = False
        self._reset()

    def _reset(self) -> None:
        self._since = None
        self._tries = 0
        self._last_try = float("-inf")
        self._gave_up = False

    # ------------------------------------------------------------ decisão
    def tick(self) -> int | None:
        """O id do Pokémon a recolocar em campo, ou None se não há nada a fazer agora."""
        from actions_api import can_use          # import tardio: actions_api importa anti_wipe

        c = self.conn
        pid = self.principal_id()
        if pid is None or not c.can_send:
            self._forget()
            return None
        est = c.estado
        mons = team_of(est)
        principal = next((p for p in mons if p.get("id") == pid), None)
        if est.get("activeId") == pid:
            self._seen = True
            self._fainted = principal is not None and (principal.get("hp") or 0) <= 0
            self._reset()
            return None
        if principal is None:
            if not self._warned_missing:
                self._warned_missing = True
                self._say(f"O Pokémon principal (id {pid}) não está na equipe: não vou mexer no líder.")
            self._reset()
            return None
        self._warned_missing = False
        alive = (principal.get("hp") or 0) > 0
        if self._seen and not alive:
            self._fainted = True               # desmaiou depois de ter estado em campo: o jogo escolheu outro
        if not (self._seen and self._fainted):
            self._reset()                      # relogou, ou a pessoa trocou à mão: não é com a guarda
            return None
        busy = bool(est.get("noCentro")) or getattr(c, "tower_busy", False)
        aw = getattr(c, "antiwipe", None)
        if aw is not None and aw.state != "idle":
            busy = True                        # a proteção está levando a conta ao Center ou curando
        if not alive or busy or not can_use(int(est.get("level") or 0), principal):
            self._since = None                 # ainda não dá: o relógio do "estável" recomeça
            if not alive:
                self._tries, self._gave_up = 0, False
            return None
        now = self._clock()
        if self._since is None:
            self._since = now
        if now - self._since < SETTLE_S or now - self._last_try < RETRY_S:
            return None
        if self._tries >= MAX_TRIES:
            if not self._gave_up:
                self._gave_up = True
                self._say(f"O jogo não devolveu {principal.get('nome')} ao posto de líder depois de {MAX_TRIES} "
                          "tentativas. Parei para você olhar (troque pelo cartão se quiser).")
            return None
        self._tries += 1
        self._last_try = now
        current = next((p for p in mons if p.get("id") == est.get("activeId")), None)
        self._say(f"O jogo trocou o líder ({(current or {}).get('nome') or 'outro Pokémon'}): "
                  f"devolvendo o posto ao principal {principal.get('nome')}.")
        return pid

    # ------------------------------------------------------------ execução
    async def run_forever(self) -> None:
        while True:
            try:
                pid = self.tick()
                if pid is not None:
                    await self.conn.hunt._ws.send(json.dumps({"t": "team.active", "pokemonId": pid}))
                    self.restored += 1
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - a guarda nunca derruba a conta
                log.exception("[%s] erro na guarda do principal", self.conn.acc.name)
            await asyncio.sleep(2 if not config.economy_mode() else 4)
