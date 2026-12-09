"""Rota de evolução por conta: "ao atingir o nível N, vá para a hunt H", em sequência.

Este módulo tem a regra pura (`decide`) e, mais abaixo, o executor por conta (`RouteRunner`).
O nível que dispara é o do Pokémon ativo; a hunt de destino só vale se o nível dela couber
no nível da conta (`estado["level"]`).
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

import config
from notify import GOLD, RED

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("routes")


@dataclass(frozen=True)
class RouteDecision:
    action: str                      # "none" | "switch" | "blocked"
    step_id: int | None = None
    slug: str | None = None
    skipped: tuple[int, ...] = ()    # degraus anteriores já ultrapassados (marcar como feitos)
    reason: str = ""


def decide(steps: list[dict], pokemon_level: int | None, trainer_level: int,
           hunt_levels: dict[str, int]) -> RouteDecision:
    """Escolhe o degrau a cumprir agora: o ÚLTIMO não feito cujo nível já foi alcançado."""
    if pokemon_level is None:
        return RouteDecision("none")
    reached = [s for s in steps if not s["done"] and s["level"] <= pokemon_level]
    if not reached:
        return RouteDecision("none")
    target = reached[-1]
    skipped = tuple(s["id"] for s in reached[:-1])
    slug = target["slug"]
    if slug not in hunt_levels:
        return RouteDecision("blocked", target["id"], slug, skipped, f"hunt desconhecida: {slug}")
    need = hunt_levels[slug]
    if need > trainer_level:
        return RouteDecision("blocked", target["id"], slug, skipped,
                             f"a hunt {slug} exige nível {need} da conta (a conta está no {trainer_level})")
    return RouteDecision("switch", target["id"], slug, skipped)


@dataclass
class _Attempt:
    step_id: int
    slug: str
    skipped: tuple[int, ...]
    started: float
    failures: int = 0


class RouteRunner:
    """Um por conta. Segue a rota salva: ao atingir o nível de um degrau, pede a troca de hunt
    (`queue_hunt`, que espera a trava de combate e tenta de novo sozinha) e só dá o degrau por
    feito quando o jogo confirma. Falhou duas vezes: avisa no Discord e pausa a rota."""

    def __init__(self, conn: "AccountConnection", store: "Store", *,
                 clock: Callable[[], float] = time.monotonic, confirm_timeout_s: float = 60.0) -> None:
        self.conn = conn
        self.store = store
        self._clock = clock
        self._timeout = confirm_timeout_s
        self._attempt: _Attempt | None = None
        self._blocked: str | None = None
        self._blocked_notified: set[int] = set()

    # ------------------------------------------------------------------ helpers
    @property
    def _key(self) -> str:
        return f"route_enabled:{self.conn.acc.index}"

    def _steps(self) -> list[dict]:
        return self.store.list_route(self.conn.acc.index)

    def _pokemon_level(self) -> int | None:
        pk = self.conn.hunt.active_pokemon()
        lv = pk.get("level") if pk else None
        return int(lv) if isinstance(lv, (int, float)) else None

    def _hunt_levels(self) -> dict[str, int]:
        return {h["slug"]: int(h.get("nivel") or 0) for h in self.conn.hunts
                if isinstance(h, dict) and h.get("slug")}

    def status(self) -> dict:
        nxt = next((s for s in self._steps() if not s["done"]), None)
        pl = self._pokemon_level()
        return {
            "enabled": self.store.get_flag(self._key),
            "next": None if nxt is None else {
                "level": nxt["level"], "slug": nxt["slug"],
                "remaining": None if pl is None else max(0, nxt["level"] - pl)},
            "blocked": self._blocked,
        }

    def reset(self) -> None:
        """Esquece tentativa e avisos em andamento (a rota foi trocada no painel)."""
        self._attempt = None
        self._blocked = None
        self._blocked_notified.clear()

    # ------------------------------------------------------------------- passo
    async def step_once(self) -> None:
        if not self.store.get_flag(self._key) or not self.conn.can_send:
            return
        if self._attempt is not None:
            self._follow_attempt()
            return
        steps = self._steps()
        d = decide(steps, self._pokemon_level(), int(self.conn.estado.get("level") or 0), self._hunt_levels())
        if d.action == "blocked":
            self._blocked = d.reason
            if d.step_id not in self._blocked_notified:
                self._blocked_notified.add(d.step_id)
                self.conn.notifier.send(self.conn.acc.nick, f"⚠️ Rota parada: {d.reason}", GOLD)
            return
        self._blocked = None
        if d.action != "switch":
            return
        s = self.conn.hunt.session
        if s is not None and s.slug == d.slug:      # já está lá (reconexão, troca manual): só dá por feito
            self.store.mark_route_done([*d.skipped, d.step_id])
            return
        self._attempt = _Attempt(d.step_id, d.slug, d.skipped, self._clock())
        self.conn.queue_hunt(d.slug)
        log.info("[%s] rota: indo para %s", self.conn.acc.name, d.slug)

    def _follow_attempt(self) -> None:
        a = self._attempt
        s = self.conn.hunt.session
        if s is not None and s.slug == a.slug:
            self.store.mark_route_done([*a.skipped, a.step_id])
            self._attempt = None
            return
        gave_up = self.conn.pending_hunt is None
        timed_out = self._clock() - a.started > self._timeout
        if not (gave_up or timed_out):
            return
        a.failures += 1
        if a.failures < 2:
            a.started = self._clock()
            self.conn.queue_hunt(a.slug)
            return
        self._attempt = None
        self.store.set_flag(self._key, False)
        self.conn.queue_hunt(None)
        self.conn.notifier.send(self.conn.acc.nick,
                                f"🔴 Rota pausada: o jogo não aceitou a hunt {a.slug}.", RED)

    async def run_forever(self) -> None:
        while True:
            try:
                await self.step_once()
            except Exception:  # noqa: BLE001 - a rota nunca pode derrubar a conta
                log.exception("[%s] erro na rota", self.conn.acc.name)
            await asyncio.sleep(3 if config.economy_mode() else 1)
