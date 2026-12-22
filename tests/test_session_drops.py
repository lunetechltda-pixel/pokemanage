"""Drops que valem Gemas contados na sessão: Boss Token (bronze) e fragmentos."""
from session_stats import SessionDrops
from telemetry import account_snapshot
from test_routes_api import env  # noqa: F401  (fixture: 2 contas online, sem rede)

SERVER_ITEMS = {
    70101: {"name": "Silver Boss Token", "icon": "/img/itens/silver.png"},
    70102: {"name": "Gold Boss Token", "icon": "/img/itens/gold.png"},
    70014: {"name": "Fragmento de Mega Stone", "icon": "/img/itens/mega.png"},
}


def estado(**items) -> dict:
    return {"items": {k.lstrip("i"): v for k, v in items.items()}}


def qty(drops: SessionDrops) -> dict:
    return {r["key"]: r["qty"] for r in drops.rows()}


def started(**items) -> SessionDrops:
    d = SessionDrops()
    d.reset(estado(**items), SERVER_ITEMS)
    return d


def test_main_drops_are_always_listed_even_with_nothing_yet():
    assert [r["key"] for r in started().rows()] == ["bronze", "bike", "key", "shinyStone"]
    assert set(qty(started()).values()) == {0}


def test_counts_only_what_came_in_after_the_session_started():
    d = started(i70000=5, i70013=2)
    assert d.update(estado(i70000=8, i70013=2, i70011=1), SERVER_ITEMS) is True
    assert qty(d)["bronze"] == 3
    assert qty(d)["bike"] == 0
    assert qty(d)["key"] == 1


def test_spending_does_not_take_away_what_already_dropped():
    d = started()
    d.update(estado(i70000=4), SERVER_ITEMS)
    assert d.update(estado(i70000=1), SERVER_ITEMS) is False
    d.update(estado(i70000=2), SERVER_ITEMS)
    assert qty(d)["bronze"] == 5


def test_silver_and_gold_tokens_are_gone_from_the_counters():
    """Não são mais negociáveis no jogo: não contam nem aparecem."""
    d = started()
    assert d.update(estado(i70101=2, i70102=1), SERVER_ITEMS) is False
    assert not {"silver", "gold", "i70101", "i70102"} & set(qty(d))


def test_a_session_saved_with_old_tokens_forgets_them():
    d = SessionDrops()
    d.load({"gained": {"silver": 3, "gold": 1, "bronze": 2, "i70101": 4},
            "info": {"i70101": {"name": "Silver Boss Token"}}})
    assert qty(d) == {"bronze": 2, "bike": 0, "key": 0, "shinyStone": 0}


def test_old_tokens_are_not_offered_for_sale(env):  # noqa: F811
    from sales_api import catalog_items
    _, mgr, ids, _ = env
    conn = mgr.get(ids[0])
    conn.itens_nossos = SERVER_ITEMS
    conn.estado["items"] = {"70101": 2, "70102": 1, "70000": 3, "70014": 1}
    names = {i["name"] for i in catalog_items([conn])}
    assert "Bronze Boss Token" in names and "Fragmento de Mega Stone" in names
    assert not {"Silver Boss Token", "Gold Boss Token"} & names


def test_other_fragments_show_up_with_their_name_once_they_drop():
    d = started()
    d.update(estado(i70014=3, i59194=1), SERVER_ITEMS)
    extra = {r["name"]: r["qty"] for r in d.rows()[4:]}
    assert extra == {"Fragmento de Mega Stone": 3, "Fragmento de Z-Move": 1}


def test_common_loot_is_not_a_gem_drop():
    d = started()
    assert d.update(estado(i95=10, i5002=4, i204=7), SERVER_ITEMS) is False
    assert set(qty(d).values()) == {0}


def test_survives_a_restart_of_the_app():
    d = started()
    d.update(estado(i70000=2, i70014=1), SERVER_ITEMS)
    again = SessionDrops()
    again.load(d.dump())
    assert again.rows() == d.rows()


def test_session_saved_by_the_previous_version_keeps_its_counts():
    d = SessionDrops()
    d.load(None, legacy={"boss": 3, "key": 1, "shinyStone": 0, "bike": 2})
    assert (qty(d)["bronze"], qty(d)["key"], qty(d)["bike"]) == (3, 1, 2)


def test_clear_starts_counting_again_from_what_the_account_holds_now():
    d = started()
    d.update(estado(i70000=2), SERVER_ITEMS)
    d.clear(estado(i70000=2), SERVER_ITEMS)
    assert qty(d)["bronze"] == 0
    d.update(estado(i70000=3), SERVER_ITEMS)
    assert qty(d)["bronze"] == 1


def test_snapshot_lists_drops_with_icons_and_reset_clears_them(env):  # noqa: F811
    _, mgr, ids, _ = env
    conn = mgr.get(ids[0])
    conn.itens_nossos = SERVER_ITEMS
    conn.estado["items"] = {}
    conn.drops.clear(conn.estado, conn.itens_nossos)
    conn.drop_gate.credit([{"nome": "Fragmento de Mega Stone", "qtd": 2}])    # o abate avisou o drop
    conn.estado["items"] = {"70014": 2}
    conn.drops.update(conn.estado, conn.itens_nossos)
    rows = {r["key"]: r for r in account_snapshot(conn)["session"]["drops"]}
    assert rows["i70014"]["qty"] == 2
    assert rows["i70014"]["icon"] == "https://pokeidle.io/img/itens/mega.png"
    conn.reset_session()
    assert all(r["qty"] == 0 for r in account_snapshot(conn)["session"]["drops"])


def test_reset_is_saved_so_old_numbers_do_not_come_back(env):  # noqa: F811
    _, mgr, ids, _ = env
    conn = mgr.get(ids[0])
    conn.session_started = 1000.0
    conn.shinies.seen, conn.shinies.captured = 3, 1
    conn._save_session()
    conn.reset_session()
    saved = conn.session_store.get(conn._session_key)
    assert saved["started_at"] > 1000.0
    assert saved["shinies"] == {"seen": 0, "captured": 0}
    assert all(v == 0 for v in saved["gained"].values())
