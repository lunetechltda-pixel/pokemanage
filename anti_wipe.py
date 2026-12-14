"""Proteção contra wipe: quando o Pokémon Foco morre, o time fraco não entra para morrer em cadeia.

Dois modos, por conta (guardados em `settings`: `focus_id:{n}` e `antiwipe_mode:{n}`):
  * "revive": liga o Revive automático do jogo e espera o Foco voltar. Se ele não voltar a tempo
    (o jogo trocou por um Pokémon fraco), recua ao Center, como no modo "center".
  * "center": ao morrer o Foco, vai ao Center, cura o time e volta para a mesma hunt.

`tick()` só decide (devolve o nome da ação); `run_forever()` executa. Cada passo vai para `events`,
o log de execução mostrado no painel.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

import config

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("anti_wipe")

MODES = ("off", "revive", "center")
HEAL_WAIT_S = 8.0       # depois de mandar curar, quanto esperar o HP do Foco voltar
REVIVE_CHECK_S = 5.0    # de quanto em quanto tempo conferir se o Revive automático está ligado


def team_of(estado: dict) -> list[dict]:
    """Os Pokémons da equipe (os que têm slot), em ordem de slot."""
    mons = [p for p in (estado.get("pokemons") or []) if isinstance(p, dict) and p.get("slot") is not None]
    mons.sort(key=lambda p: p.get("slot"))
    return mons


def pokemon_view(p: dict) -> dict:
    from sprite_outfit import look_of

    return {"id": p.get("id"), "name": p.get("nome"), "level": p.get("level") or 0,
            "hp": p.get("hp") or 0, "maxHp": p.get("maxHp") or 0, "shiny": bool(p.get("shiny")),
            "looktype": look_of(p)}


class AntiWipe:
    def __init__(self, conn: "AccountConnection", store: "Store", *,
                 clock: Callable[[], float] = time.monotonic, grace_s: float = 3.0, retry_s: float = 4.0) -> None:
        self.conn = conn
        self.store = store
        self._clock = clock
        self._grace = grace_s
        self._retry = retry_s
        self.state = "idle"          # idle | waiting | going | healing
        self._since = 0.0
        self._gave_up = False
        self._halt = False           # falhou nesta morte: não insiste até o Foco voltar a viver
        self._missing_warned = False
        self._last_revive_check = -1e9
        self.resume_slug: str | None = None
        self.events: deque[dict] = deque(maxlen=50)

    # ------------------------------------------------------------ configuração
    def focus_id(self) -> int | None:
        raw = self.store.get_setting(f"focus_id:{self.conn.acc.index}").strip()
        return int(raw) if raw.isdigit() else None

    def mode(self) -> str:
        m = self.store.get_setting(f"antiwipe_mode:{self.conn.acc.index}").strip()
        return m if m in MODES else "off"

    def card(self) -> dict | None:
        """O que o card da conta mostra: o Foco, o modo e o passo da proteção. None sem Foco."""
        fid = self.focus_id()
        if fid is None:
            return None
        p = self._focus()
        base = pokemon_view(p) if p else {"id": fid, "name": None, "level": 0, "hp": 0, "maxHp": 0, "shiny": False, "looktype": None}
        return {**base, "inTeam": p is not None, "mode": self.mode(), "state": self.state}

    def _say(self, text: str) -> None:
        self.events.append({"ts": time.time(), "text": text})
        log.info("[%s] %s", self.conn.acc.name, text)

    def _focus(self) -> dict | None:
        fid = self.focus_id()
        return next((p for p in self.conn.estado.get("pokemons") or [] if isinstance(p, dict) and p.get("id") == fid), None)

    # ------------------------------------------------------------ frames (só para o log)
    def handle_frame(self, msg: dict) -> None:
        if msg.get("t") != "batalha":
            return
        for ev in msg.get("ev", []):
            k, who = ev.get("k"), ev.get("quem")
            if k == "morte" and who not in (None, "selvagem") and not ev.get("safari"):
                self._say(f"{ev.get('nome') or 'Pokémon da equipe'} desmaiou.")
            elif k == "troca":
                self._say(f"Entrou em campo: {ev.get('nome') or ev.get('id')}.")
            elif k == "revive":
                self._say("O jogo usou Revive.")
            elif k == "centro" and ev.get("motivo") == "morte":
                self._say("O jogo mandou a conta ao Center.")

    def _out_of_revive(self) -> bool:
        """Sem nenhum Revive (205) nem Max Revive (206) não adianta esperar o jogo reviver."""
        items = self.conn.estado.get("items")
        return isinstance(items, dict) and not (items.get("205") or items.get("206"))

    # ------------------------------------------------------------ decisão
    def tick(self) -> str | None:
        mode, fid = self.mode(), self.focus_id()
        if mode == "off" or fid is None or not self.conn.can_send:
            self.state, self._gave_up = "idle", False
            return None
        focus = self._focus()
        if focus is None:
            if not self._missing_warned:
                self._missing_warned = True
                self._say(f"O Pokémon Foco (id {fid}) não está na equipe: proteção parada.")
            return None
        self._missing_warned = False
        est, now = self.conn.estado, self._clock()
        hp = focus.get("hp")
        dead = hp is not None and hp <= 0
        in_center = bool(est.get("noCentro"))
        if not dead:
            self._halt = False

        if self.state == "idle":
            if not dead:
                if not in_center and est.get("huntSlug"):
                    self.resume_slug = est["huntSlug"]
                if mode == "revive" and not (est.get("automation") or {}).get("autoRevive") \
                        and now - self._last_revive_check >= REVIVE_CHECK_S:
                    self._last_revive_check = now
                    self._say("Ligando o Revive automático do jogo.")
                    return "enable_revive"
                return None
            if self._halt:
                return None
            self._since, self._gave_up = now, False
            if in_center:
                self.state = "healing"
                self._say("O Foco morreu e a conta já está no Center: curando.")
                return "heal"
            if mode == "center" or self._out_of_revive():
                self.state = "going"
                self._say("O Foco morreu: voltando ao Center." if mode == "center"
                          else "O Foco morreu e não há Revive na mochila: voltando ao Center na hora.")
                return "go_center"
            self.state = "waiting"
            self._say("O Foco morreu: esperando o Revive do jogo.")
            return None

        if self.state == "waiting":
            if not dead:
                self.state = "idle"
                self._say("O Foco voltou (Revive).")
                return None
            if now - self._since >= self._grace:
                self.state, self._since = "going", now
                self._say("O Revive não trouxe o Foco de volta: recuando ao Center para não perder o time fraco.")
                return "go_center"
            return None

        if self.state == "going":
            if in_center:
                self.state, self._since = "healing", now
                self._say("Chegou ao Center: curando o time.")
                return "heal"
            if not self._gave_up and now - self._since >= self._retry:
                self._gave_up = True
                self._say("Ainda em combate: desistindo da luta para chegar ao Center.")
                return "give_up"
            return None

        if self.state == "healing":
            if not dead:
                self.state = "idle"
                slug = self.resume_slug
                if slug:
                    self._say(f"Time curado: voltando para a hunt {slug}.")
                    return f"resume:{slug}"
                self._say("Time curado. Não sei qual era a hunt, então fico no Center.")
                return None
            if now - self._since >= HEAL_WAIT_S:
                self.state, self._halt = "idle", True
                self._say("A cura não devolveu o HP do Foco: parei para você olhar.")
            return None
        return None

    # ------------------------------------------------------------ execução
    async def _do(self, action: str) -> None:
        c = self.conn
        if action == "enable_revive":
            await c.set_automation({"autoRevive": True})
        elif action == "go_center":
            await c.hunt.go_to_center()
        elif action == "give_up":
            await c.hunt._ws.send(json.dumps({"t": "centro.desistir"}))
        elif action == "heal":
            await c.hunt._ws.send(json.dumps({"t": "centro.curar"}))
        elif action.startswith("resume:"):
            c.queue_hunt(action.split(":", 1)[1])

    async def run_forever(self) -> None:
        while True:
            try:
                action = None if getattr(self.conn, "tower_busy", False) else self.tick()
                if action:
                    await self._do(action)
            except Exception as e:  # noqa: BLE001 - nunca derruba a conta
                log.exception("[%s] erro na proteção anti-wipe", self.conn.acc.name)
                self._say(f"Erro na proteção: {type(e).__name__}")
            await asyncio.sleep(1 if not config.economy_mode() else 2)
