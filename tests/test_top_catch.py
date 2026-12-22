"""Top Catch: sorteios por dia, prioridade (Prey > Top Catch > hunt), 3 mortes sem captura e choque com a Torre."""
import json
import random
import time

import pytest

import top_catch as tc
from hunt_control import HuntControl
from top_catch import TopCatch


class MemStore:
    def __init__(self):
        self.d = {}

    def get_setting(self, k):
        return self.d.get(k, "")

    def set_setting(self, k, v):
        self.d[k] = v

    def get_flag(self, k):
        return False

    def set_flag(self, k, v):
        pass


class Tower:
    def __init__(self, cfg=None):
        self.cfg = {"tower": False, "hour": 18, "minute": 0, "jitter": 20, **(cfg or {})}

    def config(self):
        return self.cfg


class Conn:
    def __init__(self, store):
        self.acc = type("A", (), {"index": 1, "name": "Ash"})()
        self.can_send = True
        self.tower_busy = False
        self.estado = {"level": 100}
        self.hunts = [{"slug": "rattata-route", "nivel": 1, "especies": [{"pokeId": 19, "nome": "Rattata", "pontos": 10}]},
                      {"slug": "pidgey-route", "nivel": 2, "especies": [{"pokeId": 16, "nome": "Pidgey", "pontos": 10}]},
                      {"slug": "zubat-cave", "nivel": 3, "especies": [{"pokeId": 41, "nome": "Zubat", "pontos": 10}]}]
        self.pending_hunt = None
        self.hunt = type("H", (), {"session": None})()
        self.boss = type("B", (), {"busy": False, "active": staticmethod(lambda: False)})()
        self.antiwipe = type("W", (), {"state": "idle", "resume_slug": None})()
        self.return_to_hunt = type("R", (), {"last_slug": None})()
        self.towerraid = Tower()
        self.queued = []
        self.control = HuntControl(self, store, clock=lambda: 0.0)

    def queue_hunt(self, slug, source="auto"):
        if self.control.blocker(source) is not None:
            return False
        self.queued.append((slug, source))
        self.pending_hunt = slug
        return True


def at(hour, minute=0, day=9):
    return time.mktime((2026, 12, day, hour, minute, 0, 0, 0, -1))      # 9/12/2026 é uma quarta


def make(now=None, species=("Rattata", "Pidgey"), tower=None, **cfg):
    store = MemStore()
    conn = Conn(store)
    clock = {"t": now if now is not None else at(9)}
    t = TopCatch(conn, store, clock=lambda: clock["t"], rng=random.Random(3))
    if tower:
        conn.towerraid = Tower(tower)
    base = {"on": True, "species": list(species), "start": "10:00", "end": "12:00", "durMin": 30, "durMax": 90, "capMin": 2, "capMax": 4}
    t.configure(**{**base, **cfg})
    return t, conn, clock


def run_until(t, clock, until, step=1.0):
    slug = None
    while clock["t"] < until:
        clock["t"] += step
        slug = t.tick() or slug
    return slug


def test_species_names_are_resolved_to_the_game_spelling_and_unknown_ones_refused():
    assert tc.resolve_species("rattata, PIDGEY\nZubat") == ["Rattata", "Pidgey", "Zubat"]
    with pytest.raises(ValueError, match="desconhecida"):
        tc.resolve_species(["Rattata", "Naoexiste"])
    with pytest.raises(ValueError):
        tc.clean({"on": True, "species": []})


def test_validation_of_ranges_and_times():
    with pytest.raises(ValueError):
        tc.clean({"durMin": 90, "durMax": 30})
    with pytest.raises(ValueError):
        tc.clean({"capMin": 10, "capMax": 5})
    with pytest.raises(ValueError):
        tc.clean({"start": "25:00"})
    assert tc.clean({"start": "9:05"})["start"] == "09:05"


def test_the_day_plan_is_drawn_inside_the_ranges_once_and_kept():
    t, conn, clock = make()
    t.tick()
    plan = json.loads(t.store.d["topcatch_state:1"])["plan"]
    hour = time.localtime(plan["start"]).tm_hour
    assert 10 <= hour <= 12 and plan["dur"] == 0 and plan["caps"] == 10
    t.tick()
    assert json.loads(t.store.d["topcatch_state:1"])["plan"] == plan


def test_it_waits_for_the_drawn_time_then_hunts_the_first_species():
    t, conn, clock = make()
    assert t.tick() is None and not t.active()
    start = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"]
    clock["t"] = start + 1
    assert t.tick() == "rattata-route" and t.active()
    assert conn.control.topcatch_on and t.wants("Qualquer")


