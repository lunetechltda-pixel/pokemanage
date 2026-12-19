"""Aviso de captura: espécies, Shiny, P4+ e nota mínima (aceita vírgula ou ponto). Só dá para saber depois da captura."""
import pytest

from capture_alerts import CaptureAlerts, attach, parse_grade
from capture_tracker import CaptureTracker
from test_actions_api import H, env  # noqa: F401  (fixture: 1 conta online sem rede)

PERFECT4 = {"hp": 32, "atk": 32, "def": 32, "spAtk": 32, "spDef": 10, "speed": 5}
WEAK = {"hp": 1, "atk": 2, "def": 3, "spAtk": 4, "spDef": 5, "speed": 6}


class MemStore:
    def __init__(self):
        self.d = {}

    def get_setting(self, k):
        return self.d.get(k, "")

    def set_setting(self, k, v):
        self.d[k] = v


def alerts(**cfg):
    a = CaptureAlerts(MemStore(), 1)
    if cfg:
        a.configure(**cfg)
    return a


# ---------------------------------------------------------------- a nota digitada
@pytest.mark.parametrize("raw,expected", [("3,8", 3.8), ("4.3", 4.3), (4.5, 4.5), (" 4,5 ", 4.5), ("0", 0.0), (10, 10.0), ("7", 7.0)])
def test_the_grade_accepts_comma_or_dot(raw, expected):
    assert parse_grade(raw) == expected


@pytest.mark.parametrize("raw", ["abc", "11", "-1", "4,3,2", float("nan"), "1e9", True])
def test_a_bad_grade_is_refused(raw):
    with pytest.raises(ValueError):
        parse_grade(raw)


@pytest.mark.parametrize("raw", [None, ""])
def test_an_empty_grade_means_no_grade_filter(raw):
    assert parse_grade(raw) is None


# ---------------------------------------------------------------- configuração
def test_by_default_nothing_is_announced():
    a = alerts()
    assert a.config() == {"on": False, "species": [], "p4": False, "p45": False, "shiny": False, "minGrade": None}
    assert a.reasons({"name": "Mew", "shiny": True}, 9.9, 6) == []


def test_the_config_is_kept_and_cleaned():
    a = alerts(on=True, species=["Dratini", " dratini ", "", "Mew"], p4=True, shiny=True, min_grade="4,3")
    assert a.config() == {"on": True, "species": ["Dratini", "Mew"], "p4": True, "p45": False, "shiny": True, "minGrade": 4.3}


def test_turning_it_on_without_any_criterion_is_refused():
    with pytest.raises(ValueError, match="critério"):
        alerts(on=True)
    alerts(on=False)                                                      # desligado pode ficar vazio


def test_the_grade_in_the_config_is_checked_too():
    with pytest.raises(ValueError, match="nota"):
        alerts(on=True, min_grade="onze")


# ---------------------------------------------------------------- quando avisa
def test_each_criterion_alone_is_enough():
    a = alerts(on=True, species=["Dratini"], p4=True, shiny=True, min_grade="4,3")
    assert a.reasons({"name": "Dratini"}, 1.0, 0) == ["espécie na lista"]
    assert a.reasons({"name": "Pidgey", "shiny": True}, 1.0, 0) == ["Shiny"]
    assert a.reasons({"name": "Pidgey"}, 1.0, 4) == ["P4"]
    assert a.reasons({"name": "Pidgey"}, 4.3, 0) == ["P4", "nota 4,3 ou mais"]
    assert a.reasons({"name": "Pidgey"}, 3.99, 3) == []
    assert a.reasons({"name": "dratini", "shiny": True}, 5.0, 5) == ["espécie na lista", "Shiny", "P4", "nota 4,3 ou mais"]


def test_only_the_marked_criteria_count():
    a = alerts(on=True, shiny=True)
    assert a.reasons({"name": "Pidgey"}, 9.9, 6) == []
    assert alerts(on=True, min_grade="3,8").reasons({"name": "X"}, 3.8, 0) == ["nota 3,8 ou mais"]
    assert alerts(on=False, shiny=True).reasons({"name": "X", "shiny": True}, 1, 0) == []


def test_without_a_grade_the_grade_filter_does_not_fire():
    a = alerts(on=True, min_grade="4")
    assert a.reasons({"name": "X"}, None, 0) == []


# ---------------------------------------------------------------- ligado ao contador de capturas
def test_the_tracker_hands_each_captured_pokemon_to_the_alert():
    seen = []
    estado = {"pokemons": [{"id": 1, "speciesId": 25, "ivs": WEAK}]}
    t = CaptureTracker(clock=lambda: 0.0, grade=lambda pk: pk.get("nota"))
    t.on_pokemon = lambda pk, grade, perfect: seen.append((pk["id"], grade, perfect))
    t.reset(estado)
    t.caught()
    estado["pokemons"] = [*estado["pokemons"], {"id": 2, "speciesId": 25, "ivs": PERFECT4, "nota": 7.5}]
    t.update(estado)
    assert seen == [(2, 7.5, 4)]


