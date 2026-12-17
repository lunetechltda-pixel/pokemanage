"""Escolha do Pokémon da equipe contra os inimigos de um andar da Torre (tower_matchup.py)."""
from tower_matchup import multiplier, norm_types, pick, rank


def mon(pid, name, types, power=1000, hp=100):
    return {"id": pid, "nome": name, "tipos": types, "poder": power, "hp": hp, "slot": pid}


TEAM = [
    mon(1, "Typhlosion", ["FIRE"]),
    mon(2, "Blastoise", ["WATER"]),
    mon(3, "Scizor", ["BUG", "STEEL"]),
    mon(4, "Tyranitar", ["ROCK", "DARK"], power=2000),
]


def test_multiplier_matches_the_game_panels():
    assert multiplier("FIGHTING", ["NORMAL"]) == 2          # andar 1: Yungoos é fraco a Fighting x2
    assert multiplier("FIGHTING", ["ICE", "FIGHTING"]) == 2   # andar 3: Crabominable
    assert multiplier("FLYING", ["FIGHTING"]) == 2 and multiplier("ICE", ["FIGHTING", "ICE"]) == 0.5 * 1
    assert multiplier("GHOST", ["NORMAL"]) == 0
    assert multiplier("PSYCHIC", ["DARK"]) == 0


def test_floor_two_prefers_the_dark_type_that_beats_psychic():
    """Andar 2 (Wynaut/Wobbuffet, Psychic): sem fraqueza ficam Typhlosion, Blastoise e Tyranitar (imune a Psychic);
    o Dark é o de maior vantagem (x2)."""
    best = pick(TEAM, [["PSYCHIC"], ["PSYCHIC"]])
    assert best["pokemon"]["nome"] == "Tyranitar" and best["weak"] == [] and best["advantage"] == 2


def test_nobody_weak_comes_before_the_strongest_attacker():
    """Andar 1 (Normal): ninguém da equipe é fraco a Normal, então vale a maior vantagem: Fighting (x2 em Normal)."""
    team = TEAM + [mon(5, "Machamp", ["FIGHTING"], power=9999)]
    first = pick(team, [["NORMAL"]])
    assert first["weak"] == []
    assert first["pokemon"]["nome"] == "Machamp"           # Fighting x2 em Normal, e Normal não acerta Fighting em cheio


def test_two_types_in_the_floor_picks_someone_without_weakness_to_both():
    """Andar 3: Crabrawler [FIGHTING] + Crabominable [FIGHTING/ICE] atacam com Fighting e Ice."""
    enemies = [["FIGHTING"], ["FIGHTING", "ICE"]]
    ranked = rank(TEAM, enemies)
    safe = [r["pokemon"]["nome"] for r in ranked if not r["weak"]]
    weak = {r["pokemon"]["nome"]: r["weak"] for r in ranked if r["weak"]}
    assert "Typhlosion" in safe and "Blastoise" in safe          # Fire/Water: nem Fighting nem Ice acertam em cheio
    assert weak["Tyranitar"] == ["FIGHTING"]                       # Rock/Dark apanha de Fighting
    assert ranked[0]["weak"] == [] and ranked[-1]["weak"]


def test_among_several_safe_ones_the_bigger_advantage_wins():
    # Fire e Steel/Bug contra Crabominable (Fighting/Ice): Fire vence Ice (x2); Scizor (Steel) vence Ice (x2) mas é
    # fraco a Fire? Os inimigos não usam Fire, então é seguro. Vantagem igual -> maior poder decide.
    team = [mon(1, "A", ["FIRE"], power=100), mon(2, "B", ["STEEL"], power=500)]
    best = pick(team, [["FIGHTING", "ICE"]])
    assert best["pokemon"]["nome"] in ("A", "B")
    assert best["advantage"] == 2


def test_when_everyone_is_weak_the_one_who_suffers_least_goes():
    team = [mon(1, "Pidgeot", ["NORMAL", "FLYING"]), mon(2, "Gengar", ["GHOST", "POISON"])]
    # inimigos Electric e Psychic: Pidgeot leva Electric x2; Gengar leva Psychic x2 (veneno) -> ambos fracos
    best = pick(team, [["ELECTRIC"], ["PSYCHIC"]])
    assert best["weak"] and len(best["weak"]) == 1
    # com Ground e Psychic o Gengar leva os dois (x2 e x2) e o Pidgeot só Psychic? (Normal/Flying: Ground imune)
    assert pick(team, [["GROUND"], ["PSYCHIC"]])["pokemon"]["nome"] == "Pidgeot"


def test_fainted_and_untyped_pokemon_are_never_picked_and_no_enemy_means_none():
    team = [mon(1, "Morto", ["DARK"], hp=0), mon(2, "SemTipo", []), mon(3, "Vivo", ["FIRE"])]
    assert pick(team, [["PSYCHIC"]])["pokemon"]["nome"] == "Vivo"
    assert pick(team, []) is None and pick(team, [[]]) is None
    assert pick([mon(1, "Morto", ["DARK"], hp=0)], [["PSYCHIC"]]) is None


def test_type_names_are_cleaned():
    assert norm_types(["psychic", "Psychic", "xyz", 3]) == ["PSYCHIC"]
    assert norm_types("fire") == ["FIRE"] and norm_types(None) == []