def test_priority_prey_over_top_catch_over_the_chosen_hunt():
    t, conn, clock = make()
    t.tick()
    clock["t"] = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"] + 1
    t.tick()
    assert conn.queue_hunt("dragonite") is False                  # a hunt escolhida espera o Top Catch
    assert conn.queue_hunt("rattata-route", source="topcatch") is True
    conn.control.set_prey({"on": True, "card": 0, "pk": 19})
    assert conn.queue_hunt("rattata-route", source="topcatch") is False    # a Prey passa na frente
    assert t.tick() is None                                       # e o relógio da run não anda
    before = json.loads(t.store.d["topcatch_state:1"])["plan"]["ran"]
    clock["t"] += 600
    t.tick()
    assert json.loads(t.store.d["topcatch_state:1"])["plan"]["ran"] == before


def test_three_deaths_without_a_capture_move_to_the_next_species_and_a_capture_resets_the_count():
    t, conn, clock = make()
    t.tick()
    clock["t"] = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"] + 1
    assert t.tick() == "rattata-route"
    die = {"t": "batalha", "ev": [{"k": "morte", "quem": "jogador", "nome": "Blastoise"}]}
    t.handle_frame(die)
    t.handle_frame(die)
    t.on_caught("Zubat")                                          # capturou: zera as mortes
    t.handle_frame(die)
    t.handle_frame(die)
    clock["t"] += 1
    t.tick()
    assert t._target == "Rattata"
    t.handle_frame(die)                                           # 3 mortes seguidas sem captura
    clock["t"] += 20
    assert t.tick() == "pidgey-route" and t._target == "Pidgey"
    assert any("próxima espécie" in e["text"] for e in t.events)


def test_the_run_ends_with_the_drawn_captures_and_does_not_repeat_the_same_day():
    t, conn, clock = make(until=2)
    t.tick()
    clock["t"] = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"] + 1
    t.tick()
    t.on_caught("Pidgey")
    t.on_caught("Zubat")
    clock["t"] += 1
    t.tick()
    assert not t.active() and not conn.control.topcatch_on
    clock["t"] += 3 * 3600
    assert t.tick() is None and not t.active()                    # hoje não repete
    clock["t"] = at(10, 30, day=10)                               # amanhã, novo sorteio
    t.tick()
    assert json.loads(t.store.d["topcatch_state:1"])["plan"]["day"] == "2026-12-10"


def started(**kw):
    t, conn, clock = make(**kw)
    t.tick()
    clock["t"] = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"] + 1
    t.tick()
    return t, conn, clock


def test_the_run_is_not_cut_by_time_only_by_captures_or_species():
    t, conn, clock = started(durMin=30, durMax=30, capMin=50, capMax=50)
    run_until(t, clock, clock["t"] + 3 * 3600, step=5.0)
    assert t.active() and json.loads(t.store.d["topcatch_state:1"])["plan"]["status"] == "running"


def test_a_hunt_the_game_does_not_accept_gives_way_to_the_next_species():
    t, conn, clock = started()
    conn.estado["huntSlug"] = "zubat-cave"            # o pedido saiu, mas a conta continua na hunt antiga
    slug = run_until(t, clock, clock["t"] + 130)
    assert slug == "pidgey-route"
    assert any("não aceitou" in e["text"] for e in t.events)


def test_the_badge_says_why_the_run_is_not_hunting():
    t, conn, clock = make()
    t.tick()
    start = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"]
    assert t.badge()["wait"] == "às " + time.strftime("%H:%M", time.localtime(start))
    conn.control.set_prey({"on": True})
    clock["t"] = start + 1
    t.tick()
    assert t.badge()["wait"] == "a Prey tem prioridade"


def test_species_without_an_unlocked_hunt_are_skipped():
    t, conn, clock = make(species=["Mewtwo", "Pidgey"])
    t.tick()
    clock["t"] = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"] + 1
    assert t.tick() == "pidgey-route"
    assert any("nenhuma hunt liberada" in e["text"] for e in t.events)


def test_it_does_not_start_while_the_account_is_in_the_tower():
    t, conn, clock = make()
    t.tick()
    clock["t"] = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"] + 1
    conn.tower_busy = True
    assert t.tick() is None and not t.active()
    conn.tower_busy = False
    assert t.tick() == "rattata-route"


# ---------------------------------------------------------------- choque de horário com a Torre
def test_a_top_catch_window_that_overlaps_the_tower_is_refused():
    with pytest.raises(ValueError, match="bate com a Torre"):
        make(tower={"tower": True, "hour": 11, "minute": 0, "jitter": 10})
    t, *_ = make(tower={"tower": True, "hour": 18, "minute": 0, "jitter": 20})       # 18:00 não toca 10:00–13:30
    assert t.conflict() is None


def test_overlap_math_crosses_midnight_and_ignores_a_disabled_tower():
    assert tc.overlaps((23 * 60, 25 * 60), (30, 90))
    assert not tc.overlaps((600, 700), (700, 800))
    cfg = tc.clean({"on": True, "species": ["Rattata"], "start": "10:00", "end": "11:00"})
    assert tc.conflict(cfg, {"tower": False, "hour": 10, "minute": 0, "jitter": 0}) is None


