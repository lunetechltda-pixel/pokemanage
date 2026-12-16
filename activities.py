"""Executa, por conta, as atividades que não tinham automação: resgatar o Passe e lutar contra o boss.

(Torre e Raid ficam no tower_raid.py; PvP, no pvp.py.)

O boss luta até `perDay` vezes por dia de rotação (vira às 18h), uma luta de cada vez, e nunca gasta os
Boss Tokens que o jogador mandou guardar nem o token reservado para o Raid. Se a Torre do dia ainda não
aconteceu, espera ela primeiro. Configuração em `settings`: `activities:{n}`; contagem do dia em `bossday:{n}`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

from boss import TOKEN_ID, next_rotation_ms

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("activities")

CHECK_S = 20.0
PASS_RETRY_S = 15 * 60          # o jogo ainda não confirmou (ou recusou): não insiste antes disso
BOSS_GAP_S = 60                 # entre o fim de uma luta e o começo da outra
TOWER_GRACE_S = 15 * 60         # quanto o boss espera uma Torre que já passou da hora e não entrou


class Activities:
    def __init__(self, conn: "AccountConnection", store: "Store", *, clock: Callable[[], float] = time.time) -> None:
        self.conn, self.store, self.clock = conn, store, clock
        self.events: deque[dict] = deque(maxlen=50)
        self._claimed_at = float("-inf")
        self._fought_at = float("-inf")
        self._warned: tuple | None = None

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(f"activities:{self.conn.acc.index}") or "{}")
        except ValueError:
            raw = {}
        boss = raw.get("boss") if isinstance(raw.get("boss"), dict) else {}
        return {"pass": bool(raw.get("pass")),
                "boss": {"on": bool(boss.get("on")), "key": str(boss.get("key") or ""),
                         "perDay": int(boss.get("perDay") or 1), "keepTokens": int(boss.get("keepTokens") or 0)}}

    def _log(self, text: str) -> None:
        self.events.append({"ts": int(self.clock() * 1000), "text": text})

    def _done_today(self, day: int) -> int:
        try:
            raw = json.loads(self.store.get_setting(f"bossday:{self.conn.acc.index}") or "{}")
        except ValueError:
            return 0
        return int(raw.get("done") or 0) if raw.get("day") == day else 0

    def card(self) -> dict:
        cfg = self.config()
        boss = cfg["boss"]
        today = next_rotation_ms(self.clock() * 1000)
        return {"pass": cfg["pass"],
                "boss": {"key": boss["key"], "done": self._done_today(today), "perDay": boss["perDay"]}
                if boss["on"] else None}

    # ------------------------------------------------------------ passos
    async def tick(self) -> None:
        if not self.conn.can_send:
            return
        cfg = self.config()
        if cfg["pass"]:
            await self._pass_step()
        if cfg["boss"]["on"]:
            self._boss_step(cfg["boss"])

    async def _pass_step(self) -> None:
        now = self.clock()
        if now - self._claimed_at < PASS_RETRY_S or self.conn.pass_status() != "ok":
            return
        self._claimed_at = now
        await self.conn.claim_pass()
        self._log("Passe de Batalha: resgate do dia pedido.")

    def _busy(self) -> bool:
        c = self.conn
        return bool(c.tower_busy or c.boss.busy or c.boss.arena
                    or getattr(getattr(c, "antiwipe", None), "state", "idle") != "idle")

    def _tower_first(self) -> bool:
        tower = getattr(self.conn, "towerraid", None)
        if tower is None:
            return False
        next_run = tower.schedule()
        if next_run["state"] in ("agendada", "andamento"):
            return True
        return next_run["state"] == "pendente" and self.clock() - (next_run["at"] or 0) / 1000 < TOWER_GRACE_S

    def keep_for(self, item_id: int) -> int:
        """Quantas unidades de `item_id` o Boss e o Raid precisam que fiquem na mochila (só o Boss Token)."""
        if item_id != TOKEN_ID:
            return 0
        boss = self.config()["boss"]
        return boss["keepTokens"] + self._raid_reserve()        # a pessoa mandou guardar: vale com o Boss ligado ou não

    def _raid_reserve(self) -> int:
        tower = getattr(self.conn, "towerraid", None)
        cfg = tower.config() if tower is not None else {}
        if not (cfg.get("raid") and cfg.get("keepRaidToken")):
            return 0
        enrolled = ((self.conn.boss.raid or {}).get("eu") or {}).get("inscrito")
        return 0 if enrolled else 1

    def _boss_step(self, boss: dict) -> None:
        control = getattr(self.conn, "control", None)
        if control is not None and control.paused:
            return                      # pausa manual: não começa luta enquanto a pessoa mexe na conta
        now = self.clock()
        day = next_rotation_ms(now * 1000)       # muda às 18h; identifica o dia
        done = self._done_today(day)
        if done >= boss["perDay"] or now - self._fought_at < BOSS_GAP_S or self._busy() or self._tower_first():
            return
        card = next((b for b in self.conn.boss_playable if b.get("key") == boss["key"]), None)
        if card is None:
            return self._warn(day, "Boss: o escolhido não está disponível nesta conta.")
        if int(self.conn.estado.get("level") or 0) < int(card.get("minNivelTreinador") or 0):
            return self._warn(day, f"Boss: {card.get('nome') or boss['key']} pede nível {card.get('minNivelTreinador')}.")
        entry = card.get("entrada") or {}
        item, qty = int(entry.get("itemId") or TOKEN_ID), int(entry.get("qtd") or 1)
        keep = boss["keepTokens"] + (self._raid_reserve() if item == TOKEN_ID else 0)
        have = int((self.conn.estado.get("items") or {}).get(str(item), 0) or 0)
        if have - keep < qty:
            return self._warn(day, f"Boss: não há Boss Token sobrando (tem {have}, guardando {keep}).")
        self.conn.boss.start(boss["key"])
        self._fought_at = now
        self.store.set_setting(f"bossday:{self.conn.acc.index}", json.dumps({"day": day, "done": done + 1}))
        self._log(f"Boss: luta {done + 1} de {boss['perDay']} contra {card.get('nome') or boss['key']}.")

    def _warn(self, day: int, text: str) -> None:
        if self._warned != (day, text):
            self._warned = (day, text)
            self._log(text)

    async def run_forever(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                log.exception("[acc%s] falha nas atividades", self.conn.acc.index)
            await asyncio.sleep(CHECK_S)
