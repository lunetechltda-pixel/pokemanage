"""Vigia anti-travamento: tira a conta do Centro Pokémon e reenvia a hunt quando ela para de render.

Age só em conta que deveria estar caçando (hunt no perfil, modo automático, rota, "voltar à hunt" ou Prey):
  * no Centro por mais de CENTER_GRACE_S (tempo de curar);
  * fora do Centro, mais de IDLE_S sem abate (XP e ouro parados) e sem nenhum golpe. Havendo golpes a conta
    está lutando: reenviar a hunt recomeçaria a luta.
Não age com "Nenhum", pausa por desistência, ida ao Centro a pedido, Torre, Boss, anti-wipe ou conta offline.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import TYPE_CHECKING, Callable

import config

if TYPE_CHECKING:
    from connection import AccountConnection

log = logging.getLogger("anti_stuck")

IDLE_S = 45.0
CENTER_GRACE_S = 10.0


class AntiStuck:
    def __init__(self, conn: "AccountConnection", *, clock: Callable[[], float] = time.monotonic) -> None:
        self.conn, self.clock = conn, clock
        self.reset()

    def reset(self) -> None:
        """Começa a contar de novo (ao conectar, ou depois de um tempo em que não dava para caçar)."""
        self._idle_from = self.clock()
        self._center_since: float | None = None
        self._last_forced = float("-inf")
        self._tries = 0

    # ------------------------------------------------------------ o que a conta deveria estar caçando
    def _automation_on(self) -> bool:
        c = self.conn
        if c.acc.hunt_slug:
            return True
        if c.huntmode is not None and c.huntmode.config()["mode"] != "off":
            return True
        store = c.control.store
        return any(store.get_flag(f"{name}:{c.acc.index}") for name in ("route_enabled", "return_to_hunt"))

    def target(self) -> tuple[str, str] | None:
        """(hunt, quem pede) ou None se a conta não deve ser puxada para caçar agora."""
        c = self.conn
        control = c.control
        if control is None or not c.can_send or c.center_hold or c.pending_center:
            return None
        source = "prey" if control.prey_on else "auto"
        if control.blocker(source) is not None:
            return None
        if c.tower_busy or c.boss.busy or c.boss.active():
            return None
        if getattr(c.antiwipe, "state", "idle") != "idle":
            return None
        if source == "prey":
            slug = c.prey.target_slug() if c.prey is not None else None
        elif self._automation_on():
            session = c.hunt.session
            slug = ((session.slug if session else None) or c.estado.get("huntSlug") or c.acc.hunt_slug
                    or getattr(c.return_to_hunt, "last_slug", None))
        else:
            slug = None
        return (slug, source) if slug else None

    # ------------------------------------------------------------ decisão
    def tick(self) -> str | None:
        """A hunt a forçar agora, ou None. Devolve uma vez por janela de espera."""
        now = self.clock()
        found = self.target()
        if found is None:
            self._idle_from, self._center_since = now, None
            return None
        if self.conn.pending_hunt is not None:
            return None                          # a fila já está cuidando disso
        if self.conn.estado.get("noCentro"):
            if self._center_since is None:
                self._center_since = now
            forced_here = self._last_forced >= self._center_since
            since, limit = (self._last_forced, IDLE_S) if forced_here else (self._center_since, CENTER_GRACE_S)
        else:
            self._center_since = None
            since, limit = max(self.conn.hunt.last_progress_at, self._idle_from, self._last_forced), IDLE_S
            if self.conn.hunt.last_progress_at > self._last_forced:
                self._tries = 0
        if now - since < limit:
            return None
        self._last_forced = now
        self._tries += 1
        return found[0]

    def _fainted(self) -> bool:
        pk = self.conn.hunt.active_pokemon()
        hp = pk.get("hp") if pk else None
        return isinstance(hp, (int, float)) and hp <= 0

    async def step(self) -> None:
        slug = self.tick()
        if not slug:
            return
        c = self.conn
        in_center = bool(c.estado.get("noCentro"))
        # Só a primeira tentativa de cada travamento vai ao log em aviso, para não encher o arquivo.
        log.log(logging.WARNING if self._tries == 1 else logging.DEBUG,
                "[%s] parada %s: reenviando a hunt %s", c.acc.name,
                "no Centro Pokémon" if in_center else f"há {IDLE_S:.0f}s sem abate nem golpe", slug)
        if in_center and self._fainted() and c.hunt._ws is not None:
            await c.hunt._ws.send(json.dumps({"t": "centro.curar"}))
        found = self.target()
        if found:
            c.force_hunt(found[0], found[1])

    async def run_forever(self) -> None:
        self.reset()
        while True:
            try:
                await self.step()
            except Exception as e:  # noqa: BLE001 - conexão caiu no envio: a próxima volta tenta
                log.warning("[%s] vigia anti-travamento: %s", self.conn.acc.name, type(e).__name__)
            await asyncio.sleep(5 if config.economy_mode() else 2)
