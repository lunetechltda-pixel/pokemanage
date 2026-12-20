from hunt_mode import HuntMode
from test_actions_api import H, env  # noqa: F401
from tower_raid import TowerRaid


def _arm(env):  # noqa: F811
    c, conn, acc_id, store = env
    conn.huntmode = HuntMode(conn, store)
    return c, conn, acc_id


def test_requires_login(env):  # noqa: F811
    c, _, acc_id, _ = env
    assert c.get(f"/api/accounts/{acc_id}/hunt-mode").status_code == 401
    assert c.post(f"/api/accounts/{acc_id}/hunt-mode/ranking", json={"lines": []}).status_code == 401


def test_get_put_and_validation(env):  # noqa: F811
    c, conn, acc_id = _arm(env)
    url = f"/api/accounts/{acc_id}/hunt-mode"
    assert c.get(url, headers=H).json()["mode"] == "off"
    r = c.put(url, json={"mode": "xp", "maxDeaths": 2}, headers=H).json()
    assert r["ok"] and r["mode"] == "xp" and r["maxDeaths"] == 2
    assert c.put(url, json={"mode": "turbo"}, headers=H).status_code == 400
    assert c.get("/api/accounts/999/hunt-mode", headers=H).status_code == 404


def test_ranking_moves_the_account_to_the_best_hunt(env):  # noqa: F811
    c, conn, acc_id = _arm(env)                       # nível 300, em "shellder"; "lapras" libera no 150
    c.put(f"/api/accounts/{acc_id}/hunt-mode", json={"mode": "xp"}, headers=H)
    lines = [{"slug": "shellder", "xpPokemonH": 100, "ouroH": 1, "kph": 10, "mortesH": 0, "inviavel": False},
             {"slug": "lapras", "xpPokemonH": 900, "ouroH": 1, "kph": 10, "mortesH": 0, "inviavel": False}]
    r = c.post(f"/api/accounts/{acc_id}/hunt-mode/ranking", json={"lines": lines}, headers=H).json()
    assert r["action"] == "switch" and r["slug"] == "lapras"
    assert conn.pending_hunt == "lapras"


def test_snapshot_tells_the_panel_the_mode_and_the_next_tower(env):  # noqa: F811
    from telemetry import account_snapshot

    c, conn, acc_id = _arm(env)
    _, _, _, store = env
    snap = account_snapshot(conn)
    assert snap["huntMode"] == "xp" or snap["huntMode"] == "off"
    conn.towerraid = TowerRaid(conn, store)
    assert account_snapshot(conn)["tower"] == {"state": "off", "at": None, "target": 10, "busy": False, "floor": None, "done": 0}
    conn.towerraid.configure(tower=True, target=30)
    conn.huntmode.configure(mode="outland")
    snap = account_snapshot(conn)
    assert snap["huntMode"] == "outland"
    assert snap["tower"]["target"] == 30 and snap["tower"]["state"] in ("agendada", "pendente")


def test_snapshot_without_the_new_parts_still_works(env):  # noqa: F811
    from telemetry import account_snapshot

    _, conn, _, _ = env
    conn.towerraid = None
    conn.huntmode = None
    snap = account_snapshot(conn)
    assert snap["huntMode"] == "off" and snap["tower"] is None


def test_snapshot_carries_the_status_text_and_the_revision(env):  # noqa: F811
    from telemetry import account_snapshot

    c, conn, acc_id = _arm(env)
    c.put(f"/api/accounts/{acc_id}/hunt-mode", json={"mode": "xp"}, headers=H)
    first = account_snapshot(conn)
    assert first["huntStatus"]["mode"] == "xp" and "Subir XP" in first["huntStatus"]["text"]
    c.put(f"/api/accounts/{acc_id}/hunt-mode", json={"mode": "outland"}, headers=H)
    second = account_snapshot(conn)
    assert second["huntRev"] > first["huntRev"]
    assert "Subir XP" not in second["huntStatus"]["text"] and "Gemas (Outland)" in second["huntStatus"]["text"]
    conn.huntmode.configure(mode="off")
    assert account_snapshot(conn)["huntStatus"] is None
