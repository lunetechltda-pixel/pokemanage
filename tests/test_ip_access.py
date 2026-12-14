"""Login por IP: o IP público identifica o usuário, a senha é cadastrada no primeiro acesso, e a Kami (admin)
vê os IPs e reseta senhas. Tudo local (SQLite), sem senha escrita no código."""
import pytest
from fastapi.testclient import TestClient

from auth import ADMIN_COOKIE, SESSION_COOKIE, Auth
from manager import AccountManager
from notify import DailyStats, Notifier
from telemetry import create_app

PW = "senha-forte-123"
KAMI = "senha-da-kami-456"
MY_IP = "203.0.113.5"


def make(store, tmp_path, monkeypatch, *, lookup=None, client=("127.0.0.1", 50000)):
    monkeypatch.setattr(AccountManager, "_spawn", lambda self, row: None)
    mgr = AccountManager(store, Notifier(""), DailyStats(path=str(tmp_path / "d.json")))
    auth = Auth(store, desktop=True, ip_gate=True, ip_lookup=lookup or (lambda: MY_IP))
    app = create_app(mgr.connections, auth, manager=mgr, store=store)
    return TestClient(app, client=client), auth


def test_the_gate_blocks_everything_until_the_ip_logs_in(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    assert c.get("/api/accounts").status_code == 401
    assert c.get("/api/auth/status").json()["authenticated"] is False


def test_first_access_shows_the_ip_and_creates_the_password(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    info = c.get("/api/auth/ip").json()
    assert info["ip"] == MY_IP and info["registered"] is False and info["hasPassword"] is False
    assert info["needsCode"] is False and info["minPassword"] == 8
    assert c.post("/api/auth/ip/register", json={"password": "curta"}).status_code == 400
    assert c.post("/api/auth/ip/register", json={"password": PW, "confirm": "diferente-123"}).status_code == 400
    r = c.post("/api/auth/ip/register", json={"password": PW, "confirm": PW})
    assert r.status_code == 200 and SESSION_COOKIE in r.cookies
    assert c.get("/api/accounts").status_code == 200
    row = store.ip_user(MY_IP)
    assert row["role"] == "user" and row["created_at"] and row["last_login"]
    assert PW not in row["password_hash"] and row["password_hash"].startswith("scrypt$")
    assert c.post("/api/auth/ip/register", json={"password": "outra-senha-1"}).status_code == 409


def test_next_access_asks_only_for_the_password(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    c.post("/api/auth/ip/register", json={"password": PW})
    c2, _ = make(store, tmp_path, monkeypatch)
    assert c2.get("/api/auth/ip").json()["registered"] is True
    assert c2.post("/api/auth/ip/login", json={"password": "errada-123"}).status_code == 401
    assert c2.get("/api/accounts").status_code == 401
    before = store.ip_user(MY_IP)["last_login"]
    r = c2.post("/api/auth/ip/login", json={"password": PW, "remember": True})
    assert r.status_code == 200 and "max-age" in r.headers["set-cookie"].lower()
    assert store.ip_user(MY_IP)["last_login"] >= before
    c3, _ = make(store, tmp_path, monkeypatch)
    r = c3.post("/api/auth/ip/login", json={"password": PW, "remember": False})
    assert r.status_code == 200 and "max-age" not in r.headers["set-cookie"].lower()       # some ao fechar o app


def test_another_ip_is_a_different_user(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    c.post("/api/auth/ip/register", json={"password": PW})
    other, _ = make(store, tmp_path, monkeypatch, lookup=lambda: "198.51.100.8")
    assert other.get("/api/auth/ip").json()["registered"] is False
    assert other.post("/api/auth/ip/login", json={"password": PW}).status_code == 404       # não cadastrado


def test_a_visitor_from_another_device_is_identified_by_its_own_ip(store, tmp_path, monkeypatch):
    c, auth = make(store, tmp_path, monkeypatch, client=("198.51.100.77", 4000))
    info = c.get("/api/auth/ip").json()
    assert info["ip"] == "198.51.100.77" and info["needsCode"] is True               # IP novo de fora: precisa do código
    assert c.post("/api/auth/ip/register", json={"password": PW}).status_code == 403
    assert c.post("/api/auth/ip/register", json={"password": PW, "code": auth.setup_code()}).status_code == 200


def test_the_ip_lookup_falls_back_to_the_last_known_one(store, tmp_path, monkeypatch):
    def down():
        raise OSError("sem internet")

    c, _ = make(store, tmp_path, monkeypatch, lookup=down)
    assert c.get("/api/auth/ip").status_code == 503
    store.set_setting("last_public_ip", MY_IP)
    assert c.get("/api/auth/ip").json()["ip"] == MY_IP


def test_the_lookup_is_remembered_for_next_time(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    c.get("/api/auth/ip")
    assert store.get_setting("last_public_ip") == MY_IP


# ------------------------------------------------------------------ Kami
def test_kami_creates_her_own_password_and_it_is_never_in_the_code(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    assert c.get("/api/admin/status").json() == {"kamiSet": False, "isAdmin": False, "needsCode": False, "minPassword": 8}
    assert c.post("/api/admin/kami/setup", json={"password": "curta"}).status_code == 400
    r = c.post("/api/admin/kami/setup", json={"password": KAMI})
    assert r.status_code == 200 and ADMIN_COOKIE in r.cookies and SESSION_COOKIE in r.cookies
    assert c.get("/api/accounts").status_code == 200                        # a Kami também entra no app
    assert c.get("/api/admin/status").json()["isAdmin"] is True
    assert KAMI not in store.get_setting("kami_pw_hash") and store.get_setting("kami_pw_hash").startswith("scrypt$")
    assert c.post("/api/admin/kami/setup", json={"password": "outra-senha-1"}).status_code == 409


def test_kami_login(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    c.post("/api/admin/kami/setup", json={"password": KAMI})
    c2, _ = make(store, tmp_path, monkeypatch)
    assert c2.post("/api/admin/kami/login", json={"password": PW}).status_code == 401
    assert c2.get("/api/admin/users").status_code == 401
    assert c2.post("/api/admin/kami/login", json={"password": KAMI}).status_code == 200
    assert c2.get("/api/admin/users").status_code == 200


def test_a_normal_user_cannot_open_the_admin_area(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    c.post("/api/auth/ip/register", json={"password": PW})
    assert c.get("/api/admin/users").status_code == 401
    c.cookies.set(ADMIN_COOKIE, c.cookies.get(SESSION_COOKIE))               # copiar o cookie de usuário não vale
    assert c.get("/api/admin/users").status_code == 401
    assert c.post("/api/admin/users/reset", json={"ip": MY_IP, "clear": True}).status_code == 401


def test_kami_lists_the_ips_and_resets_a_password(store, tmp_path, monkeypatch):
    user, _ = make(store, tmp_path, monkeypatch)
    user.post("/api/auth/ip/register", json={"password": PW})
    kami, _ = make(store, tmp_path, monkeypatch, lookup=lambda: "198.51.100.8")
    kami.post("/api/admin/kami/setup", json={"password": KAMI})
    rows = kami.get("/api/admin/users").json()["users"]
    assert [r["ip"] for r in rows] == [MY_IP]
    assert rows[0]["role"] == "user" and rows[0]["hasPassword"] is True and rows[0]["lastLogin"] and rows[0]["createdAt"]
    assert "password" not in str(rows[0]).lower().replace("haspassword", "")      # nunca o hash

    # define uma nova senha: a antiga para de valer, a nova entra
    assert kami.post("/api/admin/users/reset", json={"ip": MY_IP, "newPassword": "senha-nova-789"}).status_code == 200
    again, _ = make(store, tmp_path, monkeypatch)
    assert again.post("/api/auth/ip/login", json={"password": PW}).status_code == 401
    assert again.post("/api/auth/ip/login", json={"password": "senha-nova-789"}).status_code == 200

    # limpa a senha: no próximo acesso o usuário cria outra, sem código
    assert kami.post("/api/admin/users/reset", json={"ip": MY_IP, "clear": True}).status_code == 200
    assert kami.get("/api/admin/users").json()["users"][0]["hasPassword"] is False
    fresh, _ = make(store, tmp_path, monkeypatch)
    info = fresh.get("/api/auth/ip").json()
    assert info["registered"] is True and info["hasPassword"] is False
    assert fresh.post("/api/auth/ip/login", json={"password": PW}).status_code == 409        # tem que criar primeiro
    assert fresh.post("/api/auth/ip/register", json={"password": "terceira-senha-1"}).status_code == 200


def test_a_reset_ends_the_sessions_of_that_user(store, tmp_path, monkeypatch):
    user, _ = make(store, tmp_path, monkeypatch)
    user.post("/api/auth/ip/register", json={"password": PW})
    assert user.get("/api/accounts").status_code == 200
    kami, _ = make(store, tmp_path, monkeypatch, lookup=lambda: "198.51.100.8")
    kami.post("/api/admin/kami/setup", json={"password": KAMI})
    kami.post("/api/admin/users/reset", json={"ip": MY_IP, "clear": True})
    assert user.get("/api/accounts").status_code == 401


def test_reset_validates_the_request(store, tmp_path, monkeypatch):
    kami, _ = make(store, tmp_path, monkeypatch)
    kami.post("/api/admin/kami/setup", json={"password": KAMI})
    assert kami.post("/api/admin/users/reset", json={"ip": "1.2.3.4", "clear": True}).status_code == 404
    store.ip_user_add("1.2.3.4", "", "user")
    assert kami.post("/api/admin/users/reset", json={"ip": "1.2.3.4"}).status_code == 400           # sem nada a fazer
    assert kami.post("/api/admin/users/reset", json={"ip": "1.2.3.4", "newPassword": "curta"}).status_code == 400


# ------------------------------------------------------------------ consulta do IP público
class FakeResp:
    def __init__(self, text):
        self.text = text

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.text.encode()


def test_the_public_ip_lookup_tries_the_next_service_and_only_accepts_a_real_ip(monkeypatch):
    import ip_access
    calls = []

    def fake(req, timeout):
        calls.append(req.full_url)
        if len(calls) == 1:
            raise OSError("fora do ar")
        if len(calls) == 2:
            return FakeResp("<html>não sou um ip</html>")
        return FakeResp("203.0.113.9\n")

    monkeypatch.setattr(ip_access.urllib.request, "urlopen", fake)
    assert ip_access.fetch_public_ip() == "203.0.113.9"
    assert len(calls) == 3 and all(u.startswith("https://") for u in calls)

    monkeypatch.setattr(ip_access.urllib.request, "urlopen", lambda req, timeout: FakeResp('{"ip": "198.51.100.1"}'))
    assert ip_access.fetch_public_ip() == "198.51.100.1"

    def broken(req, timeout):
        raise OSError("sem rede")

    monkeypatch.setattr(ip_access.urllib.request, "urlopen", broken)
    with pytest.raises(OSError):
        ip_access.fetch_public_ip()


def test_status_tells_the_web_app_to_show_the_ip_login(store, tmp_path, monkeypatch):
    c, _ = make(store, tmp_path, monkeypatch)
    st = c.get("/api/auth/status").json()
    assert st["ipGate"] is True and st["mode"] == "login" and st["authenticated"] is False
