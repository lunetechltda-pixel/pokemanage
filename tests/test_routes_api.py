import pytest
from fastapi.testclient import TestClient

from auth import Auth
from config import build_account_config
from connection import AccountConnection, State
from manager import AccountManager
from notify import DailyStats, Notifier
from routes import RouteRunner
from telemetry import create_app

KEY = "chave-de-teste"
H = {"Authorization": f"Bearer {KEY}"}
HUNTS = [{"slug": "shellder", "nivel": 30}, {"slug": "lapras", "nivel": 150}]


@pytest.fixture
def env(store, tmp_path, monkeypatch):
    mgr = AccountManager(store, Notifier(""), DailyStats(path=str(tmp_path / "d.json")))

    def fake_spawn(self, row):
        conn = AccountConnection(build_account_config(row), self.settings(), self.notifier, self.daily)
        conn.route = RouteRunner(conn, self.store)
        self._conns[conn.acc.index] = conn

    monkeypatch.setattr(AccountManager, "_spawn", fake_spawn)
    ids = [mgr.add({"nick": n, "token": "tok_" + n * 30, "device_id": "dev-1234567" + n}) for n in "ab"]
    for i in ids:
        c = mgr.get(i)
        c.state = State.ONLINE
        c.estado.update({"level": 300, "activeId": 1, "pokemons": [{"id": 1, "level": 90}]})
        c.hunts.extend(dict(h) for h in HUNTS)
    app = create_app(mgr.connections, Auth(store, exposed=False, env_token=KEY), manager=mgr, store=store)
    return TestClient(app), mgr, ids, store


def test_requires_login(env):
    c, _, ids, _ = env
    assert c.get(f"/api/accounts/{ids[0]}/route").status_code == 401
    assert c.put(f"/api/accounts/{ids[0]}/route", json={"enabled": True, "steps": []}).status_code == 401


def test_put_then_get_roundtrip(env):
    c, _, ids, _ = env
    body = {"enabled": True, "steps": [{"level": 100, "slug": "shellder"}, {"level": 200, "slug": "lapras"}]}
    assert c.put(f"/api/accounts/{ids[0]}/route", json=body, headers=H).json() == {"ok": True}
    j = c.get(f"/api/accounts/{ids[0]}/route", headers=H).json()
    assert j["enabled"] is True and j["returnToHunt"] is False and j["pokemonLevel"] == 90
    assert [(s["level"], s["slug"], s["done"]) for s in j["steps"]] == [(100, "shellder", False), (200, "lapras", False)]
    assert j["status"]["next"] == {"level": 100, "slug": "shellder", "remaining": 10}


@pytest.mark.parametrize("steps", [
    [{"level": 100, "slug": "nao-existe"}],
    [{"level": 100, "slug": "shellder"}, {"level": 100, "slug": "lapras"}],
    [{"level": 200, "slug": "shellder"}, {"level": 100, "slug": "lapras"}],
    [{"level": 0, "slug": "shellder"}],
])
def test_put_rejects_invalid_steps(env, steps):
    c, _, ids, store = env
    r = c.put(f"/api/accounts/{ids[0]}/route", json={"enabled": True, "steps": steps}, headers=H)
    assert r.status_code == 400
    assert store.list_route(ids[0]) == []


def test_put_empty_clears_route(env):
    c, _, ids, store = env
    c.put(f"/api/accounts/{ids[0]}/route", json={"enabled": True, "steps": [{"level": 100, "slug": "shellder"}]}, headers=H)
    c.put(f"/api/accounts/{ids[0]}/route", json={"enabled": False, "steps": []}, headers=H)
    assert store.list_route(ids[0]) == []
    assert c.get(f"/api/accounts/{ids[0]}/route", headers=H).json()["enabled"] is False


def test_put_discards_pending_attempt(env):
    c, mgr, ids, _ = env
    mgr.get(ids[0]).route._attempt = object()
    c.put(f"/api/accounts/{ids[0]}/route", json={"enabled": True, "steps": [{"level": 100, "slug": "shellder"}]}, headers=H)
    assert mgr.get(ids[0]).route._attempt is None


def test_unknown_account_404(env):
    c, *_ = env
    assert c.get("/api/accounts/999/route", headers=H).status_code == 404
    assert c.put("/api/accounts/999/route", json={"enabled": True, "steps": []}, headers=H).status_code == 404


def test_copy_to_other_account(env):
    c, _, ids, store = env
    c.put(f"/api/accounts/{ids[0]}/route", json={"enabled": True, "steps": [{"level": 100, "slug": "shellder"}]}, headers=H)
    r = c.post(f"/api/accounts/{ids[0]}/route/copy", json={"targets": [ids[1]]}, headers=H).json()
    assert r == {"ok": True, "copied": 1}
    assert [(s["level"], s["slug"], s["done"]) for s in store.list_route(ids[1])] == [(100, "shellder", False)]


def test_copy_rejects_slug_missing_in_target(env):
    c, mgr, ids, store = env
    c.put(f"/api/accounts/{ids[0]}/route", json={"enabled": True, "steps": [{"level": 100, "slug": "lapras"}]}, headers=H)
    mgr.get(ids[1]).hunts[:] = [HUNTS[0]]
    r = c.post(f"/api/accounts/{ids[0]}/route/copy", json={"targets": [ids[1]]}, headers=H)
    assert r.status_code == 400 and store.list_route(ids[1]) == []


def test_return_to_hunt_flag_endpoint(env):
    c, _, ids, store = env
    r = c.put(f"/api/accounts/{ids[0]}/return-to-hunt", json={"on": True}, headers=H).json()
    assert r == {"ok": True, "on": True}
    assert store.get_flag(f"return_to_hunt:{ids[0]}") is True
    assert c.get(f"/api/accounts/{ids[0]}/route", headers=H).json()["returnToHunt"] is True
    c.put(f"/api/accounts/{ids[0]}/return-to-hunt", json={"on": False}, headers=H)
    assert store.get_flag(f"return_to_hunt:{ids[0]}") is False


def test_return_to_hunt_requires_login_and_known_account(env):
    c, _, ids, _ = env
    assert c.put(f"/api/accounts/{ids[0]}/return-to-hunt", json={"on": True}).status_code == 401
    assert c.put("/api/accounts/999/return-to-hunt", json={"on": True}, headers=H).status_code == 404
