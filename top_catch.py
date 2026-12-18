"""Top Catch no automático, por conta, com cara de gente jogando.

O placar semanal do Top Catch dá 1 ponto por espécie diferente capturada com bola, de domingo 00h a sábado 23h59
(evolução, ovo e compra no Market não contam). Aqui a conta faz uma "run" por dia, sempre com valores sorteados:

  * a hora de começar, dentro da janela escolhida (ex.: entre 10:00 e 12:00);
  * a duração, entre dois valores (ex.: 30 min a 1h30);
  * quantas capturas faz antes de parar, entre dois valores (ex.: 5 a 10).

A lista de espécies da semana é a que a pessoa informa (o app não lê o placar do jogo). A run caça a espécie da vez na
hunt de menor nível onde ela aparece. Se o Pokémon da conta morrer `maxDeaths` vezes (3) sem nenhuma captura, a run passa
para a próxima espécie da lista.

Prioridade (hunt_control): Prey > Top Catch > hunt escolhida. Com a Prey ligada, a Torre em andamento, a pausa
manual ou o Boss ocupando a conta, a run espera e o relógio dela não anda. O horário do Top Catch não pode coincidir com
o da Torre da conta (`conflict`): se coincidir, a configuração é recusada e, se a Torre mudou depois, o cartão avisa e a
run não começa.

Config em `settings`: `topcatch:{n}` (JSON); estado da semana/dia em `topcatch_state:{n}`. Nada é enviado ao jogo além
de `hunt.select` (pela fila de hunt da conexão); as capturas vêm das bolas que o bot já joga.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

import config
from game_data import POKEMON_NAMES
from pokedex_hunt import VARIANT_ID, wild_species
from tower_raid import tower_minutes

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("top_catch")

DEFAULTS = {"on": False, "species": [], "start": "10:00", "end": "12:00", "durMin": 30, "durMax": 90,
            "capMin": 5, "capMax": 10, "maxDeaths": 3}
MAX_SPECIES = 400
MAX_DEATHS = 20
LATE_S = 3600                   # com o app fechado na hora, ainda começa até 1 h depois da janela
ASK_AGAIN_S = 15.0
HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_BY_NAME = {n.casefold(): n for n in POKEMON_NAMES.values()}


def minutes_of(text: str) -> int:
    m = HHMM.match(text or "")
    if not m:
        raise ValueError("Use o horário no formato HH:MM.")
    return int(m.group(1)) * 60 + int(m.group(2))


def hhmm(total: int) -> str:
    total %= 1440
    return f"{total // 60:02d}:{total % 60:02d}"


def resolve_species(raw) -> list[str]:
    """Nomes das espécies da semana, na grafia do jogo; ValueError diz qual nome não existe."""
    if isinstance(raw, str):
        raw = [x for x in re.split(r"[\n,;]+", raw)]
    if not isinstance(raw, list):
        raise ValueError("A lista de espécies deve ser uma lista de nomes.")
    out: list[str] = []
    for item in raw:
        name = str(item).strip()
        if not name:
            continue
        canon = _BY_NAME.get(name.casefold())
        if canon is None:
            raise ValueError(f"Espécie desconhecida no Top Catch: {name[:30]}.")
        if canon not in out:
            out.append(canon)
    if len(out) > MAX_SPECIES:
        raise ValueError(f"No máximo {MAX_SPECIES} espécies na lista do Top Catch.")
    return out


def _int(value, what: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{what}: use um número de {low} a {high}.")
    return value


def clean(raw: dict | None) -> dict:
    """Completa o que faltar e valida; ValueError com a explicação em português."""
    cfg = {**DEFAULTS, **{k: v for k, v in (raw or {}).items() if k in DEFAULTS}}
    cfg["on"] = bool(cfg["on"])
    cfg["species"] = resolve_species(cfg["species"])
    cfg["start"], cfg["end"] = hhmm(minutes_of(str(cfg["start"]))), hhmm(minutes_of(str(cfg["end"])))
    cfg["durMin"] = _int(cfg["durMin"], "Duração mínima (min)", 1, 600)
    cfg["durMax"] = _int(cfg["durMax"], "Duração máxima (min)", 1, 600)
    cfg["capMin"] = _int(cfg["capMin"], "Capturas mínimas", 1, 500)
    cfg["capMax"] = _int(cfg["capMax"], "Capturas máximas", 1, 500)
    cfg["maxDeaths"] = _int(cfg["maxDeaths"], "Mortes sem captura para trocar de espécie", 1, MAX_DEATHS)
    if cfg["durMin"] > cfg["durMax"]:
        raise ValueError("A duração mínima do Top Catch não pode passar da máxima.")
    if cfg["capMin"] > cfg["capMax"]:
        raise ValueError("As capturas mínimas do Top Catch não podem passar das máximas.")
    if cfg["on"] and not cfg["species"]:
        raise ValueError("Informe ao menos uma espécie da semana para ligar o Top Catch.")
    return cfg


# ------------------------------------------------------------------ choque com a Torre
def top_interval(cfg: dict) -> tuple[int, int]:
    """Minutos do dia em que o Top Catch pode estar rodando: da abertura da janela até o fim dela mais a maior run."""
    start = minutes_of(cfg["start"])
    end = minutes_of(cfg["end"])
    if end < start:
        end += 1440
    return start, end + cfg["durMax"]


def tower_interval(tower: dict) -> tuple[int, int]:
    """Minutos do dia em que a Torre da conta pode estar rodando (horário + atraso aleatório + a duração estimada,
    que cresce com o andar-alvo)."""
    start = int(tower.get("hour", 18)) * 60 + int(tower.get("minute", 0))
    return start, start + int(tower.get("jitter", 0)) + tower_minutes(int(tower.get("target", 10)))


def overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Os dois intervalos (em minutos, podem passar da meia-noite) se tocam em algum dia?"""
    return any(a[0] < b[1] + shift and b[0] + shift < a[1] for shift in (-1440, 0, 1440))