def test_a_tower_time_changed_later_shows_a_conflict_and_blocks_the_run():
    t, conn, clock = make()
    conn.towerraid = Tower({"tower": True, "hour": 10, "minute": 30, "jitter": 0})          # horário só desta conta
    assert "bate com a Torre" in t.conflict()
    assert t.badge()["conflict"] and t.badge()["active"] is False
    t.tick()
    clock["t"] = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"] + 1
    assert t.tick() is None and not t.active()
    assert any("Não começo a run" in e["text"] for e in t.events)


def test_the_badge_shows_the_run_for_the_dashboard():
    t, conn, clock = make()
    assert t.badge()["active"] is False and t.badge()["conflict"] is None      # ligado e esperando: só o placar da semana
    t.tick()
    clock["t"] = json.loads(t.store.d["topcatch_state:1"])["plan"]["start"] + 1
    t.tick()
    b = t.badge()
    assert b["active"] and b["species"] == "Rattata" and b["caps"] >= 2 and b["leftMin"] is None and b["wait"] is None


def test_week_progress_counts_listed_species_caught_this_week_even_outside_a_run():
    t, conn, clock = make(species=("Rattata", "Pidgey", "Zubat"))
    assert t.progress() == {"done": 0, "total": 3}
    t.on_caught("Pidgey")
    t.on_caught("pidgey")                       # a mesma espécie não conta duas vezes
    t.on_caught("Charizard")                    # fora da lista da semana: não conta
    assert t.progress() == {"done": 1, "total": 3}
    assert t.badge()["week"] == {"done": 1, "total": 3} and t.card()["week"]["done"] == 1
    clock["t"] += 8 * 86400                     # semana nova: o placar zera
    assert t.progress() == {"done": 0, "total": 3}


def test_capturable_lists_the_species_of_the_unlocked_hunts_of_all_accounts_without_repeats():
    t, conn, _ = make()
    other = Conn(MemStore())
    other.estado = {"level": 2}
    other.hunts = conn.hunts
    names = [s["name"] for s in tc.capturable([conn, other])]
    assert names == ["Rattata", "Pidgey", "Zubat"]
    assert tc.capturable([other])[-1]["name"] == "Pidgey"                  # o nível 2 não chega na hunt do Zubat
    assert len(tc.capturable([])) > 100                                    # nenhuma conta com hunts: a Pokédex inteira


# ---------------------------------------------------------------- sempre ligado, "caçar até N" e taxa de abates
def plan_of(t):
    return json.loads(t.store.d["topcatch_state:1"])["plan"]


def hunting(t, conn, clock, slug, kills, seconds):
    """A conta caça `seconds` segundos em `slug` e abate `kills` = {nome: quantos} (um quadro de batalha por segundo)."""
    conn.estado["huntSlug"] = slug
    left = [name for name, n in kills.items() for _ in range(n)]
    t.handle_frame({"t": "batalha", "ev": []})
    for i in range(seconds):
        clock["t"] += 1
        ev = [{"k": "morte", "quem": "selvagem", "nome": left.pop()}] if left else []
        t.handle_frame({"t": "batalha", "ev": ev})


def test_always_mode_starts_at_once_and_ignores_the_tower_schedule():
    t, conn, clock = make(now=at(3), scheduleMode="always", tower={"tower": True, "hour": 3, "minute": 0, "jitter": 0})
    assert t.conflict() is None
    assert t.tick() == "rattata-route" and t.active()
    assert plan_of(t)["dur"] == 0 and t.badge()["leftMin"] is None
    run_until(t, clock, clock["t"] + 4 * 3600, step=5.0)
    assert t.active()                                             # sem limite de tempo


def test_until_n_captures_ends_the_run_and_goes_back_to_the_previous_hunt():
    t, conn, clock = make(scheduleMode="always", until=2, species=["Rattata", "Pidgey", "Zubat"])
    conn.estado["huntSlug"] = "dragon-den"
    assert t.tick() == "rattata-route"
    conn.estado["huntSlug"] = "rattata-route"
    t.on_caught("Rattata")
    clock["t"] += 1
    assert t.tick() == "pidgey-route"                             # capturou o alvo: próximo
    conn.estado["huntSlug"], conn.pending_hunt = "pidgey-route", None
    t.on_caught("Pidgey")
    clock["t"] += 30
    assert t.tick() == "dragon-den" and not t.active() and not conn.control.topcatch_on
    assert any("bateu o limite de 2" in e["text"] for e in t.events)


