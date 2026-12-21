"""App do Windows: o painel abre sem senha; a senha é opcional e ligada em Configurações."""
from fastapi.testclient import TestClient

from auth import Auth
from manager import AccountManager
from notify import DailyStats, Notifier
from telemetry import create_app

PW = "senha-local-123"
HERE = "http://127.0.0.1:8080"


def make(store, tmp_path, monkeypatch, *, client=("127.0.0.1", 50000), base=HERE):
    monkeypatch.setattr(AccountManager, "_spawn", lambda self, row: None)
    mgr = AccountManager(store, Notifier(""), DailyStats(path=str(tmp_path / "d.json")))
    auth = Auth(store, exposed=True, desktop=True, env_token="")
    return TestClient(create_app(mgr.connections, auth, manager=mgr, store=store), client=client, base_url=base)


def status(c):
    return c.get("/api/auth/status").json()


def test_this_computer_opens_the_panel_without_a_password(store, tmp_path, monkeypatch):
    c = make(store, tmp_path, monkeypatch)
    st = status(c)
    assert st["mode"] == "login" and st["authenticated"] is True and st["locked"] is False and "ipGate" not in st
    assert c.get("/api/accounts").status_code == 200
    with c.websocket_connect("/ws/telemetry", headers={"host": "127.0.0.1:8080"}) as ws:
        assert ws.receive_json()


def test_old_ip_logins_in_the_database_do_not_block_anyone(store, tmp_path, monkeypatch):
    store.ip_user_add("10.0.0.1", "lixo-que-nao-e-hash")
    store.set_setting("pw_hash", "lixo")
    store.set_setting("lock_on", "1")
    c = make(store, tmp_path, monkeypatch)
    assert status(c)["authenticated"] is True and c.get("/api/accounts").status_code == 200


def test_other_sites_and_other_devices_still_need_a_password(store, tmp_path, monkeypatch):
    c = make(store, tmp_path, monkeypatch)
    for headers in ({"origin": "https://site-qualquer.example"}, {"sec-fetch-site": "cross-site"},
                    {"x-forwarded-for": "1.2.3.4"}):
        assert c.post("/api/sell-depot", headers=headers).status_code == 401, headers
    rebinding = make(store, tmp_path, monkeypatch, base="http://site-qualquer.example:8080")
    assert rebinding.get("/api/accounts").status_code == 401
    phone = make(store, tmp_path, monkeypatch, client=("192.168.0.20", 50000), base="http://192.168.0.2:8080")
    assert status(phone)["authenticated"] is False and phone.get("/api/accounts").status_code == 401


def test_the_password_can_be_turned_on_and_off(store, tmp_path, monkeypatch):
    c = make(store, tmp_path, monkeypatch)
    assert c.post("/api/auth/lock", json={"enabled": True, "password": "curta"}).status_code == 400
    assert c.post("/api/auth/lock", json={"enabled": True, "password": PW}).status_code == 200
    assert status(c)["locked"] is True and status(c)["authenticated"] is True
    other = make(store, tmp_path, monkeypatch)
    assert status(other)["authenticated"] is False and other.get("/api/accounts").status_code == 401
    assert other.post("/api/auth/lock", json={"enabled": False}).status_code == 401
    assert c.post("/api/auth/lock", json={"enabled": False, "current": "errada-12345"}).status_code == 403
    assert other.post("/api/auth/login", json={"password": PW}).status_code == 200
    assert other.post("/api/auth/lock", json={"enabled": False, "current": PW}).status_code == 200
    assert status(make(store, tmp_path, monkeypatch))["authenticated"] is True


def test_a_recovery_file_turns_the_password_off(store, tmp_path, monkeypatch):
    c = make(store, tmp_path, monkeypatch)
    c.post("/api/auth/lock", json={"enabled": True, "password": PW})
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    (tmp_path / "destravar.txt").write_text("")
    auth = Auth(store, exposed=True, desktop=True, env_token="")
    assert auth.recover() is True and auth.locked is False and not (tmp_path / "destravar.txt").exists()
