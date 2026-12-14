"""Raid semanal e Torre diária no automático, por conta.

Raid: inscreve a conta quando as inscrições abrem (gasta 1 Bronze Boss Token), com as mesmas checagens do botão manual.
Torre: uma vez por dia da Torre (que reseta às 18:00), a partir do horário escolhido (HH:MM, mais um atraso
aleatório de 0 a `jitter` min). Se o app estava fechado na hora, entra assim que abrir, até 1 h antes do reset.
Faltando Boss Token, `onShortage` decide:
  skip  não entra (padrão) e avisa no log
  max   entra no andar mais alto que o saldo paga
  buy   compra os tokens mais baratos do Market, em ouro, até `maxTokenPrice` cada, e entra no andar-alvo
Ao limpar um andar com escolha, responde a opção padrão do jogo
(cura no andar de chefe, dano nos demais). Com a Torre em andamento a conta fica "ocupada": a fila de hunt e a
proteção anti-wipe esperam, para ninguém tirar a conta da Torre.

Reserva de token: com "guardar token do Raid" ligado e o Raid ligado, a Torre nunca usa o último token.
Config em `settings`: `towerraid:{n}` (JSON). Tudo o que faz vai para `events`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

from market_buy import buy_cheapest
from tasks import dropped

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("tower_raid")

TOKEN_ID = 70000
TARGETS = (10, 20, 30, 40, 50, 60, 100)
JITTER_MAX_S = 20 * 60
BUSY_MAX_S = 2 * 3600       # trava de segurança: a Torre nunca segura a conta mais que isso
CHECK_S = 15.0
INFO_EVERY_S = 30.0
DEFAULT_CHOICE = {"chefe": "cura", "comum": "dano"}
RESET_HOUR = 18             # a Torre do jogo libera uma nova entrada às 18:00
DAY_S = 86400
LATE_CUTOFF_S = 23 * 3600   # atrasada, não entra na última hora antes do reset
LATE_GRACE_S = 3600         # a não ser que o próprio horário escolhido caia nessa última hora
SHORTAGE = ("skip", "max", "buy")
BUY_RETRY_S = 300           # entre duas tentativas de compra
ARRIVAL_WAIT_S = 900        # tempo que o token comprado pode levar para aparecer no inventário


def tower_cost(target: int) -> int:
    return 10 if target == 100 else target // 10


def tower_day_start(now: float) -> float:
    """O reset das 18:00 que abriu o dia da Torre em que `now` está."""
    lt = time.localtime(now)
    reset = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, RESET_HOUR, 0, 0, 0, 0, -1))
    if now < reset:
        reset = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - 1, RESET_HOUR, 0, 0, 0, 0, -1))
    return reset


def _int_in(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


class TowerRaid:
    def __init__(self, conn: "AccountConnection", store: "Store", *, clock: Callable[[], float] = time.time,
                 rng: random.Random | None = None) -> None:
        self.conn, self.store, self.clock = conn, store, clock
        self.rng = rng or random.Random()
        self.events: deque[dict] = deque(maxlen=50)
        self.info: dict | None = None
        self.jitter_s = 0
        self._jitter_day = ""
        self._entered_day = ""
        self._entered_at = 0.0
        self._info_at = 0.0
        self._pending: list[dict] = []
        self._warned: tuple[str, str] = ("", "")
        self._buy_at = float("-inf")
        self._arriving = (0, 0.0)          # (saldo esperado depois da compra, até quando esperar)

    # ------------------------------------------------------------ config
    @property
    def _key(self) -> str:
        return f"towerraid:{self.conn.acc.index}"

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        price = raw.get("maxTokenPrice")
        return {"raid": bool(raw.get("raid")), "tower": bool(raw.get("tower")),
                "target": raw.get("target") if raw.get("target") in TARGETS else 10,
                "hour": raw["hour"] if _int_in(raw.get("hour"), 0, 23) else RESET_HOUR,
                "minute": raw["minute"] if _int_in(raw.get("minute"), 0, 59) else 0,
                "jitter": raw["jitter"] if _int_in(raw.get("jitter"), 0, JITTER_MAX_S // 60) else JITTER_MAX_S // 60,
                "keepRaidToken": raw.get("keepRaidToken", True) is not False,
                "onShortage": raw.get("onShortage") if raw.get("onShortage") in SHORTAGE else "skip",
                "maxTokenPrice": price if _int_in(price, 0, 10**12) else 0}

    def configure(self, **patch) -> None:
        cfg = {**self.config(), **patch}
        if cfg["target"] not in TARGETS:
            raise ValueError("O andar-alvo da Torre deve ser 10, 20, 30, 40, 50, 60 ou 100.")
        if not _int_in(cfg["hour"], 0, 23):
            raise ValueError("A hora vai de 0 a 23.")
        if not _int_in(cfg["minute"], 0, 59):
            raise ValueError("Os minutos vão de 0 a 59.")
        if not _int_in(cfg["jitter"], 0, JITTER_MAX_S // 60):
            raise ValueError("O atraso aleatório vai de 0 a 20 minutos.")
        if cfg["onShortage"] not in SHORTAGE:
            raise ValueError("Escolha o que fazer quando faltar Boss Token.")
        if not _int_in(cfg["maxTokenPrice"], 0, 10**12):
            raise ValueError("O preço máximo do token não pode ser negativo.")
        if cfg["onShortage"] == "buy" and cfg["maxTokenPrice"] < 1:
            raise ValueError("Para comprar token, defina o preço máximo em ouro por token.")
        self.store.set_setting(self._key, json.dumps(cfg))
        self._log("Configuração salva.")

    def _log(self, text: str) -> None:
        self.events.append({"ts": int(self.clock() * 1000), "text": text})

    def card(self) -> dict:
        i = self.info or {}
        return {**self.config(), "tokens": self.tokens(), "busy": bool(getattr(self.conn, "tower_busy", False)),
                "tower_open": i.get("ligada"), "usedToday": i.get("usadaHoje"), "next": self.schedule(),
                "log": list(self.events)[-15:]}

    # ------------------------------------------------------------ horário
    def _start_offset(self, cfg: dict, day: str) -> int:
        """Segundos depois do reset em que a conta pode entrar, com o atraso sorteado para aquele dia."""
        if self._jitter_day != day:
            self._jitter_day, self.jitter_s = day, self.rng.randint(0, cfg["jitter"] * 60)
        base = ((cfg["hour"] - RESET_HOUR) % 24) * 3600 + cfg["minute"] * 60
        return min(base + min(self.jitter_s, cfg["jitter"] * 60), DAY_S - 60)

    def schedule(self) -> dict:
        """A próxima Torre da conta, para o card. `at` em milissegundos."""
        cfg = self.config()
        if not cfg["tower"]:
            return {"state": "off", "at": None}
        if getattr(self.conn, "tower_busy", False):
            return {"state": "andamento", "at": None}
        now = self.clock()
        start = tower_day_start(now)
        day = time.strftime("%Y-%m-%d", time.localtime(start))
        at = start + self._start_offset(cfg, day)
        if (self.info or {}).get("usadaHoje") or self._entered_day == day:
            base = ((cfg["hour"] - RESET_HOUR) % 24) * 3600 + cfg["minute"] * 60
            return {"state": "feita", "at": int((tower_day_start(start + DAY_S + 3600) + base) * 1000)}
        return {"state": "agendada" if now < at else "pendente", "at": int(at * 1000)}

    def tokens(self) -> int:
        return int((self.conn.estado.get("items") or {}).get(str(TOKEN_ID), 0) or 0)

    # ------------------------------------------------------------ frames
    def handle_frame(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "torre" and isinstance(msg.get("info"), dict):
            self.info = msg["info"]
            if self.conn.tower_busy and not self.info.get("ativa") and self.clock() - self._entered_at >= 30:
                self.conn.tower_busy = False
                self._log("A Torre terminou: a conta voltou ao normal.")
        elif t == "batalha":
            for ev in msg.get("ev") or []:
                if not isinstance(ev, dict):
                    continue
                if ev.get("k") == "torreEntrou":
                    self.conn.tower_busy = True
                elif ev.get("k") == "torreLimpo" and isinstance(ev.get("escolha"), dict) and not ev.get("ultimo"):
                    self._pending.append({"andar": int(ev.get("andar") or 0)})

    # ------------------------------------------------------------ ações
    async def _send(self, frame: dict) -> None:
        await self.conn.hunt._ws.send(json.dumps(frame))

    async def answer_choices(self, delay: bool = True) -> None:
        while self._pending:
            p = self._pending.pop(0)
            tipo = "chefe" if p["andar"] % 10 == 0 else "comum"
            if delay:
                await asyncio.sleep(self.rng.uniform(1.0, 3.0))
            await self._send({"t": "torre.escolher", "opcao": DEFAULT_CHOICE[tipo]})
            self._log(f"Andar {p['andar']} limpo: escolhi {DEFAULT_CHOICE[tipo]}.")

    async def run_once(self) -> None:
        cfg = self.config()
        if not self.conn.can_send:
            return
        now = self.clock()
        if self.conn.tower_busy and now - self._entered_at > BUSY_MAX_S:
            self.conn.tower_busy = False
            self._log("Travas de segurança: a Torre passou de 2 h, soltei a conta.")
        if cfg["raid"]:
            await self._raid_step()
        if cfg["tower"]:
            if now - self._info_at >= INFO_EVERY_S:
                self._info_at = now
                await self._send({"t": "torre.info"})
            await self._tower_step(cfg, now)

    async def _raid_step(self) -> None:
        boss = self.conn.boss
        await boss.request_raid()
        r = boss.raid or {}
        ed = r.get("edicao") or {}
        if not (ed.get("inscricoesDe", 0) <= boss.raid_now_ms() < ed.get("inscricoesAte", 0)):
            return
        if (r.get("eu") or {}).get("inscrito"):
            return
        tok = r.get("token") or {}
        if self.tokens() < int(tok.get("qtd") or 1):
            return
        await boss.enroll_raid()
        self._log("Inscrito no Raid da semana.")

    async def _tower_step(self, cfg: dict, now: float) -> None:
        control = getattr(self.conn, "control", None)
        if control is not None and control.paused:
            return                      # pausa manual: não começa batalha enquanto a pessoa mexe na conta
        i = self.info
        if not i or not i.get("ligada") or i.get("usadaHoje") or i.get("ativa") or self.conn.tower_busy:
            return
        start = tower_day_start(now)
        day = time.strftime("%Y-%m-%d", time.localtime(start))
        if day == self._entered_day:
            return
        elapsed, due = now - start, self._start_offset(cfg, day)
        if elapsed < due or (elapsed >= LATE_CUTOFF_S and elapsed - due >= LATE_GRACE_S):
            return
        target = cfg["target"]
        reserve = 1 if (cfg["raid"] and cfg["keepRaidToken"]) else 0
        have = max(0, self.tokens() - reserve)
        missing = tower_cost(target) - have
        if missing > 0:
            if cfg["onShortage"] == "buy":
                await self._buy_tokens(missing, cfg["maxTokenPrice"], now)
                return
            affordable = [f for f in TARGETS if f < target and tower_cost(f) <= have]
            if cfg["onShortage"] != "max" or not affordable:
                self._log_once(day, f"Faltam {missing} Boss Token para o andar {target}: não entrei.")
                return
            target = max(affordable)
            self._log(f"Faltam {missing} Boss Token para o andar {cfg['target']}: vou até o andar {target}.")
        await self._send({"t": "torre.entrar", "alvo": target})
        self._entered_day, self._entered_at = day, now
        self.conn.tower_busy = True
        self._log(f"Entrando na Torre até o andar {target} (custo {tower_cost(target)} token).")

    def _log_once(self, day: str, text: str) -> None:
        if self._warned != (day, text):
            self._warned = (day, text)
            self._log(text)

    async def _buy_tokens(self, missing: int, max_price: int, now: float) -> None:
        """Compra os Boss Tokens mais baratos do Market, só em ouro e até `max_price` cada.
        A entrada na Torre acontece no ciclo seguinte, quando o token aparece no inventário."""
        expected, until = self._arriving
        if self.tokens() < expected and now < until:
            return
        if now - self._buy_at < BUY_RETRY_S:
            return
        self._buy_at = now
        before = self.tokens()
        bought = 0
        for qty, price in await buy_cheapest(self.conn, TOKEN_ID, missing, max_price):
            bought += qty
            self._log(f"Comprei {qty} Boss Token a {price} de ouro cada para a Torre.")
        if bought:
            self._arriving = (before + bought, now + ARRIVAL_WAIT_S)
        else:
            self._log(f"Não consegui comprar Boss Token (até {max_price} de ouro cada): tento de novo em 5 min.")

    async def run_forever(self) -> None:
        last = 0.0
        while True:
            try:
                await self.answer_choices()
                if time.monotonic() - last >= CHECK_S:
                    last = time.monotonic()
                    await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                if dropped(e):
                    log.warning("[acc%s] Torre/Raid adiada: %s", self.conn.acc.index, e)
                else:
                    log.exception("[acc%s] falha na Torre/Raid", self.conn.acc.index)
            await asyncio.sleep(1.0)
