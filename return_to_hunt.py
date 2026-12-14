"""Voltar à hunt ao morrer ou resetar: se a conta cai no Center sem ordem do painel, retoma a última hunt.

O jogo marca `estado["noCentro"]` como verdadeiro quando a conta está no Center. Esperamos alguns
segundos (para não brigar com uma ida ao Center de propósito, como a da luta de boss) e então
pedimos a última hunt pela fila de hunts da conexão (`queue_hunt`), que respeita a trava de combate.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Callable

import config

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("return_to_hunt")


class ReturnToHunt:
    def __init__(self, conn: "AccountConnection", store: "Store", *,
                 clock: Callable[[], float] = time.monotonic, debounce_s: float = 3.0) -> None:
        self.conn = conn
        self.store = store
        self._clock = clock
        self._debounce = debounce_s
        self.last_slug: str | None = None
        self._center_since: float | None = None
        self._fired = False

    def enabled(self) -> bool:
        return self.store.get_flag(f"return_to_hunt:{self.conn.acc.index}")

    def tick(self) -> str | None:
        """Devolve a hunt a retomar (uma única vez por ida ao Center) ou None."""
        est = self.conn.estado
        in_center = bool(est.get("noCentro"))
        if not in_center:
            self._center_since = None
            self._fired = False
            if est.get("huntSlug"):
                self.last_slug = est["huntSlug"]
            return None
        if self._center_since is None:
            self._center_since = self._clock()
        if (self._fired or not self.last_slug
                or not getattr(self.conn, "may_hunt", lambda: True)()
                or not self.enabled()
                or not self.conn.can_send
                or self.conn.boss.busy or self.conn.boss.active()
                or self.conn.pending_hunt is not None
                or self._clock() - self._center_since < self._debounce):
            return None
        self._fired = True
        return self.last_slug

    async def run_forever(self) -> None:
        while True:
            try:
                slug = self.tick()
                if slug:
                    log.info("[%s] voltou ao Center: retomando a hunt %s", self.conn.acc.name, slug)
                    self.conn.queue_hunt(slug)
            except Exception:  # noqa: BLE001 - nunca derruba a conta
                log.exception("[%s] erro em voltar à hunt", self.conn.acc.name)
            await asyncio.sleep(3 if config.economy_mode() else 1)
