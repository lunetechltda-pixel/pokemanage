from test_actions_api import H, env  # noqa: F401


def _arm(env):  # noqa: F811
    from tower_raid import TowerRaid
    c, conn, acc_id, store = env
    conn.tower_busy = False
    conn.towerraid = TowerRaid(conn, store)
    return c, conn, acc_id


def test_requires_login(env):  # noqa: F811
    c, _, acc_id, _ = env
    assert c.get(f"/api/accounts/{acc_id}/tower-raid").status_code == 401


def test_get_and_put(env):  # noqa: F811
    c, conn, acc_id = _arm(env)
    r = c.get(f"/api/accounts/{acc_id}/tower-raid", headers=H).json()
    assert r["raid"] is False and r["tower"] is False and r["target"] == 10 and r["hour"] == 18
    body = {"raid": True, "tower": True, "target": 30, "hour": 19, "keepRaidToken": False}
    r = c.put(f"/api/accounts/{acc_id}/tower-raid", json=body, headers=H).json()
    assert r["ok"] and r["target"] == 30 and r["hour"] == 19 and r["keepRaidToken"] is False
    assert r["log"][-1]["text"] == "Configuração salva."


def test_rejects_bad_target_and_unknown_account(env):  # noqa: F811
    c, conn, acc_id = _arm(env)
    body = {"raid": True, "tower": True, "target": 15, "hour": 19}
    assert c.put(f"/api/accounts/{acc_id}/tower-raid", json=body, headers=H).status_code == 400
    assert c.get("/api/accounts/999/tower-raid", headers=H).status_code == 404


def test_put_saves_minutes_and_shortage_rule_and_a_partial_body_keeps_them(env):  # noqa: F811
    c, conn, acc_id = _arm(env)
    url = f"/api/accounts/{acc_id}/tower-raid"
    base = {"raid": False, "tower": True, "target": 30, "hour": 23}
    r = c.put(url, json={**base, "minute": 33, "jitter": 0, "onShortage": "buy", "maxTokenPrice": 5000}, headers=H).json()
    assert (r["hour"], r["minute"], r["jitter"], r["onShortage"], r["maxTokenPrice"]) == (23, 33, 0, "buy", 5000)
    assert r["next"]["state"] in ("agendada", "pendente") and r["next"]["at"]
    r = c.put(url, json=base, headers=H).json()          # corpo antigo, sem os campos novos
    assert (r["minute"], r["onShortage"], r["maxTokenPrice"]) == (33, "buy", 5000)


def test_put_rejects_buy_without_price_cap(env):  # noqa: F811
    c, conn, acc_id = _arm(env)
    body = {"raid": False, "tower": True, "target": 30, "hour": 19, "onShortage": "buy"}
    r = c.put(f"/api/accounts/{acc_id}/tower-raid", json=body, headers=H)
    assert r.status_code == 400 and "preço máximo" in r.json()["error"]


def test_put_with_only_the_boss_targets_keeps_the_rest_and_get_lists_the_team(env):  # noqa: F811
    c, conn, acc_id = _arm(env)
    conn.estado["pokemons"] = [{"id": 7, "nome": "Tyranitar", "tipos": ["ROCK", "DARK"], "hp": 80, "slot": 1, "level": 90}]
    conn.towerraid._remember(["reviver"])
    c.put(f"/api/accounts/{acc_id}/tower-raid", json={"raid": True, "tower": True, "target": 30, "hour": 19}, headers=H)
    r = c.put(f"/api/accounts/{acc_id}/tower-raid", json={"targets": {"reviver": 7}}, headers=H).json()
    assert r["ok"] and r["targets"] == {"reviver": 7} and r["target"] == 30 and r["tower"] is True
    assert r["team"] == [{"id": 7, "name": "Tyranitar", "level": 90, "hp": 80, "maxHp": 0, "slot": 1, "speciesId": None, "types": ["ROCK", "DARK"]}]
    assert c.put(f"/api/accounts/{acc_id}/tower-raid", json={"targets": {"nada": 7}}, headers=H).status_code == 400


def test_top_catch_card_route(env):  # noqa: F811
    from top_catch import TopCatch
    c, conn, acc_id, store = env
    conn.topcatch = TopCatch(conn, store)
    r = c.get(f"/api/accounts/{acc_id}/top-catch", headers=H).json()
    assert r["on"] is False and r["species"] == [] and r["running"] is False
    assert c.get(f"/api/accounts/{acc_id}/top-catch").status_code == 401
