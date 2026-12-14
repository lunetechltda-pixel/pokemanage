from test_routes_api import H, env  # noqa: F401  (fixture: 2 contas online, sem rede)
from anti_wipe import AntiWipe
from telemetry import account_snapshot

TEAM = [{"id": 1, "nome": "Charizard", "level": 100, "hp": 400, "maxHp": 500, "slot": 0},
        {"id": 2, "nome": "Rattata", "level": 5, "hp": 20, "maxHp": 20, "slot": 1},
        {"id": 3, "nome": "Caixa", "level": 50, "hp": 90, "maxHp": 90}]


def _setup(env):  # noqa: F811
    c, mgr, ids, store = env
    conn = mgr.get(ids[0])
    conn.estado["pokemons"] = [dict(p) for p in TEAM]
    conn.antiwipe = AntiWipe(conn, store)
    return c, mgr, ids, store


def test_requires_login(env):  # noqa: F811
    c, _, ids, _ = env
    assert c.get(f"/api/accounts/{ids[0]}/focus").status_code == 401


def test_get_lists_team_only_with_slot_and_defaults(env):  # noqa: F811
    c, _, ids, _ = _setup(env)
    r = c.get(f"/api/accounts/{ids[0]}/focus", headers=H).json()
    assert r["focusId"] is None and r["mode"] == "off" and r["log"] == []
    assert [p["id"] for p in r["team"]] == [1, 2]
    assert r["team"][0]["name"] == "Charizard" and r["team"][0]["maxHp"] == 500


def test_put_saves_and_get_reflects(env):  # noqa: F811
    c, _, ids, store = _setup(env)
    assert c.put(f"/api/accounts/{ids[0]}/focus", json={"focusId": 1, "mode": "center"}, headers=H).json()["ok"]
    assert store.get_setting(f"focus_id:{ids[0]}") == "1" and store.get_setting(f"antiwipe_mode:{ids[0]}") == "center"
    r = c.get(f"/api/accounts/{ids[0]}/focus", headers=H).json()
    assert r["focusId"] == 1 and r["mode"] == "center"


def test_put_rejects_bad_mode_and_focus_outside_team(env):  # noqa: F811
    c, _, ids, _ = _setup(env)
    assert c.put(f"/api/accounts/{ids[0]}/focus", json={"focusId": 1, "mode": "x"}, headers=H).status_code == 422
    assert c.put(f"/api/accounts/{ids[0]}/focus", json={"focusId": 3, "mode": "center"}, headers=H).status_code == 400
    assert c.put(f"/api/accounts/{ids[0]}/focus", json={"focusId": 99, "mode": "center"}, headers=H).status_code == 400


def test_mode_on_without_focus_is_rejected(env):  # noqa: F811
    c, _, ids, _ = _setup(env)
    r = c.put(f"/api/accounts/{ids[0]}/focus", json={"focusId": None, "mode": "revive"}, headers=H)
    assert r.status_code == 400 and "Foco" in r.json()["error"]


def test_clearing_focus_with_mode_off(env):  # noqa: F811
    c, _, ids, store = _setup(env)
    c.put(f"/api/accounts/{ids[0]}/focus", json={"focusId": 1, "mode": "revive"}, headers=H)
    assert c.put(f"/api/accounts/{ids[0]}/focus", json={"focusId": None, "mode": "off"}, headers=H).json()["ok"]
    assert store.get_setting(f"focus_id:{ids[0]}") == ""


def test_unknown_account_404(env):  # noqa: F811
    c, *_ = env
    assert c.get("/api/accounts/99/focus", headers=H).status_code == 404


def test_snapshot_has_focus_card(env):  # noqa: F811
    c, mgr, ids, store = _setup(env)
    conn = mgr.get(ids[0])
    assert account_snapshot(conn)["focus"] is None
    c.put(f"/api/accounts/{ids[0]}/focus", json={"focusId": 1, "mode": "revive"}, headers=H)
    f = account_snapshot(conn)["focus"]
    assert f["id"] == 1 and f["name"] == "Charizard" and f["hp"] == 400 and f["maxHp"] == 500
    assert f["mode"] == "revive" and f["level"] == 100 and "looktype" in f
