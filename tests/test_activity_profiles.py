"""Perfis de Atividades: Torre, Raid, Boss, Passe e PvP num perfil só, escolhido por conta."""
import asyncio
import json

import pytest

import activity_profiles as ap
import profiles
from activities import Activities
from tower_raid import TowerRaid
from test_routes import rig  # noqa: F401  (fixture: conexão online sem rede)


def form(**parts):
    data = ap.default_data()
    for key, value in parts.items():
        data[key] = {**data[key], **value}
    return data


def setting(store, key):
    return json.loads(store.get_setting(key) or "{}")


class _Ws:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(json.loads(raw))


@pytest.fixture
def act(rig):  # noqa: F811
    conn = rig.conn
    conn.hunt._ws = rig.ws = _Ws()
    conn.towerraid = TowerRaid(conn, rig.store)
    conn.boss_playable = [{"key": "zapdos", "nome": "Zapdos", "minNivelTreinador": 100,
                           "entrada": {"itemId": 70000, "qtd": 1}}]
    conn.estado.update(level=300, noCentro=False, items={"70000": 5}, passe={})
    rig.fights = []
    conn.boss.start = rig.fights.append
    rig.activities = Activities(conn, rig.store, clock=lambda: rig.t[0])
    rig.t[0] = 1_800_000_000.0
    return rig


def apply(r, data):
    p = ap.add(r.store, "Diárias", data)
    ap.apply(r.store, r.acc_id, p["id"], r.conn)
    return p


def tick(r, after=120):
    r.t[0] += after
    asyncio.run(r.activities.tick())


def claims(r):
    return [m for m in r.ws.sent if m["t"] == "passe.resgatar"]


# ------------------------------------------------------------------ perfil

def test_a_new_profile_turns_nothing_on():
    data = ap.default_data()
    assert not any(data[k]["on"] for k in ("tower", "raid", "boss", "pass", "pvp"))


def test_applying_configures_tower_raid_and_pvp(act):
    apply(act, form(tower={"on": True, "target": 30, "hour": 19, "onShortage": "max"},
                    raid={"on": True}, pvp={"on": True}))
    tower = act.conn.towerraid.config()
    assert (tower["tower"], tower["target"], tower["hour"], tower["onShortage"]) == (True, 30, 19, "max")
    assert tower["raid"] is True
    assert act.conn.pvp.auto is True
    assert act.store.get_account(act.acc_id)["options"]["pvp_auto"] is True


def test_each_account_can_have_its_own_tower_time(act):
    p = apply(act, form(tower={"on": True, "hour": 19, "minute": 0}))
    ap.set_time(act.store, act.acc_id, 21, 30)
    assert (act.conn.towerraid.config()["hour"], act.conn.towerraid.config()["minute"]) == (21, 30)
    ap.update(act.store, p["id"], "Diárias", form(tower={"on": True, "hour": 20}))   # editar o perfil não apaga
    assert act.conn.towerraid.config()["hour"] == 21
    ap.set_time(act.store, act.acc_id, None, None)                                  # volta ao horário do perfil
    assert act.conn.towerraid.config()["hour"] == 20


def test_editing_a_profile_updates_the_accounts_using_it(act):
    p = apply(act, form(tower={"on": True, "target": 10}))
    ap.update(act.store, p["id"], "Diárias", form(tower={"on": True, "target": 40}))
    assert act.conn.towerraid.config()["target"] == 40


def test_choosing_none_turns_the_activities_off(act):
    apply(act, form(tower={"on": True}, raid={"on": True}, pvp={"on": True}, **{"pass": {"on": True}}))
    ap.apply(act.store, act.acc_id, 0, act.conn)
    tower = act.conn.towerraid.config()
    assert not tower["tower"] and not tower["raid"] and not act.conn.pvp.auto
    assert ap.active_map(act.store) == {}
    tick(act)
    assert claims(act) == [] and act.fights == []


def test_deleting_a_profile_turns_it_off_in_the_accounts(act):
    p = apply(act, form(tower={"on": True}))
    ap.delete(act.store, p["id"])
    assert setting(act.store, f"towerraid:{act.acc_id}")["tower"] is False


