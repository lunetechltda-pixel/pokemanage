"""Rotas da aba Prey e do "Retomar Agora"."""
from hunt_control import HuntControl
from prey import PreyManager, day_key

from test_actions_api import H, env  # noqa: F401


def wire(conn, store):
    conn.control = HuntControl(conn, store)
    conn.prey = PreyManager(conn, store)
    conn.estado["automation"]["prey"] = {"dia": day_key(conn.server_now_ms()), "cartelas": [
        {"lista": [90], "pk": 90, "bonus": "captura", "est": 2, "n": [0, 0, 0]}, None]}


def test_view_hunt_and_stop(env):  # noqa: F811
    c, conn, acc_id, store = env
    wire(conn, store)
    assert c.get(f"/api/accounts/{acc_id}/prey").status_code == 401
    r = c.get(f"/api/accounts/{acc_id}/prey", headers=H).json()
    assert r["prey"]["cards"][0]["hunt"]["slug"] == "shellder"
    r = c.post(f"/api/accounts/{acc_id}/prey/hunt", json={"card": 0}, headers=H).json()
    assert r["ok"] and r["prey"]["hunting"]["on"] is True
    r = c.delete(f"/api/accounts/{acc_id}/prey/hunt", headers=H).json()
    assert r["prey"]["hunting"]["on"] is False


def test_errors_come_back_as_messages(env):  # noqa: F811
    c, conn, acc_id, store = env
    wire(conn, store)
    r = c.post(f"/api/accounts/{acc_id}/prey/roll", json={"card": 1, "category": "tudo"}, headers=H)
    assert r.status_code == 409 and "bloqueada" in r.json()["error"]


def test_resume_now_ends_the_pause(env):  # noqa: F811
    c, conn, acc_id, store = env
    wire(conn, store)
    conn.on_surrender()
    assert conn.control.paused
    assert c.post(f"/api/accounts/{acc_id}/hunt-pause/resume", headers=H).json()["ok"]
    assert not conn.control.paused


def test_activities_none_also_stops_a_running_boss(env):  # noqa: F811
    c, conn, acc_id, _ = env
    stopped = []

    async def stop():
        stopped.append(True)

    conn.boss.stop = stop
    assert c.post(f"/api/accounts/{acc_id}/activity-profile", json={"profileId": 0}, headers=H).json()["ok"]
    assert stopped == [True]


def test_in_the_tower_the_prey_cannot_be_changed_but_can_be_looked_at_and_stopped(env):  # noqa: F811
    c, conn, acc_id, store = env
    wire(conn, store)
    conn.tower_busy = True
    r = c.post(f"/api/accounts/{acc_id}/prey/hunt", json={"card": 0}, headers=H)
    assert r.status_code == 409 and "Torre" in r.json()["error"]
    assert c.post(f"/api/accounts/{acc_id}/prey/roll", json={"card": 1, "category": "tudo"}, headers=H).status_code == 409
    assert c.get(f"/api/accounts/{acc_id}/prey", headers=H).status_code == 200
    assert c.delete(f"/api/accounts/{acc_id}/prey/hunt", headers=H).status_code == 200


def test_schedule_launch_and_cancel_routes(env):  # noqa: F811
    c, conn, acc_id, store = env
    wire(conn, store)
    url = f"/api/accounts/{acc_id}/prey"
    assert c.put(f"{url}/schedule", json={"windows": []}).status_code == 401
    body = {"windows": [{"from": 60, "to": 180}, {"from": 600, "to": 660}], "noTopCatch": False, "noTower": True}
    r = c.put(f"{url}/schedule", json=body, headers=H).json()
    s = r["prey"]["schedule"]
    assert r["ok"] and s["windows"] == [{"from": 60, "to": 180}, {"from": 600, "to": 660}] and s["noTopCatch"] is False and s["noTower"] is True
    assert c.put(f"{url}/schedule", json={"windows": [{"from": 9, "to": 3}]}, headers=H).status_code == 400
    r = c.put(f"{url}/schedule", json={"windows": []}, headers=H).json()
    assert r["prey"]["schedule"]["noTopCatch"] is True                       # o padrão volta quando não vem
    launched = c.post(f"{url}/launch", headers=H).json()
    assert launched["prey"]["schedule"]["armed"] is True and launched["prey"]["hunting"]["on"] is True
    cancelled = c.delete(f"{url}/launch", headers=H).json()
    assert cancelled["prey"]["schedule"]["armed"] is False and cancelled["prey"]["hunting"]["on"] is False
