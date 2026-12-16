"""Config antiga por cima da atual: reserva sobrescrita por perfil, e por que sobra token na mochila."""
import json
import logging

import sale_profiles as sp
from holdings import BOSS_TOKEN_ID, holding, log_if_changed
from market_sell import COOLDOWN_S, normalize_rule
from test_holdings import Acts, conn_with  # noqa: F401
from test_market_sell import FakeMarket, make, run  # noqa: F401
from test_routes_api import H, env  # noqa: F401

TOKEN = str(BOSS_TOKEN_ID)


def rule(**kw):
    return normalize_rule({"itemId": BOSS_TOKEN_ID, "strategy": "undercut", "value": 1, "reserve": 6, **kw})


class Row:
    def __init__(self, i):
        self._i = i

    def __getitem__(self, k):
        return self._i


def test_editing_the_account_by_hand_leaves_the_sale_profile(env):  # noqa: F811
    c, _, ids, store = env
    acc_id = ids[0]
    p = sp.add(store, "Venda tokens", [rule(reserve=2)])
    sp.apply(store, acc_id, p["id"])
    assert store.get_setting(f"saleprofile_active:{acc_id}") == str(p["id"])
    mine = [rule(reserve=6)]                     # a pessoa subiu a reserva para 6 só nesta conta
    store.set_setting(f"marketsell:{acc_id}", json.dumps({"on": True, "rules": mine}))
    assert sp.detach_if_edited(store, acc_id, mine) is True
    assert store.get_setting(f"saleprofile_active:{acc_id}") == ""
    # a próxima edição do perfil não encontra mais a conta e NÃO regrava a reserva 2 por cima da 6
    sp.update(store, p["id"], "Venda tokens", [rule(reserve=1)])
    assert json.loads(store.get_setting(f"marketsell:{acc_id}"))["rules"][0]["reserve"] == 6


def test_saving_the_same_rules_as_the_profile_keeps_the_account_in_it(env):  # noqa: F811
    _, _, ids, store = env
    acc_id = ids[0]
    p = sp.add(store, "Venda tokens", [rule(reserve=2)])
    sp.apply(store, acc_id, p["id"])
    assert sp.detach_if_edited(store, acc_id, p["rules"]) is False
    assert store.get_setting(f"saleprofile_active:{acc_id}") == str(p["id"])


def test_surplus_above_the_reserve_waits_for_the_pause_and_says_so():
    s, conn, m, clock = make({TOKEN: 10}, rules=[rule(reserve=6)])
    run(s)                                          # lista os 4 que sobram
    assert m.sent[0]["qtd"] == 4
    conn.estado["items"][TOKEN] = 10               # caíram mais 4 logo depois
    clock["t"] += 60
    run(s)
    assert len(m.sent) == 1                         # ainda na pausa: não anuncia
    assert "pausa" in s.reasons[BOSS_TOKEN_ID] and f"{COOLDOWN_S // 60}" in s.reasons[BOSS_TOKEN_ID]


def test_a_full_market_is_named_as_the_reason():
    mine = [{"id": i, "tipo": "item", "itemId": 1, "qtd": 1} for i in range(20)]
    s, conn, m, _ = make({TOKEN: 10}, market=FakeMarket(mine=mine), rules=[rule(reserve=6)])
    run(s)
    assert m.sent == []
    assert "limite de 20 anúncios" in s.reasons[BOSS_TOKEN_ID]


def test_holdings_explains_the_ten_in_the_bag_with_a_limit_of_six(env, caplog):  # noqa: F811
    _, conn, _ = conn_with(env, 10, [{"id": 1, "tipo": "item", "itemId": BOSS_TOKEN_ID, "qtd": 23}], reserve=6)
    h = holding(conn, BOSS_TOKEN_ID)
    assert (h["inventory"], h["listed"], h["total"], h["guarded"], h["surplus"]) == (10, 23, 33, 6, 4)
    assert h["reason"]                                       # sempre diz o porquê dos 4 que sobram
    with caplog.at_level(logging.INFO, logger="holdings"):
        log_if_changed(conn, BOSS_TOKEN_ID, "Boss Token")
    assert "sobram 4 acima do guardado" in caplog.text


def test_no_surplus_no_reason(env):  # noqa: F811
    _, conn, _ = conn_with(env, 6, [], reserve=6)
    h = holding(conn, BOSS_TOKEN_ID)
    assert h["surplus"] == 0 and h["reason"] is None


def test_an_item_without_a_sale_rule_is_named(env):  # noqa: F811
    _, conn, _ = conn_with(env, 9, [], keep=3)               # só o Boss manda guardar 3; ninguém manda vender
    h = holding(conn, BOSS_TOKEN_ID)
    assert h["surplus"] == 6 and "não tem regra de venda" in h["reason"]


def test_the_listing_in_the_history_says_how_many_were_being_kept(env):  # noqa: F811
    _, conn, store = conn_with(env, 10, [], reserve=6)
    from item_log import ItemLog
    conn.itemlog = ItemLog(store, conn.acc.index)
    conn._on_listing(BOSS_TOKEN_ID, 4, 48000, "gold")
    (e,) = store.item_log(conn.acc.index, 5)
    assert e["kind"] == "anunciado" and "guardando 6 na conta" in e["text"]