@pytest.mark.parametrize("bad", [
    {"tower": {"on": True, "target": 15}},
    {"tower": {"on": True, "onShortage": "buy", "maxTokenPrice": 0}},
    {"boss": {"on": True, "key": ""}},
    {"boss": {"on": True, "key": "zapdos", "perDay": 0}},
])
def test_bad_values_are_refused(act, bad):
    with pytest.raises(ap.ActivityError):
        ap.add(act.store, "Ruim", form(**bad))


def test_a_hunt_profile_does_not_override_the_activity_profile(act):
    apply(act, form(tower={"on": True, "target": 30}))
    old = {"id": 9, "name": "Hunt", "data": {"towerRaid": {"tower": False, "target": 10}}}
    manager = type("M", (), {"get": lambda self, _id: act.conn})()
    asyncio.run(profiles.apply(manager, act.store, act.acc_id, old))
    assert act.conn.towerraid.config()["target"] == 30


# ------------------------------------------------------------------ Passe

def test_claims_the_pass_by_itself_once(act):
    apply(act, form(**{"pass": {"on": True}}))
    tick(act)
    tick(act, after=30)                       # o jogo ainda não confirmou: não insiste na hora
    assert len(claims(act)) == 1


def test_does_not_claim_when_already_claimed_or_off(act):
    tick(act)
    apply(act, form(**{"pass": {"on": True}}))
    act.conn.pass_status = lambda: "ja_resgatado"
    tick(act)
    assert claims(act) == []


# ------------------------------------------------------------------ Boss

def test_fights_the_chosen_boss_the_number_of_times_a_day(act):
    apply(act, form(boss={"on": True, "key": "zapdos", "perDay": 2}))
    for _ in range(4):
        tick(act)
    assert act.fights == ["zapdos", "zapdos"]


def test_fights_again_after_the_daily_reset(act):
    apply(act, form(boss={"on": True, "key": "zapdos", "perDay": 1}))
    tick(act)
    tick(act, after=24 * 3600)
    assert len(act.fights) == 2


def test_three_days_later_is_still_a_new_day(act):
    """A rotação de prêmios repete a cada 3 dias; a contagem de lutas não pode repetir junto."""
    apply(act, form(boss={"on": True, "key": "zapdos", "perDay": 1}))
    tick(act)
    tick(act, after=3 * 24 * 3600)
    assert len(act.fights) == 2


def test_keeps_the_tokens_the_player_asked_to_keep(act):
    apply(act, form(boss={"on": True, "key": "zapdos", "keepTokens": 5}))
    tick(act)
    assert act.fights == []
    assert any("Boss Token" in e["text"] for e in act.activities.events)


def test_keeps_one_token_for_the_raid(act):
    act.conn.estado["items"] = {"70000": 1}
    apply(act, form(boss={"on": True, "key": "zapdos"}, raid={"on": True, "keepToken": True}))
    act.conn.boss.raid = None
    tick(act)
    assert act.fights == []


def test_waits_for_todays_tower_before_spending_tokens(act):
    apply(act, form(tower={"on": True}, boss={"on": True, "key": "zapdos"}))
    act.conn.towerraid.schedule = lambda: {"state": "agendada", "at": 0}
    tick(act)
    assert act.fights == []
    act.conn.towerraid.schedule = lambda: {"state": "feita", "at": 0}
    tick(act)
    assert act.fights == ["zapdos"]


def test_does_not_start_a_fight_while_the_account_is_busy(act):
    apply(act, form(boss={"on": True, "key": "zapdos"}))
    act.conn.tower_busy = True
    tick(act)
    assert act.fights == []


def test_the_card_says_what_is_on(act):
    apply(act, form(**{"pass": {"on": True}, "boss": {"on": True, "key": "zapdos", "perDay": 3}}))
    tick(act)
    card = act.activities.card()
    assert card["pass"] is True and card["boss"] == {"key": "zapdos", "done": 1, "perDay": 3}


def test_profile_carries_the_tower_choices_to_the_account(act):
    apply(act, form(tower={"on": True, "choices": {"chefe": ["dano"], "comum": []}}))
    assert setting(act.store, f"towerraid:{act.acc_id}")["choices"] == {"chefe": ["dano"], "comum": []}
    assert act.conn.towerraid.config()["choices"] == {"chefe": ["dano"], "comum": []}


