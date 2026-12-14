"""Modo Bestiário: leva cada espécie até uma meta de abates sorteada numa faixa, e troca para a próxima."""
import random

import pytest

import profile_form
from hunt import HuntSession
from hunt_mode import HuntMode
from bestiary_hunt import BestiaryHunter, bestiary_species
from pokedex_hunt import SKIP_NO_KILL_S
from profiles import summary
from test_routes import rig  # noqa: F401  (fixture: conexão online sem rede)

HUNTS = [
    {"slug": "charizard", "nome": "Charizard", "nivel": 200, "especies": [{"pokeId": 6, "nome": "Charizard", "pontos": 10}]},
    {"slug": "caterpie", "nome": "Caterpie", "nivel": 5, "especies": [{"pokeId": 10, "nome": "Caterpie", "pontos": 10}]},
    {"slug": "onix", "nome": "Onix", "nivel": 30, "especies": [{"pokeId": 95, "nome": "Onix", "pontos": 10}]},
    {"slug": "outland-gengar", "nome": "Gengar", "nivel": 150, "area": "outland",
     "especies": [{"pokeId": 94, "nome": "Gengar", "pontos": 10}]},
]


def kills(rig, **by_id):
    """kills(r, p10=25000): o que o jogo informa em estado.pokedex."""
    rig.conn.estado["pokedex"] = {key[1:]: {"k": n, "c": 0} for key, n in by_id.items()}


@pytest.fixture
def bst(rig):  # noqa: F811
    rig.conn.hunts.clear()
    rig.conn.hunts.extend(HUNTS)
    rig.conn.estado.update(level=300, noCentro=False, pokedex={})
    rig.conn.huntmode = HuntMode(rig.conn, rig.store)
    rig.conn.huntmode.configure(mode="bestiary", bestiary_min=25_000, bestiary_max=30_000)
    rig.hunter = BestiaryHunter(rig.conn, rig.store, clock=lambda: rig.t[0], rng=random.Random(7))
    return rig


def arrive(r, slug):
    r.conn.pending_hunt = None
    r.conn.estado["huntSlug"] = slug
    r.conn.hunt.session = HuntSession(slug=slug)


def next_hunt(r):
    r.t[0] += 20
    return r.hunter.tick()


def start(r):
    """Primeira escolha: a conta de teste sai de onde está e chega no alvo."""
    arrive(r, "lugar-nenhum")
    slug = next_hunt(r)
    arrive(r, slug)
    r.hunter.tick()
    return slug


def test_outland_does_not_count_for_the_bestiary():
    assert [s["name"] for s in bestiary_species(HUNTS, 300)] == ["Caterpie", "Onix", "Charizard"]


def test_only_species_below_the_minimum_are_hunted(bst):
    kills(bst, p10=25_000, p6=90_000)
    assert start(bst) == "onix"


def test_the_goal_is_drawn_inside_the_range_and_shown_on_the_card(bst):
    start(bst)
    card = bst.hunter.card()
    assert 25_000 <= card["goal"] <= 30_000
    assert card["target"] and card["missing"] == 3 and card["kills"] == 0


def test_different_goals_are_drawn_for_different_species(bst):
    goals = set()
    for _ in range(3):
        start(bst)
        card = bst.hunter.card()
        goals.add(card["goal"])
        done = {s["name"]: s["pokeId"] for s in bst.hunter.species()}[card["target"]]
        bst.conn.estado["pokedex"][str(done)] = {"k": card["goal"]}
    assert len(goals) == 3


def test_stays_past_the_minimum_until_the_drawn_goal(bst):
    kills(bst, p95=90_000, p6=90_000)                 # só falta o Caterpie
    assert start(bst) == "caterpie"
    goal = bst.hunter.card()["goal"]
    kills(bst, p95=90_000, p6=90_000, p10=goal - 1)   # já passou do mínimo, falta 1 para a meta
    assert next_hunt(bst) is None
    assert bst.hunter.card()["target"] == "Caterpie"


def test_moves_on_when_the_goal_is_reached(bst):
    kills(bst, p6=90_000)
    first = start(bst)
    card = bst.hunter.card()
    first_id = {"caterpie": 10, "onix": 95}[first]
    bst.conn.estado["pokedex"][str(first_id)] = {"k": card["goal"]}
    other = next_hunt(bst)
    assert other in ("caterpie", "onix") and other != first
    assert any("meta" in e["text"].lower() for e in bst.hunter.events)


def test_the_goal_survives_restarting_the_app(bst):
    start(bst)
    before = bst.hunter.card()
    again = BestiaryHunter(bst.conn, bst.store, clock=lambda: bst.t[0], rng=random.Random(99))
    bst.t[0] += 20
    again.tick()
    assert (again.card()["target"], again.card()["goal"]) == (before["target"], before["goal"])


def test_a_new_range_draws_a_new_goal(bst):
    start(bst)
    bst.conn.huntmode.configure(mode="bestiary", bestiary_min=50_000, bestiary_max=55_000)
    next_hunt(bst)
    assert 50_000 <= bst.hunter.card()["goal"] <= 55_000


def test_a_species_the_team_cannot_beat_is_skipped(bst):
    first = start(bst)
    bst.t[0] += SKIP_NO_KILL_S + 1
    assert bst.hunter.tick() not in (None, first)


def test_nothing_to_do_when_every_species_reached_the_minimum(bst):
    kills(bst, p10=25_000, p95=25_000, p6=25_000)
    assert next_hunt(bst) is None
    assert any("completo" in e["text"].lower() for e in bst.hunter.events)


def test_stays_out_of_the_way_in_other_modes(bst):
    bst.conn.huntmode.configure(mode="xp")
    assert next_hunt(bst) is None and bst.hunter.card() is None


def test_range_must_make_sense(bst):
    with pytest.raises(ValueError):
        bst.conn.huntmode.configure(mode="bestiary", bestiary_min=30_000, bestiary_max=25_000)
    with pytest.raises(ValueError):
        bst.conn.huntmode.configure(mode="bestiary", bestiary_min=0, bestiary_max=10)


def test_the_profile_keeps_the_range():
    form = profile_form.default_form()
    assert (form["hunt"]["bestiaryMin"], form["hunt"]["bestiaryMax"]) == (25_000, 30_000)
    form["hunt"].update(mode="bestiary", bestiaryMin=50_000, bestiaryMax=60_000)
    data = profile_form.from_form(form)
    assert (data["huntMode"]["bestiaryMin"], data["huntMode"]["bestiaryMax"]) == (50_000, 60_000)
    assert profile_form.to_form(data)["hunt"]["bestiaryMax"] == 60_000
    assert summary(data).startswith("Bestiário 50.000–60.000")
    form["hunt"].update(bestiaryMin=60_000, bestiaryMax=50_000)
    with pytest.raises(ValueError):
        profile_form.from_form(form)


def test_the_account_card_shows_the_bestiary_target(bst):
    from telemetry import account_snapshot

    bst.conn.bestiary = bst.hunter
    start(bst)
    assert account_snapshot(bst.conn)["bestiary"]["goal"] >= 25_000
