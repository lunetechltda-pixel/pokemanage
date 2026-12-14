from anti_wipe import AntiWipe
from hunt_mode import HuntMode
from test_actions_api import H, env  # noqa: F401
from tower_raid import TowerRaid


def test_requires_login(env):  # noqa: F811
    c, *_ = env
    assert c.get("/api/logs").status_code == 401


def test_merges_the_logs_of_every_automation_newest_first(env):  # noqa: F811
    c, conn, acc_id, store = env
    conn.towerraid = TowerRaid(conn, store)
    conn.huntmode = HuntMode(conn, store)
    conn.antiwipe = AntiWipe(conn, store)
    conn.towerraid.events.append({"ts": 1_700_000_000_000, "text": "torre"})
    conn.huntmode.events.append({"ts": 1_700_000_200_000, "text": "modo"})
    conn.antiwipe.events.append({"ts": 1_700_000_100.0, "text": "anti-wipe"})     # este grava em segundos
    r = c.get("/api/logs", headers=H).json()["events"]
    assert [(e["source"], e["text"], e["ts"]) for e in r] == [
        ("Hunt automática", "modo", 1_700_000_200_000),
        ("Anti-wipe", "anti-wipe", 1_700_000_100_000),
        ("Torre e Raid", "torre", 1_700_000_000_000),
    ]
    assert r[0]["account"] == f"acc{acc_id}" and r[0]["nick"] == "Ash"


def test_limit_and_accounts_without_automations(env):  # noqa: F811
    c, conn, _, store = env
    assert c.get("/api/logs", headers=H).json()["events"] == []
    conn.huntmode = HuntMode(conn, store)
    for i in range(10):
        conn.huntmode.events.append({"ts": 1_700_000_000_000 + i, "text": str(i)})
    assert [e["text"] for e in c.get("/api/logs?limit=3", headers=H).json()["events"]] == ["9", "8", "7"]
