"""Modo Auto-Pokédex: caça um por um o que falta, pula o que a conta não aguenta e recomeça o ciclo."""
import pytest

import profile_form
from hunt import HuntSession
from hunt_mode import HuntMode
from logs_api import merged_events
from pokedex_hunt import SKIP_NO_KILL_S, PokedexHunter, wild_species
from test_routes import rig  # noqa: F401  (fixture: conexão online sem rede)

HUNTS = [
    {"slug": "charizard", "nome": "Charizard", "nivel": 200, "especies": [{"pokeId": 6, "nome": "Charizard", "pontos": 10}]},
    {"slug": "caterpie", "nome": "Caterpie", "nivel": 5, "especies": [{"pokeId": 10, "nome": "Caterpie", "pontos": 10}]},
    {"slug": "onix", "nome": "Onix", "nivel": 30, "especies": [{"pokeId": 95, "nome": "Onix", "pontos": 10}]},
    {"slug": "mewtwo", "nome": "Mewtwo", "nivel": 900, "especies": [{"pokeId": 150, "nome": "Mewtwo", "pontos": 1}]},
]


@pytest.fixture
def dex(rig):  # noqa: F811
    rig.conn.hunts.clear()
    rig.conn.hunts.extend(HUNTS)
    rig.conn.estado.update(level=300, noCentro=False, pokedex={})
    rig.conn.huntmode = HuntMode(rig.conn, rig.store)
    rig.conn.huntmode.configure(mode="pokedex")
    rig.hunter = PokedexHunter(rig.conn, rig.store, clock=lambda: rig.t[0])
    return rig


def arrive(r, slug):
    """O jogo confirmou a troca de hunt."""
    r.conn.pending_hunt = None
    r.conn.estado["huntSlug"] = slug
    r.conn.hunt.session = HuntSession(slug=slug)


def next_hunt(r):
    r.t[0] += 20
    return r.hunter.tick()


def team_died(r):
    r.hunter.handle_frame({"t": "batalha", "ev": [{"k": "morte", "quem": "pokemon", "nome": "Blastoise"}]})


def test_the_list_goes_from_the_weakest_to_the_strongest_the_account_can_enter():
    assert [s["name"] for s in wild_species(HUNTS, 300)] == ["Caterpie", "Onix", "Charizard"]


def test_starts_with_the_weakest_species_not_yet_caught(dex):
    dex.conn.estado["pokedex"] = {"10": {"k": 40, "c": 1}, "95": {"k": 3, "c": 0}}   # Caterpie já capturado
    arrive(dex, "caterpie")
    assert next_hunt(dex) == "onix"


def test_goes_to_the_next_one_after_catching_the_target(dex):
    assert next_hunt(dex) == "caterpie"
    arrive(dex, "caterpie")
    dex.hunter.on_caught("Caterpie")
    assert next_hunt(dex) == "onix"


def test_a_death_skips_the_target_right_away(dex):
    dex.conn.estado["pokedex"] = {"10": {"c": 1}}
    arrive(dex, "caterpie")                 # (a conta de teste começa no Onix: tira de lá)
    assert next_hunt(dex) == "onix"
    arrive(dex, "onix")
    dex.hunter.tick()
    team_died(dex)
    assert next_hunt(dex) == "charizard"
    assert any("Onix" in e["text"] and "pulando" in e["text"].lower() for e in dex.hunter.events)


def test_after_the_last_one_it_starts_over_from_the_weakest(dex):
    for slug in ("caterpie", "onix", "charizard"):
        assert next_hunt(dex) == slug
        arrive(dex, slug)
        dex.hunter.tick()
        team_died(dex)
    assert next_hunt(dex) == "caterpie"


def test_a_target_the_team_cannot_beat_is_skipped_even_without_dying(dex):
    assert next_hunt(dex) == "caterpie"
    arrive(dex, "caterpie")
    dex.hunter.tick()
    dex.t[0] += SKIP_NO_KILL_S + 1
    assert dex.hunter.tick() == "onix"


def test_beating_wild_ones_keeps_the_target(dex):
    assert next_hunt(dex) == "caterpie"
    arrive(dex, "caterpie")
    dex.hunter.tick()
    for _ in range(3):
        dex.t[0] += SKIP_NO_KILL_S - 10
        dex.hunter.handle_frame({"t": "batalha", "ev": [{"k": "morte", "quem": "selvagem", "slot": 1}]})
        assert dex.hunter.tick() is None


def test_the_main_pokemon_protection_returns_to_the_new_target_not_to_the_one_that_killed_it(dex):
    from anti_wipe import AntiWipe

    dex.conn.antiwipe = AntiWipe(dex.conn, dex.store)
    assert next_hunt(dex) == "caterpie"
    arrive(dex, "caterpie")
    dex.hunter.tick()
    team_died(dex)
    dex.conn.antiwipe.state = "healing"
    assert dex.hunter.tick() is None                      # não troca no meio da cura
    assert dex.conn.antiwipe.resume_slug == "onix"        # e a volta já é para o próximo alvo


def test_throws_balls_only_at_species_still_missing(dex):
    dex.conn.estado["pokedex"] = {"10": {"c": 2}}
    assert dex.hunter.wants("Onix") and not dex.hunter.wants("Caterpie") and not dex.hunter.wants("Zubat")


def test_does_nothing_in_other_modes(dex):
    dex.conn.huntmode.configure(mode="off")
    assert next_hunt(dex) is None and not dex.hunter.active()


def test_says_when_there_is_nothing_left_to_catch_once(dex):
    dex.conn.estado["pokedex"] = {i: {"c": 1} for i in ("10", "95", "6")}
    assert next_hunt(dex) is None and next_hunt(dex) is None
    assert len([e for e in dex.hunter.events if "Pokédex" in e["text"] and "completa" in e["text"]]) == 1


def test_the_steps_show_up_in_the_account_log(dex):
    next_hunt(dex)
    dex.conn.pokedex = dex.hunter
    assert any(e["source"] == "Auto-Pokédex" and "Caterpie" in e["text"] for e in merged_events([dex.conn], 20))


def test_a_profile_can_choose_the_mode_and_capture_is_on():
    form = profile_form.default_form()
    form["hunt"]["mode"] = "pokedex"
    data = profile_form.from_form(form)
    assert data["huntMode"]["mode"] == "pokedex" and data["options"]["auto_catch"] is True
    assert profile_form.to_form(data)["hunt"]["mode"] == "pokedex"


def test_the_account_card_shows_the_supply_problem_and_the_pokedex_target(dex):
    from telemetry import account_snapshot

    dex.conn.pokedex = dex.hunter
    next_hunt(dex)
    dex.conn.shop.warn(("item", 203), "Sem ouro para comprar Hyper Potion.")
    card = account_snapshot(dex.conn)
    assert card["supplyAlert"] == "Sem ouro para comprar Hyper Potion."
    assert card["pokedex"] == {"target": "Caterpie", "missing": 3, "skipped": 0}


def test_every_hunt_mode_has_a_line_in_the_profile_list():
    """A lista de perfis resume cada um; um modo sem texto derrubava a lista inteira."""
    from hunt_mode import MODES
    from profiles import summary

    for mode in MODES:
        if mode != "off":
            summary({"huntMode": {"mode": mode, "species": "Caterpie", "drop": "Fire Stone"}})
    assert summary({"huntMode": {"mode": "pokedex"}}).startswith("completar Pokédex")
