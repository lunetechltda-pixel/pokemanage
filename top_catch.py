"""Top Catch no automático, por conta, com cara de gente jogando.

O placar semanal do Top Catch dá 1 ponto por espécie diferente capturada com bola, de domingo 00h a sábado 23h59
(evolução, ovo e compra no Market não contam). Aqui a conta faz uma "run" por dia.

Quando rodar (`scheduleMode`): "window" sorteia a hora de começar dentro da janela escolhida (ex.: entre 10:00 e 12:00);
"always" começa já. Não há limite de tempo: a run termina ao bater "caçar até N" capturas (`until`, 0 = sem limite) ou
quando não sobra espécie pendente (uma captura por espécie por semana); a conta volta para a hunt em que estava. Se o
jogo não aceitar a hunt de um alvo em 2 min, a espécie vai para o fim da fila e o motivo fica no log.
`durMin`/`durMax` ficam só por compatibilidade: `durMax` é a folga usada na conta do choque com a Torre.

A lista de espécies da semana é a que a pessoa informa (o app não lê o placar do jogo). Com `missing` ligado, a lista é
tudo o que a conta alcança no mapa, do nível mais baixo para o mais alto. O alvo é uma espécie da lista
ainda não capturada na semana (contam as capturas que o app viu), na hunt de menor nível onde ela aparece; capturou, passa para a próxima. A ordem é pela
taxa de abates daquela espécie (abates por minuto na hunt dela), medida pelo próprio bot em toda hunt e guardada em
`killrates:{n}`; quem ainda não tem medição entra depois, na ordem da lista. `rateMin` (em abates por `rateUnit`) tira
quem rende menos. Se o Pokémon da conta morrer `maxDeaths` vezes (3) sem nenhuma captura, o alvo vai para o fim da fila.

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
            "capMin": 5, "capMax": 10, "maxDeaths": 3, "scheduleMode": "window", "until": None, "rateUnit": "min",
            "rateMin": 0, "missing": False}
MODES = ("always", "window")
RATE_UNITS = ("min", "h")
MAX_UNTIL = 100_000
MIN_SAMPLE_S = 180              # menos que isso na hunt não vale como medição
SAMPLE_CAP_S = 3600             # passou disso, a amostra é cortada pela metade: a taxa acompanha a conta
FRAME_GAP_S = 10                # buraco maior entre quadros de batalha não conta como tempo de caça
RATES_FLUSH_S = 30
MAX_DEATHS = 20
LATE_S = 3600                   # com o app fechado na hora, ainda começa até 1 h depois da janela
ASK_AGAIN_S = 15.0
STUCK_S = 120.0                 # podendo caçar e ainda fora da hunt do alvo: o jogo não aceitou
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
    return out


def _int(value, what: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{what}: use um número de {low} a {high}.")
    return value


def clean(raw: dict | None) -> dict:
    """Completa o que faltar e valida; ValueError com a explicação em português."""
    cfg = {**DEFAULTS, **{k: v for k, v in (raw or {}).items() if k in DEFAULTS}}
    cfg["on"] = bool(cfg["on"])
    cfg["missing"] = bool(cfg["missing"])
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
    if cfg["scheduleMode"] not in MODES:
        raise ValueError("Escolha se o Top Catch fica sempre ligado ou em um horário.")
    if cfg["until"] is None:                    # configuração de antes deste campo: vale o teto que já existia
        cfg["until"] = cfg["capMax"]
    cfg["until"] = _int(cfg["until"], "Caçar até (capturas, 0 = sem limite)", 0, MAX_UNTIL)
    if cfg["rateUnit"] not in RATE_UNITS:
        raise ValueError("A taxa de abates é por minuto ou por hora.")
    rate = cfg["rateMin"]
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 <= rate <= 1_000_000:
        raise ValueError("Mínimo de abates: use um número a partir de 0.")
    if cfg["on"] and not cfg["species"] and not cfg["missing"]:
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
    # "sempre" não tem horário para bater: a run espera enquanto a conta está na Torre
    if not cfg.get("on") or not tower.get("tower") or cfg.get("scheduleMode") == "always":
        return None
    t, c = tower_interval(tower), top_interval(cfg)
    if not overlaps(t, c):
        return None
    return (f"Top Catch (começa entre {cfg['start']} e {cfg['end']} e segue caçando por um tempo) bate com a Torre "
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


def shape(value) -> str:
    """Os nomes e os tipos dos campos, sem nenhum valor (para registrar um formato do jogo no log)."""
    if isinstance(value, dict):
        return "{" + ", ".join(f"{str(k)[:30]}: {shape(v)}" for k, v in sorted(value.items(), key=lambda p: str(p[0]))[:20]) + "}"
    if isinstance(value, list):
        return f"lista[{len(value)}]" + (f" de {shape(value[0])}" if value else "")
    return type(value).__name__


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
        self._stuck_s = 0.0
        self._said_caught = ""
        self._seen_reply: set[str] = set()
        self._said_nohunt: set[str] = set()
        self._rate_data: dict | None = None
        self._seen: tuple[str | None, float] = (None, 0.0)
        self._unsaved = 0.0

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
        """O plano de hoje: hora, duração e limite de capturas, sorteados uma vez por dia e guardados."""
        week = week_key(now)
        if state.get("week") != week:
            state = {"week": week, "idx": 0, "plan": None}
        today = day_key(now)
        plan = state.get("plan")
        times = [cfg["scheduleMode"], cfg["start"], cfg["end"], cfg["durMin"], cfg["durMax"]]
        stale = (not plan or plan.get("day") != today or ("sig" in plan and plan["sig"] != times)
                 or (plan.get("empty") is not None and plan["empty"] != self._hunting_for(cfg)))
        if stale:
            # uma run em andamento (virada do dia ou mudança de horário) leva junto a hunt para onde voltar
            home = plan.get("home") if plan and plan.get("status") == "running" else None
            if self._running:
                self._stop_running()
            if cfg["scheduleMode"] == "always":
                at = now
            else:
                lt = time.localtime(now)
                lo, hi = minutes_of(cfg["start"]), minutes_of(cfg["end"])
                if hi < lo:
                    hi += 1440
                at = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, self.rng.randint(lo, hi), 0, 0, 0, -1))
            plan = {"day": today, "start": at, "dur": 0, "caps": cfg["until"], "status": "waiting", "ran": 0.0,
                    "got": 0, "sig": times}
            if home:
                plan["home"] = home
            state["plan"] = plan
            limit = f"{plan['caps']} capturas" if plan["caps"] else "sem limite de capturas"
            if cfg["scheduleMode"] == "window":
                self._log(f"Hoje: começa às {time.strftime('%H:%M', time.localtime(at))}, {limit}.")
            else:
                self._log(f"Hoje: sempre ligado, {limit}.")
        plan["caps"] = cfg["until"]                 # mudar o "caçar até" vale na hora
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

    def _reachable(self) -> list[dict]:
        """As espécies das hunts que a conta alcança, do mapa de nível mais baixo para o mais alto."""
        return wild_species(self.conn.hunts, int(self.conn.estado.get("level") or 0))

    def _species(self, cfg: dict) -> list[str]:
        """De que espécies o Top Catch desta conta trata: a lista marcada, ou tudo o que ela alcança."""
        return [s["name"] for s in self._reachable()] if cfg["missing"] else cfg["species"]

    @staticmethod
    def _hunting_for(cfg: dict) -> list:
        """O que, se mudar, vale tentar de novo depois de a run do dia ter ficado sem espécie."""
        return [cfg["species"], cfg["missing"], cfg["rateMin"], cfg["rateUnit"]]

    def pending(self, cfg: dict) -> list[dict]:
        """As espécies que ainda faltam nesta semana, com o número da Pokédex para mostrar o ícone."""
        state = self._state()
        caught = state.get("caught") if state.get("week") == week_key(self.clock()) else []
        mine = {n.casefold() for n in caught or []}
        ids = {n.casefold(): i for i, n in reversed(list(POKEMON_NAMES.items()))}
        return [{"id": ids.get(n.casefold()), "name": n} for n in self._species(cfg) if n.casefold() not in mine]

    def progress(self) -> dict:
        """O placar da semana: quantas espécies da lista já foram capturadas (de qualquer jeito que o app viu)."""
        species = self._species(self.config())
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
        kind = str(msg.get("t") or "")
        if kind.lower().startswith("topcatch") and kind not in self._seen_reply:
            # a janela pede o placar (`topcatch.pedir`), mas o formato da resposta ainda não é conhecido
            self._seen_reply.add(kind)
            log.info("[%s] Top Catch: resposta do jogo %s %s", self.conn.acc.name, kind[:30], shape(msg)[:600])
        if msg.get("t") != "batalha":
            return
        events = [e for e in msg.get("ev") or [] if isinstance(e, dict)]
        self._measure(events)
        if not self._running:
            return
        for ev in events:
            if ev.get("k") == "morte" and ev.get("quem") not in (None, "selvagem") and not ev.get("safari"):
                self._deaths += 1

    # ------------------------------------------------------------ taxa de abates por espécie
    def _current(self) -> str | None:
        """A hunt em que a conta está agora (None no Centro Pokémon)."""
        c = self.conn
        if c.estado.get("noCentro"):
            return None
        session = c.hunt.session
        return session.slug if session else c.estado.get("huntSlug")

    def _rates(self) -> dict:
        """{slug: {"sec": segundos caçando, "kills": {espécie: abates}}}, gravado em `killrates:{n}`."""
        if self._rate_data is None:
            try:
                raw = json.loads(self.store.get_setting(f"killrates:{self.conn.acc.index}") or "{}")
            except ValueError:
                raw = {}
            hunts = raw.get("hunts") if isinstance(raw, dict) else None
            self._rate_data = {k: v for k, v in (hunts or {}).items()
                               if isinstance(v, dict) and isinstance(v.get("kills"), dict)}
        return self._rate_data

    def _measure(self, events: list[dict]) -> None:
        c = self.conn
        boss = getattr(c, "boss", None)
        away = c.tower_busy or (boss is not None and (boss.busy or boss.active()))
        slug, now = None if away else self._current(), self.clock()
        before, at = self._seen
        self._seen = (slug, now)
        if not slug or before != slug:
            return
        hunt = self._rates().setdefault(slug, {"sec": 0.0, "kills": {}})
        dt = min(max(now - at, 0.0), FRAME_GAP_S)
        hunt["sec"] = float(hunt.get("sec") or 0.0) + dt
        for ev in events:
            if ev.get("k") == "morte" and ev.get("quem") == "selvagem" and ev.get("nome"):
                key = str(ev["nome"]).casefold()
                hunt["kills"][key] = hunt["kills"].get(key, 0) + 1
        if hunt["sec"] > SAMPLE_CAP_S:
            hunt["sec"] /= 2
            hunt["kills"] = {k: v / 2 for k, v in hunt["kills"].items()}
        self._unsaved += dt
        if self._unsaved >= RATES_FLUSH_S:
            self._unsaved = 0.0
            self.store.set_setting(f"killrates:{self.conn.acc.index}", json.dumps({"hunts": self._rates()}))

    def _rate(self, name: str, slug: str | None) -> float | None:
        """Abates por minuto da espécie na hunt dela; None enquanto não houver amostra suficiente."""
        hunt = self._rates().get(slug or "")
        if not hunt or float(hunt.get("sec") or 0) < MIN_SAMPLE_S:
            return None
        return hunt["kills"].get(name.casefold(), 0) * 60 / hunt["sec"]

    def _slugs(self) -> dict[str, str]:
        level = int(self.conn.estado.get("level") or 0)
        return {s["name"].casefold(): s["slug"] for s in wild_species(self.conn.hunts, level)}

    def rates(self, species: list[str]) -> list[dict]:
        slugs = self._slugs()
        out = []
        for name in species:
            slug = slugs.get(name.casefold())
            rate = self._rate(name, slug)
            out.append({"name": name, "perMin": None if rate is None else round(rate, 2), "hunt": slug})
        return out

    # ------------------------------------------------------------ escolha do alvo
    def _queue(self, cfg: dict, state: dict, slugs: dict[str, str]) -> tuple[list[str], str]:
        """As espécies a caçar, da maior taxa de abates para a menor (sem medição no fim, na ordem da lista), ou o motivo
        de não sobrar nenhuma."""
        caught = {n.casefold() for n in state.get("caught") or []}
        pending = [n for n in self._species(cfg) if n.casefold() not in caught]
        if not pending:
            return [], "todas as espécies da lista já foram capturadas nesta semana"
        for name in pending:
            if name.casefold() not in slugs and name not in self._said_nohunt:
                self._said_nohunt.add(name)
                self._log(f"{name}: nenhuma hunt liberada para este nível; pulei.")
        rated = [(n, self._rate(n, slugs[n.casefold()])) for n in pending if n.casefold() in slugs]
        if not rated:
            return [], "nenhuma espécie pendente tem hunt liberada"
        low = cfg["rateMin"] if cfg["rateUnit"] == "min" else cfg["rateMin"] / 60
        ok = [(n, r) for n, r in rated if r is None or r >= low]
        if not ok:
            unit = "min" if cfg["rateUnit"] == "min" else "h"
            return [], f"nenhuma espécie pendente rende o mínimo de {cfg['rateMin']:g} abates/{unit}"
        if cfg["missing"]:                               # varredura: a ordem é a do mapa
            return [n for n, _ in ok], ""
        measured = sorted((p for p in ok if p[1] is not None), key=lambda p: -p[1])
        return [n for n, _ in measured] + [n for n, r in ok if r is None], ""

    def _pick(self, cfg: dict, state: dict, order: list[str], slugs: dict[str, str]) -> str:
        """Fica no alvo até capturar; troca se ele sair da fila ou depois de `maxDeaths` mortes sem captura."""
        deferred = [n for n in state.get("deferred") or [] if n in order]
        target = state.get("target")
        if self._deaths >= cfg["maxDeaths"]:
            self._log(f"{self._deaths} mortes sem capturar: passo para a próxima espécie.")
            if target in order and target not in deferred:
                deferred.append(target)
            target, self._deaths = None, 0
        free = [n for n in order if n not in deferred]
        if not free:
            deferred, free = [], order
        if target not in free:
            target, self._deaths = free[0], 0
            rate = self._rate(target, slugs[target.casefold()])
            how = "ainda sem taxa medida" if rate is None else f"{rate:.1f} abates/min"
            self._log(f"Alvo: {target} ({how}).")
        state["target"], state["deferred"] = target, deferred
        return target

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

    def _stop_running(self) -> None:
        self._running = False
        if self.conn.control is not None:
            self.conn.control.topcatch_on = False

    def _go(self, slug: str, now: float) -> str | None:
        """Pede a troca para `slug` se a conta ainda não está (nem indo) para lá."""
        antiwipe, returner = getattr(self.conn, "antiwipe", None), getattr(self.conn, "return_to_hunt", None)
        if antiwipe is not None:
            antiwipe.resume_slug = slug
        if returner is not None:
            returner.last_slug = slug
        if self._current() == slug or self.conn.pending_hunt == slug or (self._asked[0] == slug and now - self._asked[1] < ASK_AGAIN_S):
            return None
        self._asked = (slug, now)
        return slug

    def _finish(self, state: dict, why: str) -> str | None:
        """Encerra a run de hoje e devolve a hunt para onde a conta deve voltar."""
        plan = state["plan"]
        plan["status"] = "done"
        home = plan.pop("home", None)
        self._save(state)
        self._stop_running()
        self._log(f"Run de hoje encerrada ({why}): {plan['got']} captura(s) em {int(plan['ran'] // 60)} min.")
        if not home:
            return None
        self._asked = ("", float("-inf"))
        return self._go(home, self.clock())

    def tick(self) -> str | None:
        """A hunt para onde ir agora (ou None). Também liga e desliga a run."""
        cfg, now = self.config(), self.clock()
        control = self.conn.control
        if not cfg["on"]:
            if self._running:
                home = (self._state().get("plan") or {}).get("home")
                self._stop_running()
                return self._go(home, now) if home else None
            return None
        state = self._plan(cfg, self._state(), now)
        plan = state["plan"]
        self._save(state)
        if plan["status"] == "done":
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
                return None
            lo, hi = minutes_of(cfg["start"]), minutes_of(cfg["end"])
            if cfg["scheduleMode"] == "window" and now > plan["start"] + (max(hi - lo, 0) * 60) + LATE_S:
                plan["status"] = "done"
                self._save(state)
                self._log("Perdi a hora de hoje (app fechado ou conta ocupada): fica para amanhã.")
                return None
            reason = self._blocked()
            if reason:
                if self._said_blocked != reason:
                    self._said_blocked = reason
                    self._log(f"Hora de começar, mas {reason}: espero.")
                return None
            self._said_blocked = ""
            plan["status"], self._last, self._deaths = "running", now, 0
            plan.setdefault("home", self._current())
            limit = f"{plan['caps']} capturas" if plan["caps"] else "sem limite de capturas"
            self._stuck_s = 0.0
            self._log(f"Run começou: {limit}.")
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
        if plan["caps"] and plan["got"] >= plan["caps"]:
            return self._finish(state, f"bateu o limite de {plan['caps']} capturas")
        if not self.conn.hunts or not self.conn.estado.get("level"):
            self._save(state)
            return None                                   # mapa e nível ainda não chegaram do jogo
        slugs = self._slugs()
        order, why = self._queue(cfg, state, slugs)
        if not order:
            plan["empty"] = self._hunting_for(cfg)
            return self._finish(state, why)
        done = sorted(set(self._species(cfg)) & set(state.get("caught") or []))
        if done and self._said_caught != ",".join(done):
            self._said_caught = ",".join(done)
            self._log(f"Já capturadas nesta semana, puladas: {', '.join(done[:8])}{'…' if len(done) > 8 else ''}.")
        self._target = self._pick(cfg, state, order, slugs)
        self._target = self._give_up_on_refused(cfg, state, order, slugs, dt)
        self._save(state)
        return self._go(slugs[self._target.casefold()], now)

    _target: str | None = None

    def _give_up_on_refused(self, cfg: dict, state: dict, order: list[str], slugs: dict[str, str], dt: float) -> str:
        """Pediu a hunt e a conta segue em outra: depois de STUCK_S, a espécie vai para o fim da fila."""
        target, slug = self._target, slugs[self._target.casefold()]
        lock = getattr(self.conn, "combat_lock_ms", None)
        if self._current() in (None, slug) or (lock is not None and lock() > 0):
            self._stuck_s = 0.0
            return target
        self._stuck_s += dt
        if self._stuck_s < STUCK_S:
            return target
        self._stuck_s = 0.0
        self._log(f"O jogo não aceitou a hunt de {target} ({slug}): passo para a próxima espécie.")
        state["deferred"] = [*(state.get("deferred") or []), target]
        state["target"] = None
        return self._pick(cfg, state, order, slugs)

    def _waiting_for(self, plan: dict) -> str | None:
        """Por que uma run ligada não está caçando agora (None quando está)."""
        if plan.get("status") == "done":
            return "fim por hoje"
        reason = self._blocked()
        if reason:
            return reason
        if plan.get("status") == "waiting" and plan.get("start"):
            return "às " + time.strftime("%H:%M", time.localtime(plan["start"]))
        return None

    # ------------------------------------------------------------ cartão
    def badge(self) -> dict | None:
        """O que o Dashboard mostra: run em andamento, conflito com a Torre, ou nada."""
        cfg = self.config()
        text = self.conflict()
        if not cfg["on"]:
            return None
        plan = self._state().get("plan") or {}
        running = self._running and plan.get("status") == "running" and not self._blocked()
        return {"wait": None if running or text else self._waiting_for(plan), "active": running, "species": self._target if running else None, "got": int(plan.get("got") or 0),
                "caps": int(plan.get("caps") or 0), "week": self.progress(), "mode": cfg["scheduleMode"],
                "leftMin": None,
                "conflict": text}

    def card(self) -> dict:
        cfg = self.config()
        state = self._state()
        plan = state.get("plan") or {}
        return {**cfg, "conflict": self.conflict(), "running": self._running, "plan": plan, "week": self.progress(),
                "pending": self.pending(cfg), "rates": self.rates(self._species(cfg)), "log": list(self.events)[-15:]}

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
