"""O que cada Pokémon dropa, pelas regras do jogo: pedras do tipo, raros da Outland e o fragmento de ovo."""
from types import SimpleNamespace

import pytest

import actions_api
import drop_table


def species(pid, name, t1, t2=None, to=0):
    return {"pokeId": pid, "name": name, "type1": t1, "type2": t2, "evolvesToId": to,
            "loot": [{"name": "Seed", "chance": 62000}]}   # loot antigo, que o jogo descarta


def loot_of(creatures, pid):
    return {l["name"]: l["chance"] for c in creatures if c["pokeId"] == pid for l in c["loot"]}


def test_wild_pokemon_drop_the_stones_of_their_types_by_evolution_stage():
    out = drop_table.apply_loot([
        species(1, "Bulbasaur", "GRASS", "POISON", 2),
        species(2, "Ivysaur", "GRASS", "POISON", 3),
        species(3, "Venusaur", "GRASS", "POISON"),
    ])
    assert loot_of(out, 1) == {"Leaf Stone": 200, "Venom Stone": 200}
    assert loot_of(out, 2) == {"Leaf Stone": 350, "Venom Stone": 350}
    assert loot_of(out, 3) == {"Leaf Stone": 500, "Venom Stone": 500}


def test_single_stage_counts_as_final_and_the_same_stone_is_listed_once():
    out = drop_table.apply_loot([species(94, "Gengar", "GHOST", "DARK")])
    assert loot_of(out, 94) == {"Darkness Stone": 500}


def test_species_the_game_treats_differently_use_its_own_chance():
    out = drop_table.apply_loot([species(106, "Hitmonlee", "FIGHTING")])
    assert loot_of(out, 106) == {"Punch Stone": 350}


def test_outland_wild_also_drops_the_rare_items():
    out = drop_table.apply_loot([species(2001, "Brave Charizard", "FIRE")])
    assert loot_of(out, 2001) == {
        "Fire Stone": 500, "Boss Token": 10, "Fragmento de Chave": 0.4,
        "Fragmento de Shiny Stone": 0.4, "Fragmento de Bicicleta": 0.4, "Osso do Sacrifício": 0.4,
    }


def test_screen_list_has_icon_name_and_percent():
    full = drop_table.apply_loot([species(4, "Charmander", "FIRE", to=5), species(5, "Charmeleon", "FIRE")])
    out = actions_api.compact_creatures({"creatures": full})
    assert out["4"]["l"] == [{"n": "Fire Stone", "p": 0.2, "i": "/assets/site/assets/items/fire_stone.gif"}]


def test_every_drop_has_an_icon_and_rare_ones_are_flagged():
    full = drop_table.apply_loot([species(2001, "Brave Charizard", "FIRE")])
    drops = {d["n"]: d for d in actions_api.compact_creatures({"creatures": full})["2001"]["l"]}
    assert all(d["i"] and d["i"].startswith("/") for d in drops.values())
    assert drops["Boss Token"]["p"] == 0.01 and drops["Boss Token"]["r"] is True
    assert drops["Fragmento de Chave"]["p"] == 0.0004
    assert "r" not in drops["Fire Stone"]


def test_egg_fragment_depends_on_the_hunt_level():
    assert drop_table.egg_fragment_drop({"nivel": 4999, "area": "johto"}) is None
    assert drop_table.egg_fragment_drop({"nivel": 65000, "area": "outland"}) is None
    first = drop_table.egg_fragment_drop({"nivel": 5000, "area": "unova"})
    assert first["n"] == "Fragmento de Ovo Shiny"
    assert first["p"] == pytest.approx(100 / 150_000, rel=1e-3)
    assert drop_table.egg_fragment_drop({"nivel": 5400, "area": "unova"})["p"] > first["p"]


def test_hunt_catalog_carries_the_drop_that_belongs_to_the_area():
    conn = SimpleNamespace(hunts=[
        {"slug": "a", "nivel": 5000, "area": "unova", "especies": []},
        {"slug": "b", "nivel": 10, "area": "kanto", "especies": []},
    ])
    high, low = actions_api.hunt_catalog(conn)
    assert high["drops"][0]["n"] == "Fragmento de Ovo Shiny"
    assert "drops" not in low
