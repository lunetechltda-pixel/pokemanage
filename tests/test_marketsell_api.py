from test_actions_api import H, env  # noqa: F401


def _arm(env):  # noqa: F811
    from market_sell import AutoSell
    c, conn, acc_id, store = env
    conn.autosell = AutoSell(conn, store)
    return c, acc_id


def test_requires_login(env):  # noqa: F811
    c, _, acc_id, _ = env
    assert c.get(f"/api/accounts/{acc_id}/market-sell").status_code == 401


def test_roundtrip_and_validation(env):  # noqa: F811
    c, acc_id = _arm(env)
    url = f"/api/accounts/{acc_id}/market-sell"
    assert c.get(url, headers=H).json()["rules"] == []
    ok = {"on": True, "rules": [{"itemId": 209, "strategy": "avg_pct", "value": 90, "reserve": 5, "minPrice": 100}]}
    r = c.put(url, json=ok, headers=H).json()
    assert r["ok"] and r["rules"][0]["strategy"] == "avg_pct" and r["on"]
    bad = {"on": True, "rules": [{"itemId": 209, "strategy": "nope"}]}
    assert c.put(url, json=bad, headers=H).status_code == 400
    assert c.get("/api/accounts/999/market-sell", headers=H).status_code == 404


def test_gem_currency_is_saved(env):  # noqa: F811
    c, acc_id = _arm(env)
    url = f"/api/accounts/{acc_id}/market-sell"
    body = {"on": True, "rules": [{"itemId": 70000, "strategy": "fixed", "value": 30, "reserve": 3, "moeda": "orb"}]}
    assert c.put(url, json=body, headers=H).json()["rules"][0]["moeda"] == "orb"