# ---------------------------------------------------------------- rotas
def test_the_routes_need_login(env):  # noqa: F811
    c, _, acc_id, _ = env
    assert c.get(f"/api/accounts/{acc_id}/capture-alerts").status_code == 401
    assert c.put(f"/api/accounts/{acc_id}/capture-alerts", json={"on": False}).status_code == 401


def test_saving_and_reading_back_with_a_comma_grade(env):  # noqa: F811
    c, conn, acc_id, store = env
    attach(conn, store)
    url = f"/api/accounts/{acc_id}/capture-alerts"
    r = c.put(url, json={"on": True, "species": ["Mew"], "p4": True, "shiny": False, "minGrade": "4,3"}, headers=H)
    assert r.status_code == 200 and r.json()["minGrade"] == 4.3
    got = c.get(url, headers=H).json()
    assert got["on"] is True and got["species"] == ["Mew"] and got["p4"] is True and got["minGrade"] == 4.3
    assert "suggestions" in got


def test_a_bad_save_is_refused_with_the_reason(env):  # noqa: F811
    c, conn, acc_id, store = env
    attach(conn, store)
    url = f"/api/accounts/{acc_id}/capture-alerts"
    assert "critério" in c.put(url, json={"on": True}, headers=H).json()["error"]
    assert c.put(url, json={"on": True, "shiny": True, "minGrade": "99"}, headers=H).status_code == 400
    assert c.get("/api/accounts/999/capture-alerts", headers=H).status_code == 404


def test_a_matching_capture_sends_a_notification(env):  # noqa: F811
    c, conn, acc_id, store = env
    attach(conn, store)
    sent = []
    conn.notifier.send = lambda title, desc="", color=0, fields=None, thumbnail=None: sent.append((title, desc, fields))
    conn.capalerts.configure(on=True, shiny=True, p4=True)
    conn.captures.on_pokemon({"id": 9, "speciesId": 25, "name": "Pikachu", "shiny": True}, 4.3, 4)
    assert len(sent) == 1
    assert "Pikachu" in sent[0][1] and "Shiny" in sent[0][1] and "P4" in sent[0][1]
    conn.captures.on_pokemon({"id": 10, "speciesId": 25, "name": "Pikachu"}, 3.9, 1)
    assert len(sent) == 1                                                 # sem critério batendo: não avisa


def test_the_card_counter_follows_the_alert_criteria(env):  # noqa: F811
    c, conn, acc_id, store = env
    attach(conn, store)
    conn.notifier.send = lambda *a, **k: None
    conn.captures.grade = lambda pk: 4.3
    conn.captures._known = set()
    conn.capalerts.configure(on=True, shiny=True)
    conn.captures.caught()
    conn.captures.update({"pokemons": [{"id": 1, "speciesId": 25, "shiny": True, "ivs": {"a": 10}}]})
    conn.captures.caught()
    conn.captures.update({"pokemons": [{"id": 1, "speciesId": 25, "shiny": True, "ivs": {"a": 10}},
                                       {"id": 2, "speciesId": 25, "ivs": {"a": 10}}]})
    n = conn.captures.counts()
    assert n["total"] == 2 and n["alert"] == 1                            # só o Shiny bateu no que foi marcado
    from telemetry import account_snapshot
    assert account_snapshot(conn)["captured"]["alert"] == 1
    conn.capalerts.configure(on=False)
    conn.captures.caught()
    conn.captures.update({"pokemons": [{"id": i, "speciesId": 25, "shiny": True, "ivs": {"a": 10}} for i in (1, 2, 3)]})
    assert conn.captures.counts()["alert"] == 1                           # aviso desligado: não conta nada novo


def test_p45_and_p4_follow_the_grade():
    a = alerts(on=True, p45=True)
    assert a.reasons({"name": "X"}, 4.5, 0) == ["P4,5"]
    assert a.reasons({"name": "X"}, 4.49, 6) == []
    assert alerts(on=True, p4=True).reasons({"name": "X"}, 4.0, 0) == ["P4"]


def test_the_tracker_keeps_the_listed_captures_of_the_session():
    estado = {"pokemons": []}
    t = CaptureTracker(clock=lambda: 0.0, grade=lambda pk: pk["nota"])
    t.on_pokemon = lambda pk, grade, perfect: bool(pk.get("shiny"))
    t.reset(estado)
    for i, shiny in ((1, False), (2, True), (3, True)):
        t.caught()
        estado["pokemons"] = [*estado["pokemons"], {"id": i, "speciesId": 25, "ivs": WEAK, "nota": 3.0, "shiny": shiny}]
        t.update(estado)
    assert [x["id"] for x in t.listed()] == [3, 2] and t.listed()[0]["name"] == "Pikachu" and t.counts()["alert"] == 2
    other = CaptureTracker()
    other.load(t.dump())
    assert [x["id"] for x in other.listed()] == [3, 2] and other.counts()["alert"] == 2
    other.clear()
    assert other.listed() == []