def test_old_profile_without_choices_keeps_the_classic_answers():
    assert ap.clean({"tower": {"on": True}})["tower"]["choices"] == {"chefe": ["cura"], "comum": ["dano"]}


def test_bad_tower_choices_are_refused():
    with pytest.raises(ap.ActivityError):
        ap.clean({"tower": {"choices": {"chefe": "dano", "comum": []}}})
    with pytest.raises(ap.ActivityError):
        ap.clean({"tower": {"choices": {"chefe": ["dano; drop"], "comum": []}}})


def test_profile_carries_the_smart_lead_option_to_the_account_and_defaults_to_off(act):
    assert ap.clean({"tower": {"on": True}})["tower"]["smart"] is False
    apply(act, form(tower={"on": True, "smart": True}))
    assert setting(act.store, f"towerraid:{act.acc_id}")["smart"] is True
    assert act.conn.towerraid.config()["smart"] is True


def test_profile_carries_the_top_catch_to_the_account_and_summarizes_it(act):
    top = {"on": True, "species": ["rattata", "Pidgey"], "start": "10:00", "end": "12:00", "durMin": 30, "durMax": 90,
           "capMin": 5, "capMax": 10}
    p = apply(act, form(topCatch=top, tower={"on": True, "hour": 18, "minute": 0}))
    saved = setting(act.store, f"topcatch:{act.acc_id}")
    assert saved["on"] and saved["species"] == ["Rattata", "Pidgey"] and saved["maxDeaths"] == 3
    assert "Top Catch 10:00–12:00" in ap.summary(ap.clean(p["data"]))


def test_profile_refuses_a_top_catch_that_overlaps_the_tower_or_has_bad_data(act):
    top = {"on": True, "species": ["Rattata"], "start": "17:30", "end": "18:30", "durMin": 30, "durMax": 60}
    with pytest.raises(ap.ActivityError, match="bate com a Torre"):
        ap.add(act.store, "Choque", form(topCatch=top, tower={"on": True, "hour": 18, "minute": 0}))
    ap.add(act.store, "Torre desligada", form(topCatch=top))                    # sem Torre ligada não há choque
    with pytest.raises(ap.ActivityError, match="desconhecida"):
        ap.add(act.store, "Ruim", form(topCatch={**top, "species": ["Naoexiste"]}))
    with pytest.raises(ap.ActivityError, match="mínima"):
        ap.add(act.store, "Ruim2", form(topCatch={**top, "durMin": 90, "durMax": 30}))


def test_boss_priority_is_part_of_the_profile_and_is_validated():
    data = form(tower={"on": True, "boss": {"on": True, "order": ["curar", "reviver", "aoe"], "heal": {"slots": [1], "pct": 50}}})
    clean = ap.clean(data)
    assert clean["tower"]["boss"]["on"] and clean["tower"]["boss"]["order"] == ["curar", "reviver", "aoe"]
    assert clean["tower"]["boss"]["heal"] == {"slots": [1], "pct": 50}
    assert clean["tower"]["boss"]["revive"]["order"] == [1, 2, 3, 4, 5]          # completado
    with pytest.raises(ap.ActivityError, match="1% a 100%"):
        ap.clean(form(tower={"on": True, "boss": {"on": True, "heal": {"slots": [1], "pct": 0}}}))
    assert ap.default_data()["tower"]["boss"]["on"] is False


def test_a_taller_tower_run_makes_the_clash_with_top_catch_bigger():
    """A duração estimada da Torre cresce com o andar: o mesmo horário que cabia com 10 andares choca com 50."""
    top = {"topCatch": {"on": True, "species": ["Pidgey"], "start": "18:50", "end": "19:00", "durMin": 5, "durMax": 5}}
    ap.clean(form(**top, tower={"on": True, "target": 10, "hour": 18, "minute": 0, "jitter": 0}))
    with pytest.raises(ap.ActivityError, match="bate com a Torre"):
        ap.clean(form(**top, tower={"on": True, "target": 60, "hour": 18, "minute": 0, "jitter": 0}))
