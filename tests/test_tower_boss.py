"""Vantagem do chefe da Torre: ordem dos blocos, slots, limite do AoE e a rede de segurança (curar)."""
import copy

import pytest

import tower_boss as tb

OPTS = {"reviver": "reviver", "curar": "cura", "aoe": "aoe3x3"}


def mon(i, hp=100, top=100, name=None):
    return {"id": i, "nome": name or f"P{i}", "hp": hp, "maxHp": top}


TEAM = [mon(11), mon(12), mon(13), mon(14), mon(15)]


def cfg(**patch):
    base = copy.deepcopy(tb.DEFAULT_BOSS)
    base["on"] = True
    for k, v in patch.items():
        base[k] = {**base[k], **v} if isinstance(v, dict) else v
    return tb.clean(base)


def firsts(attempts):
    return [(a["block"], a["pokemon"]) for a in attempts]


def test_kinds_from_the_game_ids():
    assert tb.kind_of("reviver") == "reviver" and tb.kind_of("Revive_1") == "reviver"
    assert tb.kind_of("aoe") == "aoe" and tb.kind_of("buff_3x3") == "aoe"
    assert tb.kind_of("cura") == "curar" and tb.kind_of("dano") is None


def test_defaults_behave_like_the_old_rule_heal_the_team():
    c = tb.clean({})
    assert c["on"] is False and c["order"] == ["reviver", "curar", "aoe"]
    assert firsts(tb.plan(c, TEAM, OPTS)) == [("curar", None)]


def test_revive_comes_first_when_it_is_first_and_follows_the_slot_order():
    team = [mon(11, hp=0), mon(12, hp=0), mon(13), mon(14), mon(15)]
    c = cfg(revive={"slots": [1, 2], "order": [2, 1, 3, 4, 5]})
    assert firsts(tb.plan(c, team, OPTS)) == [("reviver", 12), ("curar", None)]


def test_a_slot_left_out_never_gets_the_revive():
    team = [mon(11), mon(12), mon(13), mon(14), mon(15, hp=0)]
    c = cfg(revive={"slots": [1, 2, 3, 4], "order": [2, 1, 3, 4, 5]})
    assert firsts(tb.plan(c, team, OPTS)) == [("curar", None)]          # o 5 caído não conta: o revive passa para a cura


def test_heal_first_then_revive_when_all_marked_are_alive():
    c = cfg(order=["curar", "reviver", "aoe"], revive={"slots": [1], "order": [1, 2, 3, 4, 5]}, heal={"slots": [1], "pct": 50})
    team = [mon(11, hp=40), *TEAM[1:]]
    assert firsts(tb.plan(c, team, OPTS))[0] == ("curar", None)
    healthy = [mon(11, hp=90), *TEAM[1:]]
    assert tb.plan(c, healthy, OPTS)[-1]["why"].startswith("rede de segurança")


def test_order_of_blocks_decides_who_is_asked_first():
    team = [mon(11, hp=0), mon(12, hp=30), *TEAM[2:]]
    revive = {"slots": [1], "order": [1, 2, 3, 4, 5]}
    first = cfg(order=["reviver", "curar", "aoe"], revive=revive, heal={"slots": [2], "pct": 50})
    last = cfg(order=["curar", "reviver", "aoe"], revive=revive, heal={"slots": [2], "pct": 50})
    assert firsts(tb.plan(first, team, OPTS))[0] == ("reviver", 11)
    assert firsts(tb.plan(last, team, OPTS))[0] == ("curar", None)


def test_heal_only_for_marked_slots_alive_and_below_the_percentage():
    c = cfg(heal={"slots": [1], "pct": 50})
    assert firsts(tb.plan(c, [mon(11, hp=60), mon(12, hp=10), *TEAM[2:]], OPTS))[0][0] == "curar"       # o fallback também cura
    only = [a for a in tb.plan(c, [mon(11, hp=60), mon(12, hp=10), *TEAM[2:]], OPTS) if a["why"].startswith("slot")]
    assert only == []                                                      # o 1 está acima de 50%: a regra não dispara
    low = tb.plan(c, [mon(11, hp=50), *TEAM[1:]], OPTS)
    assert low[0]["why"].startswith("slot 1")
    dead = tb.plan(c, [mon(11, hp=0), *TEAM[1:]], OPTS)
    assert not dead[0]["why"].startswith("slot")                           # caído não é "curar"


def test_aoe_follows_the_order_respects_the_limit_and_skips_buffed():
    c = cfg(order=["aoe", "curar", "reviver"], aoe={"slots": [1, 2, 3, 5], "order": [1, 3, 2, 5, 4], "limit": 2})
    assert firsts(tb.plan(c, TEAM, OPTS))[0] == ("aoe", 11)
    assert firsts(tb.plan(c, TEAM, OPTS, buffed={11}))[0] == ("aoe", 13)
    assert firsts(tb.plan(c, TEAM, OPTS, buffed={11, 13}))[0] == ("curar", None)      # limite de 2 atingido: cura
    team = [mon(11, hp=0), *TEAM[1:]]
    assert firsts(tb.plan(c, team, OPTS))[0] == ("aoe", 13)                             # caído não recebe


def test_refused_target_moves_on_and_the_heal_is_always_the_last_resort():
    c = cfg(order=["aoe", "curar", "reviver"], aoe={"slots": [1, 2], "order": [1, 2, 3, 4, 5], "limit": 5})
    plan = tb.plan(c, TEAM, OPTS, refused={("aoe3x3", 11)})
    assert plan[0]["pokemon"] == 12
    none = tb.plan(c, TEAM, OPTS, refused={("aoe3x3", 11), ("aoe3x3", 12)})
    assert firsts(none) == [("curar", None)]
    assert tb.plan(c, TEAM, OPTS, refused={("cura", None)})[-1]["option"] == "cura"    # a cura nunca é barrada


def test_missing_option_in_the_game_is_skipped():
    c = cfg(order=["aoe", "reviver", "curar"], aoe={"slots": [1], "order": [1, 2, 3, 4, 5], "limit": 5})
    assert firsts(tb.plan(c, TEAM, {"curar": "cura"})) == [("curar", None)]
    assert tb.plan(c, TEAM, {}) == []


@pytest.mark.parametrize("raw,text", [
    ({"order": ["curar", "curar", "aoe"]}, "três blocos"),
    ({"heal": {"pct": 0}}, "1% a 100%"),
    ({"heal": {"pct": True}}, "1% a 100%"),
    ({"aoe": {"limit": 6}}, "1 a 5"),
    ({"revive": {"slots": [6]}}, "slots vão de 1 a 5"),
    ({"aoe": {"order": [1, 9]}}, "slots de 1 a 5"),
])
def test_bad_config_is_refused_with_a_clear_message(raw, text):
    with pytest.raises(ValueError, match=text):
        tb.clean(raw)


def test_order_lists_are_completed_to_a_permutation():
    c = tb.clean({"revive": {"slots": [2], "order": [3, 2]}})
    assert c["revive"]["order"] == [3, 2, 1, 4, 5] and c["revive"]["slots"] == [2]
