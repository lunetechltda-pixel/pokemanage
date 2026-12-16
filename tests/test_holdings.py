"""Total real de um item: inventário + anunciado, e quanto disso está guardado (Boss Token)."""
import json
import logging

from activities import Activities
from holdings import BOSS_TOKEN_ID, describe, holding, log_if_changed
from market import MarketClient
from market_sell import AutoSell, normalize_rule
from test_market_sell import FakeMarket, MemStore, make, run  # noqa: F401
from test_routes_api import H, env  # noqa: F401  (fixture: 2 contas online, sem rede)

TOKEN = str(BOSS_TOKEN_ID)


def listing(qty, item=BOSS_TOKEN_ID, tipo="item"):
    return {"id": qty * 10, "tipo": tipo, "itemId": item, "qtd": qty, "preco": 100}


def conn_with(env, inventory, listings=None, reserve=None, keep=None, boss_on=True):  # noqa: F811
    c, mgr, ids, store = env
    conn = mgr.get(ids[0])
    conn.estado["items"] = {TOKEN: inventory}
    conn.market = MarketClient(conn.acc.name, conn.estado)
    if listings is not None:
        conn.market.listings = listings
    conn.autosell = AutoSell(conn, store)
    if reserve is not None:
        conn.autosell.configure(on=False, rules=[normalize_rule({"itemId": BOSS_TOKEN_ID, "strategy": "fixed", "value": 5, "reserve": reserve})])
    conn.activities = Activities(conn, store)
    store.set_setting(f"activities:{conn.acc.index}", json.dumps({"boss": {"on": boss_on, "key": "x", "keepTokens": keep or 0}}))
    return c, conn, store


def test_total_is_inventory_plus_listed_and_guarded_is_what_stays_in_the_bag(env):  # noqa: F811
    _, conn, _ = conn_with(env, 2, [listing(4), listing(2), listing(9, item=5), listing(1, tipo="pokemon")], reserve=2)
    h = holding(conn, BOSS_TOKEN_ID)
    assert (h["inventory"], h["listed"], h["total"], h["guarded"]) == (2, 6, 8, 2)    # "6 anunciados (2 guardados)"
    assert h["listedKnown"] is True


def test_guarded_never_exceeds_what_is_in_the_bag(env):  # noqa: F811
    _, conn, _ = conn_with(env, 1, [listing(5)], reserve=4)
    assert holding(conn, BOSS_TOKEN_ID)["guarded"] == 1


def test_the_boss_keep_rule_counts_as_guarded_and_the_larger_of_the_two_wins(env):  # noqa: F811
    _, conn, _ = conn_with(env, 10, [], reserve=2, keep=3)
    h = holding(conn, BOSS_TOKEN_ID)
    assert (h["saleReserve"], h["activityKeep"], h["guarded"]) == (2, 3, 3)
    _, conn, _ = conn_with(env, 10, [], reserve=5, keep=3)
    assert holding(conn, BOSS_TOKEN_ID)["guarded"] == 5


def test_the_keep_rule_counts_even_with_the_boss_automation_off(env):  # noqa: F811
    _, conn, _ = conn_with(env, 10, [], keep=3, boss_on=False)       # a pessoa mandou guardar 3: vale sempre
    h = holding(conn, BOSS_TOKEN_ID)
    assert (h["activityKeep"], h["guarded"], h["surplus"]) == (3, 3, 7)


def test_listings_not_read_yet_are_not_confused_with_zero(env):  # noqa: F811
    _, conn, _ = conn_with(env, 2)
    h = holding(conn, BOSS_TOKEN_ID)
    assert h["listedKnown"] is False and h["listed"] == 0 and h["total"] == 2
    assert "ainda não consultados" in describe("Ash", h, "Boss Token")


def test_meus_remembers_the_listings_and_ignores_garbage():
    import asyncio

    m = MarketClient("Ash", {})

    async def fake_request(frame, match, timeout=0):
        return {"linhas": [listing(3), "lixo", listing(2, item=9)]}

    m.request = fake_request
    assert m.listed_qty(BOSS_TOKEN_ID) is None
    asyncio.run(m.meus())
    assert m.listed_qty(BOSS_TOKEN_ID) == 3 and m.listed_qty(9) == 2 and m.listed_qty(123) == 0


def test_the_log_line_is_written_only_when_a_number_changes(env, caplog):  # noqa: F811
    _, conn, _ = conn_with(env, 2, [listing(6)], reserve=2)
    with caplog.at_level(logging.INFO, logger="holdings"):
        log_if_changed(conn, BOSS_TOKEN_ID, "Boss Token")
        log_if_changed(conn, BOSS_TOKEN_ID, "Boss Token")
        conn.market.listings = [listing(5)]
        log_if_changed(conn, BOSS_TOKEN_ID, "Boss Token")
    lines = [r.getMessage() for r in caplog.records if r.name == "holdings"]
    assert len(lines) == 2
    assert "total 8 = 2 no inventário + 6 anunciados" in lines[0] and "guardados 2" in lines[0]
    assert "total 7" in lines[1]


class Acts:
    def __init__(self, keep):
        self.keep = keep

    def keep_for(self, item_id):
        return self.keep if item_id == BOSS_TOKEN_ID else 0


def test_the_sell_automation_never_lists_tokens_the_boss_asked_to_keep():
    r = normalize_rule({"itemId": BOSS_TOKEN_ID, "strategy": "undercut", "value": 1, "reserve": 1})
    s, conn, m, _ = make({TOKEN: 10}, rules=[r])
    conn.activities = Acts(4)
    run(s)
    (f,) = m.sent
    assert f["qtd"] == 6                              # 10 na mochila − 4 guardados para o Boss/Raid (e não 10 − 1)


def test_the_sell_rule_reserve_still_wins_when_larger():
    r = normalize_rule({"itemId": BOSS_TOKEN_ID, "strategy": "undercut", "value": 1, "reserve": 7})
    s, conn, m, _ = make({TOKEN: 10}, rules=[r])
    conn.activities = Acts(2)
    run(s)
    assert m.sent[0]["qtd"] == 3


def test_the_api_lists_each_account_and_the_totals(env):  # noqa: F811
    c, conn, _ = conn_with(env, 2, [listing(6)], reserve=2)
    j = c.get(f"/api/item-holdings?item={BOSS_TOKEN_ID}", headers=H).json()
    mine = next(a for a in j["accounts"] if a["id"] == conn.acc.index)
    assert (mine["inventory"], mine["listed"], mine["total"], mine["guarded"]) == (2, 6, 8, 2)
    assert j["item"]["id"] == BOSS_TOKEN_ID and j["item"]["name"]
    assert j["totals"]["total"] >= 8
    assert c.get("/api/item-holdings", headers=H).status_code == 200
    assert c.get(f"/api/item-holdings?item={BOSS_TOKEN_ID}").status_code == 401