def conflict(cfg: dict, tower: dict) -> str | None:
    """Texto do choque entre o Top Catch e a Torre da conta (None = sem choque ou algum dos dois desligado)."""
    if not cfg.get("on") or not tower.get("tower"):
        return None
    t, c = tower_interval(tower), top_interval(cfg)
    if not overlaps(t, c):
        return None
    return (f"Top Catch ({cfg['start']} às {cfg['end']}, até {cfg['durMax']} min) bate com a Torre "
            f"({hhmm(t[0])} a {hhmm(t[1])}). Mude um dos dois horários.")


def capturable(conns: list) -> list[dict]:
    """As espécies que dá para capturar nas hunts liberadas das contas online (a união delas), da mais acessível à mais
    forte: {"id", "name", "level"}. Sem nenhuma conta com hunts carregadas, a Pokédex inteira (sem variantes)."""
    seen: dict[int, dict] = {}
    for c in conns:
        for s in wild_species(getattr(c, "hunts", None) or [], int(c.estado.get("level") or 0)):
            seen.setdefault(s["pokeId"], {"id": s["pokeId"], "name": s["name"], "level": s["level"]})
    if not seen:
        seen = {i: {"id": i, "name": n, "level": 0} for i, n in POKEMON_NAMES.items() if i < VARIANT_ID}
    return sorted(seen.values(), key=lambda s: (s["level"], s["id"]))


def week_key(now: float) -> str:
    """A semana do placar: começa no domingo 00h."""
    lt = time.localtime(now)
    days_since_sunday = (lt.tm_wday + 1) % 7
    return time.strftime("%Y-%m-%d", time.localtime(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - days_since_sunday, 12, 0, 0, 0, 0, -1))))


def day_key(now: float) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(now))