def test_the_run_ends_when_every_species_was_already_caught_this_week():
    t, conn, clock = make(scheduleMode="always", until=0)
    t.on_caught("Rattata")
    t.on_caught("Pidgey")
    assert t.tick() is None and not t.active()
    assert any("já foram capturadas" in e["text"] for e in t.events)


def test_kill_rates_are_measured_per_species_and_order_the_targets():
    t, conn, clock = make(scheduleMode="always", species=["Rattata", "Pidgey", "Zubat"])
    hunting(t, conn, clock, "rattata-route", {"Rattata": 20}, 200)
    hunting(t, conn, clock, "zubat-cave", {"Zubat": 100}, 200)
    rates = {r["name"]: r["perMin"] for r in t.rates(["Rattata", "Pidgey", "Zubat"])}
    assert rates == {"Rattata": 6.0, "Pidgey": None, "Zubat": 30.0}
    assert json.loads(t.store.d["killrates:1"])["hunts"]["zubat-cave"]["kills"]["zubat"] > 0
    assert t.tick() is None and t._target == "Zubat"              # a maior taxa primeiro (a conta já está lá)
    t.on_caught("Zubat")
    clock["t"] += 20
    assert t.tick() == "rattata-route"                            # medida antes da sem medição


def test_the_minimum_kill_rate_drops_slow_species_in_the_chosen_unit():
    t, conn, clock = make(scheduleMode="always", species=["Rattata", "Zubat"], rateMin=600, rateUnit="h")
    hunting(t, conn, clock, "rattata-route", {"Rattata": 20}, 200)          # 6/min = 360/h
    assert t.tick() == "zubat-cave"                               # sem medição: caça uma vez para medir
    hunting(t, conn, clock, "zubat-cave", {"Zubat": 10}, 200)               # 3/min: também abaixo
    assert t.tick() == "rattata-route" and not t.active()         # volta para a hunt de antes
    assert any("mínimo de 600 abates/h" in e["text"] for e in t.events)


def test_old_configs_keep_their_capture_ceiling_and_the_window_schedule():
    cfg = tc.clean({"on": True, "species": ["Rattata"], "start": "10:00", "end": "11:00", "capMin": 3, "capMax": 7})
    assert cfg["until"] == 7 and cfg["scheduleMode"] == "window" and cfg["rateMin"] == 0
    with pytest.raises(ValueError, match="sempre ligado"):
        tc.clean({"scheduleMode": "talvez"})


def test_the_species_list_has_no_artificial_limit():
    from game_data import POKEMON_NAMES

    names = list(dict.fromkeys(POKEMON_NAMES.values()))[:500]
    assert len(tc.resolve_species(names)) == 500


def test_missing_mode_sweeps_the_reachable_species_from_the_first_map_up():
    t, conn, clock = make(now=at(10), species=(), missing=True, start="09:00", end="09:30", scheduleMode="always", until=0)
    t.on_caught("Rattata")                                  # já pontuou nesta semana
    assert t.tick() == "pidgey-route"                       # a próxima do mapa mais baixo
    t.on_caught("Pidgey")
    assert t.tick() == "zubat-cave"
    assert [s["name"] for s in t.card()["pending"]] == ["Zubat"]
    assert t.card()["pending"][0]["id"] == 41
    assert t.progress() == {"done": 2, "total": 3}


def test_missing_mode_skips_species_measured_below_the_minimum_kill_rate():
    t, conn, clock = make(now=at(10), species=(), missing=True, scheduleMode="always", until=0, rateMin=60)
    t._rate_data = {"rattata-route": {"sec": 600.0, "kills": {"rattata": 50}},       # 5 por minuto
                    "pidgey-route": {"sec": 600.0, "kills": {"pidgey": 900}}}       # 90 por minuto
    assert t.tick() == "pidgey-route"


def test_missing_mode_can_be_turned_on_without_a_list_and_waits_for_the_map_to_load():
    assert tc.clean({"on": True, "missing": True})["missing"] is True
    t, conn, clock = make(now=at(10), species=(), missing=True, scheduleMode="always", until=0)
    hunts, conn.hunts = conn.hunts, []
    assert t.tick() is None                                 # hunts ainda não carregadas: não encerra o dia
    conn.hunts = hunts
    assert t.tick() == "rattata-route"


def test_the_shape_of_the_games_top_catch_reply_goes_to_the_log_once_without_values(caplog):
    t, conn, clock = make()
    frame = {"t": "topcatch", "semana": 3, "capturadas": [{"pokeId": 19, "nome": "Rattata"}]}
    with caplog.at_level("INFO", logger="top_catch"):
        t.handle_frame(frame)
        t.handle_frame(frame)
    lines = [r.getMessage() for r in caplog.records if "resposta do jogo" in r.getMessage()]
    assert len(lines) == 1
    assert "capturadas: lista[1] de {nome: str, pokeId: int}" in lines[0] and "Rattata" not in lines[0]
