"""Prey: a caça diária com bônus do jogo (cartelas), rolada, escolhida e caçada pelo painel.

As regras e os comandos vêm do cliente oficial (shared/prey.mjs e app.js):

  estado.automation.prey   {dia, cartelas:[{lista, pk, bonus, est, n:[pokemon,bonus,estrelas]} | null, ...]}
  estado.automation.preyCartela2 > 0  a 2ª cartela está liberada
  -> {t:"prey.roletar", cartela, categoria: tudo|pokemon|bonus|estrelas, dia, n}
     <- {t:"preyRoletou", cartela, categoria, c}
  -> {t:"prey.escolher", cartela, dia, pk}            <- {t:"preyEscolheu", cartela, c}

"tudo" é a primeira rolagem (de graça); as outras custam 1 milhão de ouro × 2^n, por categoria. O bot nunca
rola sozinho: só o clique do usuário gasta ouro.

Caçar a Prey vale mais que o perfil de estratégia (ver hunt_control). Quando a Prey acaba (o dia vira) ou é
trocada, a conta volta para a estratégia; sem essa opção, segue o novo Pokémon da mesma cartela.

Agenda ("Lançar"): a pessoa marca horários dentro do ciclo da Prey (18:00 de um dia às 18:00 do seguinte, em minutos
contados desde o reset) e aperta Lançar. Armada, a conta caça a Prey só dentro desses horários (sem horário nenhum, o
tempo todo), todo dia, com a cartela que já tem Pokémon escolhido (a de mais estrelas). Cancelar solta a conta.
Duas regras opcionais: "não fazer Top Catch" e "não fazer Torre" enquanto a Prey estiver ativa.
Guardado em `settings`: `prey_schedule:{n}`.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
from typing import TYPE_CHECKING

from game_data import POKEMON_NAMES
from maps import PREY_REGIONS, REGION_LABELS, region_of_hunt, region_of_species

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("prey")

CARDS = 2
OPTIONS = 9
BONUSES = {"dano": (10, 20, 30, 40, 50), "defesa": (10, 20, 30, 40, 50),
           "captura": (2, 4, 6, 8, 10), "spawn": (1, 2, 3, 4, 5)}
CATEGORIES = ("pokemon", "bonus", "estrelas")
FULL_ROLL = "tudo"
BASE_COST = 1_000_000
DAY_MIN = 1440
MAX_WINDOWS = 6
SCHEDULE_DEFAULT = {"armed": False, "windows": [], "noTopCatch": True, "noTower": False, "card": None}
_DAY_SHIFT_MS = 3 * 3_600_000      # FUSO_BRASILIA - 6 h de antecipação = -3 h (dia-sazonal.mjs)


class PreyError(Exception):
    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


def day_key(server_ms: float) -> str:
    return dt.datetime.fromtimestamp((server_ms + _DAY_SHIFT_MS) / 1000, dt.timezone.utc).strftime("%Y-%m-%d")


def next_reset_ms(server_ms: float) -> int:
    """Quando o dia da Prey vira (hora do servidor, ms)."""
    day = 86_400_000
    return int((server_ms + _DAY_SHIFT_MS) // day + 1) * day - _DAY_SHIFT_MS


def roll_cost(n: int) -> int:
    return BASE_COST * 2 ** max(0, min(33, int(n or 0)))


def _id(v) -> int | None:
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def clean_card(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    ids = [i for i in dict.fromkeys(_id(x) for x in raw.get("lista") or []) if i]
    pk = _id(raw.get("pk"))
    bonus, stars = raw.get("bonus"), raw.get("est")
    done = bool(ids) and bonus in BONUSES and isinstance(stars, int) and 1 <= stars <= 5
    counts = raw.get("n") if isinstance(raw.get("n"), list) else []
    n = [max(0, int(counts[i])) if i < len(counts) and isinstance(counts[i], (int, float)) else 0 for i in range(3)]
    if not ids and not done and not any(n):
        return None
    return {"lista": ids[:OPTIONS], "pk": pk if pk in ids else None, "bonus": bonus if done else None,
            "est": stars if done else None, "n": n}


class PreyManager:
    def __init__(self, conn: "AccountConnection", store: "Store", *, timeout_s: float = 12.0) -> None:
        self.conn, self.store, self.timeout_s = conn, store, timeout_s
        self._waiter: tuple[str, int, asyncio.Future] | None = None
        self._lock = asyncio.Lock()
        self._told = ""

    # ------------------------------------------------------------ estado
    def _now_ms(self) -> int:
        return self.conn.server_now_ms()

    def _auto(self) -> dict:
        return self.conn.estado.get("automation") or {}

    def unlocked(self) -> int:
        v = self._auto().get("preyCartela2")
        return CARDS if isinstance(v, (int, float)) and v > 0 else 1

    def cards(self) -> list[dict | None]:
        """As cartelas de hoje (as de ontem não valem)."""
        prey = self._auto().get("prey")
        if not isinstance(prey, dict) or prey.get("dia") != day_key(self._now_ms()):
            return [None] * CARDS
        raw = prey.get("cartelas") if isinstance(prey.get("cartelas"), list) else []
        return [clean_card(raw[i]) if i < len(raw) else None for i in range(CARDS)]

    def card(self, index: int) -> dict | None:
        return self.cards()[index] if 0 <= index < CARDS else None

    def _hunts_of(self, pk: int) -> list[dict]:
        return [h for h in self.conn.hunts if isinstance(h, dict) and h.get("slug")
                and any(_id(e.get("pokeId")) == pk for e in h.get("especies") or [] if isinstance(e, dict))]

    def hunt_for(self, pk: int, areas: list[str] | None = None) -> dict | None:
        """A hunt de menor nível em que a espécie aparece (a mesma que o jogo indica); com `areas`, a de um dos mapas
        escolhidos, se a espécie aparecer em algum."""
        found = self._hunts_of(pk)
        if areas:
            found = [h for h in found if region_of_hunt(h) in areas] or found
        return min(found, key=lambda h: int(h.get("nivel") or 0), default=None)

    def areas_of(self, index: int) -> list[str]:
        """Os mapas escolhidos para a cartela (lista vazia = todos)."""
        control = getattr(self.conn, "control", None)
        saved = control.prey.get("areas") if control is not None else None
        chosen = saved.get(str(index)) if isinstance(saved, dict) else None
        if isinstance(chosen, str):                  # versões anteriores guardavam um mapa só
            chosen = [chosen]
        return [a for a in chosen or [] if a in PREY_REGIONS]

    def set_area(self, index: int, areas: list[str] | None) -> None:
        """Marca os mapas em que a cartela pode caçar: pelo menos 2, ou nenhum (todos valem)."""
        self._check_card(index)
        areas = list(dict.fromkeys(areas or []))
        if any(a not in PREY_REGIONS for a in areas):
            raise PreyError("Mapa desconhecido.", 400)
        if len(areas) == 1:
            raise PreyError("Marque pelo menos 2 mapas, ou todos.", 400)
        control = self.conn.control
        if control is None:
            raise PreyError("A conta está desligada.", 409)
        cfg = control.prey
        saved = {**(cfg.get("areas") or {})}
        if areas:
            saved[str(index)] = areas
        else:
            saved.pop(str(index), None)
        control.set_prey({**cfg, "areas": saved})
        log.info("[%s] prey: cartela %s, mapas %s", self.conn.acc.name, index + 1,
                 ", ".join(REGION_LABELS[a] for a in areas) or "todos")

    def _name(self, pk: int | None) -> str | None:
        if pk is None:
            return None
        hunt = self.hunt_for(pk)
        for e in (hunt or {}).get("especies") or []:
            if _id(e.get("pokeId")) == pk and e.get("nome"):
                return e["nome"]
        return POKEMON_NAMES.get(pk) or f"#{pk}"

    def _hunt_view(self, pk: int | None, areas: list[str] | None = None) -> dict | None:
        hunt = self.hunt_for(pk, areas) if pk else None
        if hunt is None:
            return None
        level = int(hunt.get("nivel") or 0)
        return {"slug": hunt["slug"], "name": hunt.get("nome") or hunt["slug"], "level": level,
                "allowed": level <= int(self.conn.estado.get("level") or 0), "area": region_of_hunt(hunt)}

    def _card_view(self, c: dict | None, index: int = 0) -> dict | None:
        if c is None:
            return None
        value = BONUSES[c["bonus"]][c["est"] - 1] if c["bonus"] else None
        found = {region_of_species(i) for i in c["lista"]}
        regions = [label for key, label in REGION_LABELS.items() if key in found]       # na ordem das gerações: Hoenn + Sinnoh
        areas = self.areas_of(index)
        return {"pk": c["pk"], "name": self._name(c["pk"]), "bonus": c["bonus"], "stars": c["est"], "value": value,
                "areas": areas,
                "regions": regions,
                "options": [{"id": i, "name": self._name(i), "hunt": self._hunt_view(i, areas),
                             "areas": sorted({r for h in self._hunts_of(i) if (r := region_of_hunt(h))})}
                            for i in c["lista"]],
                "rollCost": {cat: roll_cost(c["n"][i]) for i, cat in enumerate(CATEGORIES)},
                "hunt": self._hunt_view(c["pk"], areas)}

    # ------------------------------------------------------------ agenda
    @property
    def _sched_key(self) -> str:
        return f"prey_schedule:{self.conn.acc.index}"

    def schedule(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._sched_key) or "{}")
        except ValueError:
            raw = {}
        raw = raw if isinstance(raw, dict) else {}
        try:
            windows = self._clean_windows(raw.get("windows", []))
        except PreyError:
            windows = []
        card = raw.get("card")
        return {"armed": bool(raw.get("armed")), "windows": windows,
                "noTopCatch": raw.get("noTopCatch", True) is not False, "noTower": bool(raw.get("noTower")),
                "card": card if card in range(CARDS) else None, "back": raw.get("back", True) is not False}

    @staticmethod
    def _clean_windows(raw) -> list[dict]:
        if not isinstance(raw, list) or len(raw) > MAX_WINDOWS:
            raise PreyError(f"Use até {MAX_WINDOWS} horários na Prey.", 400)
        out = []
        for w in raw:
            a, b = (w.get("from"), w.get("to")) if isinstance(w, dict) else (None, None)
            if any(isinstance(v, bool) or not isinstance(v, int) for v in (a, b)) or not 0 <= a < b <= DAY_MIN:
                raise PreyError("Cada horário da Prey precisa começar antes de acabar, dentro das 24 h do ciclo.", 400)
            out.append({"from": a, "to": b})
        out.sort(key=lambda w: w["from"])
        for left, right in zip(out, out[1:]):
            if right["from"] < left["to"]:
                raise PreyError("Os horários da Prey não podem se sobrepor.", 400)
        return out

    def configure_schedule(self, windows, no_top_catch: bool, no_tower: bool, card=None, back: bool | None = None) -> None:
        if card is not None and card not in range(CARDS):
            raise PreyError("Pedido inválido.", 400)
        self.store.set_setting(self._sched_key, json.dumps({**self.schedule(), "windows": self._clean_windows(windows),
                                                            "noTopCatch": bool(no_top_catch), "noTower": bool(no_tower), "card": card,
                                                            **({} if back is None else {"back": bool(back)})}))
        control = self.conn.control
        if back is not None and control is not None and control.prey.get("on"):
            control.set_prey({**control.prey, "back": bool(back)})       # vale também para a caça em andamento
        self._apply_prefs()

    def _set_armed(self, armed: bool) -> None:
        self.store.set_setting(self._sched_key, json.dumps({**self.schedule(), "armed": armed}))

    def cycle_minute(self) -> float:
        """Minutos desde o último reset (18:00) até agora, pela hora do servidor."""
        now = self._now_ms()
        return (now - (next_reset_ms(now) - DAY_MIN * 60_000)) / 60_000

    def in_window(self, sched: dict | None = None) -> bool:
        s = sched or self.schedule()
        m = self.cycle_minute()
        return not s["windows"] or any(w["from"] <= m < w["to"] for w in s["windows"])

    def _apply_prefs(self) -> None:
        control = self.conn.control
        if control is not None:
            control.topcatch_over_prey = not self.schedule()["noTopCatch"]

    def pick_card(self, sched: dict | None = None) -> int | None:
        """A cartela a caçar: a escolhida na agenda ou, sem escolha, a de mais estrelas com Pokémon já escolhido e hunt liberada."""
        s = sched or self.schedule()
        ready = [i for i, c in enumerate(self.cards()) if i < self.unlocked() and c and c["pk"] is not None
                 and (self._hunt_view(c["pk"], self.areas_of(i)) or {}).get("allowed")]
        if s["card"] in ready:
            return s["card"]
        return max(ready, key=lambda i: (self.cards()[i]["est"] or 0, -i), default=None)

    def launch(self) -> None:
        """Lançar: arma a agenda. Sem horários marcados a conta já começa a caçar a Prey."""
        sched = self.schedule()
        if not sched["windows"]:
            if getattr(self.conn, "tower_busy", False):
                raise PreyError("Pokémon na Torre: a Prey fica bloqueada até a Torre acabar.")
            index = self.pick_card(sched)
            if index is None:
                raise PreyError("Escolha o Pokémon de uma cartela da Prey (e tenha a hunt dele liberada) antes de lançar.")
            self.start(index, back=sched["back"], scheduled=True)
        self._set_armed(True)
        self._apply_prefs()
        log.info("[%s] prey: lançada%s", self.conn.acc.name, " (nos horários marcados)" if sched["windows"] else "")

    def cancel(self) -> None:
        log.info("[%s] prey: cancelamento pedido pelo painel (agenda desarmada)", self.conn.acc.name)
        self._set_armed(False)
        self.stop("cancelada pelo painel")

    def _schedule_step(self) -> None:
        control = self.conn.control
        if control is None:
            return
        self._apply_prefs()
        sched = self.schedule()
        if not sched["armed"] or not self.conn.can_send or not isinstance(self._auto().get("prey"), dict):
            return
        inside = self.in_window(sched)
        if control.prey_on:
            if control.prey.get("scheduled") and not inside:
                self.stop("acabou o horário da Prey")
            return
        if not inside or control.paused or self.conn.tower_busy or self.conn.boss.busy or self.conn.boss.active():
            return
        index = self.pick_card(sched)
        if index is None:
            day = day_key(self._now_ms())
            if self._told != day:
                self._told = day
                log.info("[%s] prey: agendada, mas nenhuma cartela de hoje tem Pokémon escolhido com hunt liberada", self.conn.acc.name)
            return
        try:
            self.start(index, back=sched["back"], scheduled=True)
        except PreyError as e:
            log.info("[%s] prey agendada não começou: %s", self.conn.acc.name, e)

    def view(self) -> dict:
        control = self.conn.control
        cfg = control.prey if control is not None else {}
        return {"day": day_key(self._now_ms()), "resetsAt": next_reset_ms(self._now_ms()), "unlocked": self.unlocked(), "gold": int(self.conn.estado.get("gold") or 0),
                "bonusTable": {k: list(v) for k, v in BONUSES.items()},       # o valor de cada bônus em 1 a 5 estrelas
                "cards": [self._card_view(c, i) for i, c in enumerate(self.cards())],
                "maps": [{"id": k, "label": REGION_LABELS[k], "level": lv} for k, lv in PREY_REGIONS.items()],
                "hunting": {"on": bool(cfg.get("on")), "card": cfg.get("card", 0), "back": cfg.get("back", True)},
                "schedule": {**self.schedule(), "inWindow": self.in_window(), "cycleMinute": round(self.cycle_minute(), 1),
                             "cycleStart": next_reset_ms(self._now_ms()) - DAY_MIN * 60_000},
                "holding": control.blocker("prey") if control is not None else None}

    def badge(self) -> dict | None:
        """O selo do cartão no Dashboard: só quando a conta está caçando a Prey."""
        control = self.conn.control
        if control is None or not control.prey_on:
            return None
        cfg = control.prey
        c = self.card(int(cfg.get("card") or 0))
        pk = _id(cfg.get("pk"))
        value = BONUSES[c["bonus"]][c["est"] - 1] if c and c["bonus"] else None
        return {"pk": pk, "name": self._name(pk), "bonus": c["bonus"] if c else None, "stars": c["est"] if c else None,
                "value": value, "armed": self.schedule()["armed"]}

    # ------------------------------------------------------------ frames
    def handle_frame(self, msg: dict) -> None:
        t = msg.get("t")
        if t in ("preyRoletou", "preyEscolheu"):
            index, c = msg.get("cartela"), msg.get("c")
            if isinstance(index, int) and 0 <= index < CARDS and isinstance(c, dict):
                self._store_card(index, c)
            self._settle(t, index, msg)
        elif t == "erro" and str(msg.get("chave") or "").startswith("prey."):
            self._fail(f"O jogo recusou: {msg.get('chave')}.")

    def _store_card(self, index: int, c: dict) -> None:
        """O jogo responde com a cartela nova; o estado local passa a tê-la sem esperar o próximo `estado`."""
        auto = dict(self._auto())
        day = day_key(self._now_ms())
        prey = auto.get("prey") if isinstance(auto.get("prey"), dict) else {}
        old = prey.get("cartelas") if prey.get("dia") == day and isinstance(prey.get("cartelas"), list) else []
        cards = [old[i] if i < len(old) else None for i in range(CARDS)]
        cards[index] = c
        auto["prey"] = {"dia": day, "cartelas": cards}
        self.conn.estado["automation"] = auto

    def _settle(self, kind: str, index, msg: dict) -> None:
        w = self._waiter
        if w is not None and w[0] == kind and w[1] == index and not w[2].done():
            w[2].set_result(msg)

    def _fail(self, message: str) -> None:
        if self._waiter is not None and not self._waiter[2].done():
            self._waiter[2].set_exception(PreyError(message))

    async def _ask(self, frame: dict, answer: str) -> None:
        if not self.conn.can_send:
            raise PreyError("A conta está offline.")
        if self._lock.locked():                 # dois cliques não pagam duas rolagens
            raise PreyError("Aguarde o pedido anterior da Prey terminar.")
        async with self._lock:
            fut = asyncio.get_running_loop().create_future()
            self._waiter = (answer, frame["cartela"], fut)
            try:
                await self.conn.send_frame(frame)
                await asyncio.wait_for(fut, self.timeout_s)
            except asyncio.TimeoutError:
                raise PreyError("O jogo não respondeu ao pedido da Prey. Confira no jogo antes de tentar de novo.") from None
            finally:
                self._waiter = None

    def _check_card(self, index: int) -> None:
        if not 0 <= index < CARDS:
            raise PreyError("Pedido inválido.", 400)
        if index >= self.unlocked():
            raise PreyError("A segunda cartela está bloqueada: libere-a no jogo.")

    async def roll(self, index: int, category: str) -> None:
        self._check_card(index)
        c = self.card(index)
        n = 0
        if category == FULL_ROLL:
            if c and (c["bonus"] or c["lista"]):
                raise PreyError("Esta cartela já foi rolada hoje.")
        else:
            if category not in CATEGORIES:
                raise PreyError("Pedido inválido.", 400)
            if not c or not c["bonus"]:
                raise PreyError("Role a cartela (de graça) antes de pagar por uma nova rolagem.")
            n = c["n"][CATEGORIES.index(category)]
            cost, gold = roll_cost(n), int(self.conn.estado.get("gold") or 0)
            if gold < cost:
                raise PreyError(f"Falta ouro: esta rolagem custa {cost:,} e a conta tem {gold:,}.".replace(",", "."))
        await self._ask({"t": "prey.roletar", "cartela": index, "categoria": category,
                         "dia": day_key(self._now_ms()), "n": n}, "preyRoletou")
        log.info("[%s] prey: cartela %s rolada (%s)", self.conn.acc.name, index + 1, category)

    async def choose(self, index: int, pk: int) -> None:
        self._check_card(index)
        c = self.card(index)
        if not c or not c["lista"]:
            raise PreyError("Role a cartela antes de escolher.")
        if c["pk"] is not None:
            raise PreyError("O Pokémon desta cartela já foi escolhido hoje.")
        if pk not in c["lista"]:
            raise PreyError("Escolha um Pokémon da lista da cartela.")
        await self._ask({"t": "prey.escolher", "cartela": index, "dia": day_key(self._now_ms()), "pk": pk},
                        "preyEscolheu")
        log.info("[%s] prey: cartela %s, escolhido %s", self.conn.acc.name, index + 1, self._name(pk))

    # ------------------------------------------------------------ caçar
    def _current_slug(self) -> str | None:
        if self.conn.estado.get("noCentro"):
            return None
        session = self.conn.hunt.session
        return self.conn.estado.get("huntSlug") or (session.slug if session else None)

    def target_slug(self) -> str | None:
        """A hunt do Pokémon da Prey que está sendo caçada, ou None."""
        control = self.conn.control
        if control is None or not control.prey_on:
            return None
        pk = _id(control.prey.get("pk"))
        hunt = self._hunt_view(pk, self.areas_of(int(control.prey.get("card") or 0))) if pk is not None else None
        return hunt["slug"] if hunt and hunt["allowed"] else None

    def start(self, index: int, *, back: bool = True, scheduled: bool = False) -> None:
        self._check_card(index)
        c = self.card(index)
        if not c or c["pk"] is None:
            raise PreyError("Escolha o Pokémon da Prey antes de caçar.")
        hunt = self._hunt_view(c["pk"], self.areas_of(index))
        if hunt is None:
            raise PreyError(f"Nenhuma hunt desta conta tem {self._name(c['pk'])}.")
        if not hunt["allowed"]:
            raise PreyError(f"A hunt {hunt['name']} pede nível {hunt['level']}.")
        control = self.conn.control
        if control.paused:
            control.resume()                    # pedir para caçar a Prey é retomar a conta
        self.conn.pending_center = False
        current = self._current_slug()
        previous = control.prey.get("before") if control.prey_on else current
        control.set_prey({"on": True, "card": index, "pk": c["pk"], "day": day_key(self._now_ms()),
                          "back": bool(back), "before": previous, "scheduled": scheduled,
                          "areas": control.prey.get("areas") or {}})
        if current != hunt["slug"]:
            self.conn.queue_hunt(hunt["slug"], source="prey")
        log.info("[%s] prey: caçando %s em %s", self.conn.acc.name, self._name(c["pk"]), hunt["name"])

    def stop(self, reason: str = "parada pelo painel") -> None:
        """Solta a conta e devolve à estratégia: a conta não fica parada."""
        control = self.conn.control
        if control is None or not control.prey_on:
            return
        cfg = control.prey
        prey_slug = self.target_slug()
        control.set_prey({**cfg, "on": False, "scheduled": False})
        pending_prey = self.conn.pending_hunt is not None and self.conn.pending_source == "prey"
        if pending_prey:
            self.conn.queue_hunt(None)
        if control.off:                              # Perfil de Hunt "Nenhum": volta a ficar parada
            log.info("[%s] prey: %s; a conta volta a ficar parada", self.conn.acc.name, reason)
            self.conn.request_center()
            return
        log.info("[%s] prey: %s; voltando à estratégia", self.conn.acc.name, reason)
        if self.conn.huntmode is not None and self.conn.huntmode.config()["mode"] != "off":
            self.conn.huntmode.reevaluate()          # o modo automático escolhe de novo já
        before = cfg.get("before")
        if not before or before == prey_slug:           # já estava na hunt da Prey quando começou: volta ao perfil
            before = self._strategy_slug() or before
        if before and before != self._current_slug():
            self.conn.queue_hunt(before)

    def _strategy_slug(self) -> str | None:
        """A hunt fixa do perfil ativo (quando a conta não caçava nada antes da Prey)."""
        acc = self.conn.acc.index
        active = self.store.get_setting(f"profile_active:{acc}")
        try:
            profiles = json.loads(self.store.get_setting("profiles_json") or "[]")
        except ValueError:
            return self.conn.acc.hunt_slug
        for p in profiles:
            if isinstance(p, dict) and str(p.get("id")) == active:
                return (p.get("data") or {}).get("hunt")
        return self.conn.acc.hunt_slug

    def tick(self) -> None:
        self._schedule_step()
        control = self.conn.control
        if control is None or not control.prey_on or not self.conn.can_send:
            return
        cfg = control.prey
        index = int(cfg.get("card") or 0)
        if cfg.get("day") != day_key(self._now_ms()):
            return self.stop("a Prey do dia acabou")
        if not isinstance(self._auto().get("prey"), dict):
            return                                    # o jogo ainda não mandou as cartelas
        c = self.card(index)
        if c is None or c["pk"] != _id(cfg.get("pk")):
            if cfg.get("back", True) or c is None:
                return self.stop("a Prey foi trocada")
            if c["pk"] is None:
                return                                # trocando: espera a nova escolha
            cfg = {**cfg, "pk": c["pk"]}
            control.set_prey(cfg)
        hunt = self._hunt_view(c["pk"], self.areas_of(index))
        if hunt is None or not hunt["allowed"]:
            return self.stop("a hunt da Prey não está liberada")
        if control.blocker("prey") or self.conn.tower_busy or self.conn.boss.busy or self.conn.boss.active():
            return
        if control.topcatch_on and control.topcatch_over_prey:
            return                                    # a regra "Top Catch antes da Prey" está ligada: a run termina primeiro
        if self._current_slug() != hunt["slug"] and self.conn.pending_hunt != hunt["slug"]:
            self.conn.queue_hunt(hunt["slug"], source="prey")

    async def run_forever(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - nunca derruba a conta
                log.exception("[%s] erro na Prey", self.conn.acc.name)
            await asyncio.sleep(3.0)