class TopCatch:
    def __init__(self, conn: "AccountConnection", store: "Store", *, clock: Callable[[], float] = time.time,
                 rng: random.Random | None = None) -> None:
        self.conn, self.store, self.clock = conn, store, clock
        self.rng = rng or random.Random()
        self.events: deque[dict] = deque(maxlen=50)
        self._running = False          # há uma run em andamento (vale para blocker e para a bola)
        self._last = 0.0               # último instante contado no relógio da run
        self._deaths = 0
        self._asked = ("", float("-inf"))
        self._said_blocked = ""
        self._said_conflict = ""

    # ------------------------------------------------------------ config e estado
    @property
    def _key(self) -> str:
        return f"topcatch:{self.conn.acc.index}"

    @property
    def _state_key(self) -> str:
        return f"topcatch_state:{self.conn.acc.index}"

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        try:
            return clean(raw if isinstance(raw, dict) else {})
        except ValueError:
            return {**DEFAULTS, "on": False}       # gravado errado: fica desligado em vez de rodar com lixo

    def configure(self, **patch) -> None:
        cfg = clean({**self.config(), **patch})
        text = conflict(cfg, self._tower_cfg())
        if text:
            raise ValueError(text)
        self.store.set_setting(self._key, json.dumps(cfg, ensure_ascii=False))
        self._log("Configuração do Top Catch salva.")

    def _tower_cfg(self) -> dict:
        tower = getattr(self.conn, "towerraid", None)
        return tower.config() if tower is not None else {}

    def conflict(self) -> str | None:
        return conflict(self.config(), self._tower_cfg())

    def _state(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._state_key) or "{}")
        except ValueError:
            raw = {}
        return raw if isinstance(raw, dict) else {}

    def _save(self, state: dict) -> None:
        self.store.set_setting(self._state_key, json.dumps(state))

    def _log(self, text: str) -> None:
        self.events.append({"ts": int(self.clock() * 1000), "text": text})
        log.info("[%s] Top Catch: %s", self.conn.acc.name, text)

    # ------------------------------------------------------------ sorteio do dia
    def _plan(self, cfg: dict, state: dict, now: float) -> dict:
        """O plano de hoje: hora, duração e capturas sorteadas uma vez por dia e guardadas (reiniciar não sorteia de novo)."""
        week = week_key(now)
        if state.get("week") != week:
            state = {"week": week, "idx": 0, "plan": None}
        today = day_key(now)
        plan = state.get("plan")
        if not plan or plan.get("day") != today:
            lt = time.localtime(now)
            lo, hi = minutes_of(cfg["start"]), minutes_of(cfg["end"])
            if hi < lo:
                hi += 1440
            at = self.rng.randint(lo, hi)
            start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, at, 0, 0, 0, -1))
            plan = {"day": today, "start": start, "dur": self.rng.randint(cfg["durMin"], cfg["durMax"]) * 60,
                    "caps": self.rng.randint(cfg["capMin"], cfg["capMax"]), "status": "waiting", "ran": 0.0, "got": 0}
            state["plan"] = plan
            self._log(f"Hoje: começa às {time.strftime('%H:%M', time.localtime(start))}, dura até {plan['dur'] // 60} min "
                      f"ou {plan['caps']} capturas.")
        return state

    # ------------------------------------------------------------ o que a conta está fazendo
    def active(self) -> bool:
        return self._running

    def wants(self, name: str | None) -> bool:
        """Durante a run a bola vai em tudo: cada espécie nova rende um ponto."""
        return self._running

    def _caught_week(self, state: dict, now: float) -> list[str]:
        """As espécies capturadas na semana do placar (zera no domingo 00h)."""
        week = week_key(now)
        if state.get("week") != week:
            state.clear()
            state.update({"week": week, "idx": 0, "plan": None, "caught": []})
        return state.setdefault("caught", [])

    def progress(self) -> dict:
        """O placar da semana: quantas espécies da lista já foram capturadas (de qualquer jeito que o app viu)."""
        species = self.config()["species"]
        state = self._state()
        got = state.get("caught") if state.get("week") == week_key(self.clock()) else []
        mine = {n.casefold() for n in got or []}
        return {"done": sum(1 for s in species if s.casefold() in mine), "total": len(species)}

    def on_caught(self, name: str | None) -> None:
        if name:
            state = self._state()
            caught = self._caught_week(state, self.clock())
            if name.casefold() not in {n.casefold() for n in caught}:
                caught.append(name)
                self._save(state)
        if not self._running:
            return
        state = self._state()
        plan = state.get("plan")
        if plan and plan.get("status") == "running":
            plan["got"] = int(plan.get("got") or 0) + 1
            self._save(state)
            self._deaths = 0
            self._log(f"Capturou {name or 'um Pokémon'} ({plan['got']}/{plan['caps']}).")

    def handle_frame(self, msg: dict) -> None:
        if not self._running or msg.get("t") != "batalha":
            return
        for ev in msg.get("ev") or []:
            if isinstance(ev, dict) and ev.get("k") == "morte" and ev.get("quem") not in (None, "selvagem") and not ev.get("safari"):
                self._deaths += 1

    def _blocked(self) -> str | None:
        c = self.conn
        control = c.control
        boss = getattr(c, "boss", None)
        if not c.can_send:
            return "conta offline"
        if control is not None and control.prey_on and not getattr(control, "topcatch_over_prey", False):
            return "a Prey tem prioridade"
        if control is not None and control.paused:
            return "pausa manual"
        if c.tower_busy:
            return "a conta está na Torre"
        if boss is not None and (boss.busy or boss.active()):
            return "o Boss ocupa a conta"
        aw = getattr(c, "antiwipe", None)
        if aw is not None and getattr(aw, "state", "idle") != "idle":
            return "a proteção do Foco está agindo"
        return None

    def _species_slug(self, name: str) -> str | None:
        level = int(self.conn.estado.get("level") or 0)
        for s in wild_species(self.conn.hunts, level):
            if s["name"].casefold() == name.casefold():
                return s["slug"]
        return None

    def _finish(self, state: dict, why: str) -> None:
        plan = state["plan"]
        plan["status"] = "done"
        self._save(state)
        self._running = False
        if self.conn.control is not None:
            self.conn.control.topcatch_on = False
        self._log(f"Run de hoje encerrada ({why}): {plan['got']} captura(s) em {int(plan['ran'] // 60)} min.")

    def tick(self) -> str | None:
        """A hunt para onde ir agora (ou None). Também liga e desliga a run."""
        cfg, now = self.config(), self.clock()
        control = self.conn.control
        if not cfg["on"]:
            if self._running:
                self._running = False
                if control is not None:
                    control.topcatch_on = False
            return None
        state = self._plan(cfg, self._state(), now)
        plan = state["plan"]
        self._save(state)
        if plan["status"] == "done":
            self._save(state)
            return None
        text = self.conflict()
        if text:
            if self._said_conflict != text:
                self._said_conflict = text
                self._log(f"Não começo a run: {text}")
            return None
        self._said_conflict = ""
        if plan["status"] == "waiting":
            if now < plan["start"]:
                self._save(state)
                return None
            lo, hi = minutes_of(cfg["start"]), minutes_of(cfg["end"])
            if now > plan["start"] + (max(hi - lo, 0) * 60) + LATE_S:
                plan["status"] = "done"
                self._save(state)
                self._log("Perdi a hora de hoje (app fechado ou conta ocupada): fica para amanhã.")
                return None
            reason = self._blocked()
            if reason:
                if self._said_blocked != reason:
                    self._said_blocked = reason
                    self._log(f"Hora de começar, mas {reason}: espero.")
                self._save(state)
                return None
            self._said_blocked = ""
            plan["status"], self._last, self._deaths = "running", now, 0
            self._log(f"Run começou: {plan['caps']} capturas ou {plan['dur'] // 60} min, o que vier primeiro.")
        # --- run em andamento
        self._running = True
        if control is not None:
            control.topcatch_on = True
        reason = self._blocked()
        dt = min(max(now - self._last, 0.0), 5.0)
        self._last = now
        if reason:
            self._save(state)
            return None                                   # o relógio da run só anda quando ela pode caçar
        plan["ran"] = float(plan.get("ran") or 0.0) + dt
        if plan["got"] >= plan["caps"]:
            self._finish(state, "bateu as capturas sorteadas")
            return None
        if plan["ran"] >= plan["dur"]:
            self._finish(state, "acabou o tempo sorteado")
            return None
        species = cfg["species"]
        idx = int(state.get("idx") or 0)
        if self._deaths >= cfg["maxDeaths"]:
            self._log(f"{self._deaths} mortes sem capturar: passo para a próxima espécie.")
            idx, self._deaths = idx + 1, 0
        # pula espécies sem hunt liberada
        for _ in range(len(species)):
            name = species[idx % len(species)]
            slug = self._species_slug(name)
            if slug:
                break
            self._log(f"{name}: nenhuma hunt liberada para este nível; pulei.")
            idx += 1
        else:
            self._finish(state, "nenhuma espécie da lista tem hunt liberada")
            return None
        state["idx"] = idx % len(species)
        self._save(state)
        antiwipe, returner = getattr(self.conn, "antiwipe", None), getattr(self.conn, "return_to_hunt", None)
        if antiwipe is not None:
            antiwipe.resume_slug = slug
        if returner is not None:
            returner.last_slug = slug
        c = self.conn
        session = c.hunt.session
        current = None if c.estado.get("noCentro") else (session.slug if session else c.estado.get("huntSlug"))
        self._target = name
        if current == slug or c.pending_hunt == slug or (self._asked[0] == slug and now - self._asked[1] < ASK_AGAIN_S):
            return None
        self._asked = (slug, now)
        return slug

    _target: str | None = None

    # ------------------------------------------------------------ cartão
    def badge(self) -> dict | None:
        """O que o Dashboard mostra: run em andamento, conflito com a Torre, ou nada."""
        cfg = self.config()
        text = self.conflict()
        if not cfg["on"]:
            return None
        plan = self._state().get("plan") or {}
        running = self._running and plan.get("status") == "running"
        return {"active": running, "species": self._target if running else None, "got": int(plan.get("got") or 0),
                "caps": int(plan.get("caps") or 0), "week": self.progress(),
                "leftMin": max(0, int((float(plan.get("dur") or 0) - float(plan.get("ran") or 0)) // 60)) if running else None,
                "conflict": text}

    def card(self) -> dict:
        cfg = self.config()
        state = self._state()
        plan = state.get("plan") or {}
        return {**cfg, "conflict": self.conflict(), "running": self._running, "plan": plan, "week": self.progress(),
                "log": list(self.events)[-15:]}

    async def run_forever(self) -> None:
        while True:
            try:
                slug = self.tick()
                if slug:
                    self.conn.queue_hunt(slug, source="topcatch")
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - nunca derruba a conta
                log.exception("[%s] erro no Top Catch", self.conn.acc.name)
            await asyncio.sleep(3 if config.economy_mode() else 1)
