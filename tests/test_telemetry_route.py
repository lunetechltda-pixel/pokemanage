from return_to_hunt import ReturnToHunt
from telemetry import account_snapshot
from test_routes_api import env  # noqa: F401  (fixture: 2 contas online, sem rede)


def test_snapshot_exposes_route_automation_and_flag(env):  # noqa: F811
    _, mgr, ids, store = env
    conn = mgr.get(ids[0])
    conn.estado["automation"] = {"autoPotion": True, "hpLimiar": 0.4, "autoRevive": False, "potionIds": [200]}
    store.set_route(ids[0], [{"level": 100, "slug": "shellder"}])
    store.set_flag(f"route_enabled:{ids[0]}", True)
    snap = account_snapshot(conn)
    assert snap["route"] == {"enabled": True, "blocked": None,
                             "next": {"level": 100, "slug": "shellder", "remaining": 10}}
    assert snap["automation"] == {"autoPotion": True, "hpLimiar": 0.4, "autoRevive": False}
    assert snap["returnToHunt"] is False


def test_snapshot_return_to_hunt_flag_and_missing_automation(env):  # noqa: F811
    _, mgr, ids, store = env
    conn = mgr.get(ids[0])
    conn.return_to_hunt = ReturnToHunt(conn, store)
    store.set_flag(f"return_to_hunt:{ids[0]}", True)
    snap = account_snapshot(conn)
    assert snap["returnToHunt"] is True
    assert snap["automation"] == {"autoPotion": False, "hpLimiar": None, "autoRevive": False}


def test_snapshot_without_runner_has_no_route(env):  # noqa: F811
    _, mgr, ids, _ = env
    conn = mgr.get(ids[0])
    conn.route = None
    assert account_snapshot(conn)["route"] is None
