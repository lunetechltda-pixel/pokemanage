"""Torre por andar: estratégia Dano/Defesa, andar máximo, um bloco de chefe a cada 10 andares e a migração do salvo."""
import asyncio
import copy
import json

import pytest

import tower_boss
from tests.test_tower_raid import boss_conn, make


def cleared(andar, *offered):
    escolha = {"opcoes": list(offered)} if offered else {}
    return {"t": "batalha", "ev": [{"k": "torreLimpo", "andar": andar, "escolha": escolha}]}


def answer(tr, conn, andar, *offered):
    conn.sent.clear()
    tr.handle_frame(cleared(andar, *offered))
    asyncio.run(tr.answer_choices(delay=False))
    return [f.get("opcao") for f in conn.sent]


def block(**patch):
    base = copy.deepcopy(tower_boss.DEFAULT_BOSS)
    base["on"] = True
    base.update(patch)
    return base


def test_an_old_save_becomes_the_max_floor_and_the_block_of_floor_10():
    tr, *_ = make()
    old = {"tower": True, "target": 30, "boss": block(order=["curar", "reviver", "aoe"])}
    tr.store.set_setting("towerraid:1", json.dumps(old))
    cfg = tr.config()
    assert cfg["target"] == 30 and list(cfg["bossBlocks"]) == ["10", "20", "30"]
    assert all(cfg["bossBlocks"][k]["order"] == ["curar", "reviver", "aoe"] for k in cfg["bossBlocks"])   # 20 e 30 herdam
    assert cfg["boss"] == cfg["bossBlocks"]["10"] and cfg["strategy"] is None and cfg["floors"] == {}


def test_there_is_one_boss_block_for_each_ten_floors_up_to_the_max():
    tr, *_ = make()
    for target in (10, 20, 50, 100):
        tr.configure(target=target)
        assert list(tr.config()["bossBlocks"]) == [str(n) for n in range(10, target + 1, 10)]


def test_lowering_the_max_keeps_the_blocks_above_it():
    tr, *_ = make()
    tr.configure(target=20, bossBlocks={"20": block(order=["aoe", "curar", "reviver"])})
    tr.configure(target=10)
    assert list(tr.config()["bossBlocks"]) == ["10"]
    tr.configure(target=20)
    assert tr.config()["bossBlocks"]["20"]["order"] == ["aoe", "curar", "reviver"]
    assert tr.config()["bossBlocks"]["10"]["on"] is False


def test_each_floor_can_have_its_own_side():
    tr, conn, _ = make()
    tr.configure(tower=True, target=20, strategy="dano", floors={"3": "defesa"})
    assert answer(tr, conn, 1, "dano", "defesa") == ["dano"]
    assert answer(tr, conn, 3, "dano", "defesa") == ["defesa"]
    tr.configure(strategy="defesa", floors={"3": "dano"})
    assert answer(tr, conn, 2, "dano", "tank") == ["tank"]
    assert answer(tr, conn, 3, "dano", "tank") == ["dano"]


def test_defense_uses_heal_only_when_the_game_has_no_defense_option_and_says_so():
    tr, conn, _ = make()
    tr.configure(tower=True, strategy="defesa")
    assert answer(tr, conn, 1, "dano", "cura") == ["cura"]
    assert any("não ofereceu defesa" in e["text"] for e in tr.events)
    assert answer(tr, conn, 2, "dano") == []                    # nada que sirva: o jogo decide
    assert answer(tr, conn, 3) == ["cura"]                      # sem lista no evento, só o que o app conhece


def test_without_a_strategy_the_old_checkboxes_still_rule():
    tr, conn, _ = make()
    tr.configure(tower=True, choices={"chefe": ["cura"], "comum": ["cura"]})
    assert answer(tr, conn, 1, "dano", "cura") == ["cura"]


def test_the_block_of_the_floor_decides_the_boss_and_a_block_off_uses_the_side():
    tr, conn, _ = make(boss_conn(0, 100, 100))
    tr.configure(tower=True, target=30, strategy="dano", bossBlocks={
        "10": block(on=False), "20": block(revive={"slots": [1], "order": [1, 2, 3, 4, 5]}), "30": block(on=False)})
    tr.configure(floors={"30": "defesa"})
    assert answer(tr, conn, 10, "dano", "cura", "reviver") == ["cura"]     # chefe sem bloco: a escolha de chefe de sempre
    conn.sent.clear()
    tr.handle_frame(cleared(20, "cura", "reviver"))
    tr._remember(["reviver"])
    tr.store.set_setting("towerraid_frames:1", json.dumps({"reviver": "pokemonId"}))
    asyncio.run(tr.answer_choices(delay=False))
    assert conn.sent[0]["opcao"] == "reviver" and conn.sent[0]["pokemonId"] == conn.estado["pokemons"][0]["id"]
    assert answer(tr, conn, 30, "dano", "cura") == ["cura"]


@pytest.mark.parametrize("bad", [
    {"strategy": "ataque"}, {"floors": {"0": "dano"}}, {"floors": {"101": "dano"}}, {"floors": {"3": "cura"}},
    {"bossBlocks": {"15": {}}}, {"bossBlocks": {"10": {"order": ["curar"]}}},
])
def test_bad_floor_settings_are_refused(bad):
    tr, *_ = make()
    with pytest.raises(ValueError):
        tr.configure(**bad)


def test_an_activity_profile_does_not_wipe_what_was_set_on_the_tower_tab(store):
    import activity_profiles as ap

    acc = store.add_account({"nick": "Ash", "token": "tok_" + "a" * 20, "device_id": "dev-12345678"})
    store.set_setting(f"towerraid:{acc}", json.dumps({"custom": True, "target": 50, "strategy": "defesa",
                                                      "floors": {"2": "dano"}, "boss": block(), "bossBlocks": {"20": block()}}))
    ap._write(store, acc, ap.clean(ap.default_data()), None)
    got = json.loads(store.get_setting(f"towerraid:{acc}"))
    assert (got["target"], got["strategy"], got["floors"]) == (50, "defesa", {"2": "dano"})
    assert got["boss"]["on"] is True and list(got["bossBlocks"]) == ["20"] and "tower" not in got   # o perfil não liga a Torre
