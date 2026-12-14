"""Login por IP no banco da nuvem (Supabase): a conexão, as travas do SQL e as telas usando um banco de mentira."""
import io
import json
import re
import urllib.error
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import cloud_users
from auth import SESSION_COOKIE, Auth
from manager import AccountManager
from notify import DailyStats, Notifier
from telemetry import create_app

PW = "senha-forte-123"
NEW = "outra-senha-456"
KAMI = "senha-da-kami-789"
CLOUD_IP = "198.51.100.7"
LOCAL_IP = "203.0.113.5"
SQL = (Path(__file__).resolve().parents[1] / "supabase" / "schema.sql")


# ------------------------------------------------------------ a conexão
class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_calls_the_database_function_with_the_publishable_key():
    seen = {}

    def opener(req, timeout):
        seen.update(url=req.full_url, headers={k.lower(): v for k, v in req.header_items()},
                    body=json.loads(req.data), timeout=timeout)
        return Reply(b'{"ok": true}')

    c = cloud_users.CloudUsers("https://x.supabase.co/", "sb_publishable_abc", opener=opener)
    assert c.call("pim_login", p_password="s") == {"ok": True}
    assert seen["url"] == "https://x.supabase.co/rest/v1/rpc/pim_login" and seen["body"] == {"p_password": "s"}
    assert seen["headers"]["apikey"] == "sb_publishable_abc" and "authorization" not in seen["headers"]
    assert seen["timeout"] > 0


def test_tells_apart_no_internet_from_a_database_not_installed_yet():
    def offline(req, timeout):
        raise urllib.error.URLError("sem rede")

    def missing(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "x", {}, io.BytesIO(b'{"code":"PGRST202"}'))

    with pytest.raises(cloud_users.CloudError) as e:
        cloud_users.CloudUsers("https://x.supabase.co", "k", opener=offline).call("pim_me")
    assert not isinstance(e.value, cloud_users.CloudNotReady)
    with pytest.raises(cloud_users.CloudNotReady):
        cloud_users.CloudUsers("https://x.supabase.co", "k", opener=missing).call("pim_me")


def test_the_app_ships_pointing_to_the_user_project_with_a_public_key_only():
    c = cloud_users.CloudUsers()
    assert c.url == "https://ocskizzdvjdfekgwzplk.supabase.co"
    assert c.key.startswith("sb_publishable_")           # a chave secreta nunca vai no instalador


# ------------------------------------------------------------ as travas do SQL
def sql() -> str:
    return "\n".join(line.split("--")[0] for line in SQL.read_text(encoding="utf-8").splitlines()).lower()


def test_nobody_reads_the_tables_with_the_key_that_ships_in_the_app():
    text = sql()
    for table in ("ip_users", "pim_kami", "pim_kami_sessions", "pim_attempts"):
        assert f"alter table public.{table} enable row level security" in text, table
        assert re.search(rf"revoke all on (table )?public\.{table} from [^;]*anon", text), table
    assert "create policy" not in text and not re.search(r"grant (select|insert|update|delete|all)", text)
    for column in ("ip", "password_hash", "role", "created_at", "last_login"):
        assert re.search(rf"\b{column}\b", text), column


def test_the_app_can_only_call_the_login_functions_never_create_the_kami_password():
    text = sql()
    allowed = set(re.findall(r"grant execute on function public\.(\w+)\([^)]*\) to anon", text))
    assert allowed == {"pim_me", "pim_register", "pim_login", "pim_kami_login", "pim_kami_users",
                       "pim_kami_reset", "pim_kami_logout"}
    every = set(re.findall(r"create or replace function public\.(\w+)", text))
    for fn in every:      # o Postgres libera funções para todos por padrão: cada uma precisa ser fechada
        assert re.search(rf"revoke execute on function public\.{fn}\([^)]*\) from public, anon, authenticated", text), fn
    assert "pim_kami_set" in every - allowed
    for body in re.split(r"create or replace function", text)[1:]:
        assert "set search_path = ''" in body


def test_the_ip_is_read_by_the_server_and_passwords_are_hashed_there():
    text = sql()
    assert "cf-connecting-ip" in text and "gen_salt('bf'" in text
    assert not re.search(r"function public\.pim_(register|login)\([^)]*p_ip", text)   # o app não diz o próprio IP
    assert not re.search(r"delete from public\.\w+\s*;", text)    # o Supabase recusa delete sem where


# ------------------------------------------------------------ as telas usando o banco
class FakeCloud:
    """Faz o que as funções do schema.sql fazem, em memória."""

    def __init__(self, ip=CLOUD_IP):
        self.ip, self.users, self.kami, self.tokens, self.down = ip, {}, KAMI, set(), None

    def call(self, fn, **p):
        if self.down:
            raise self.down
        return getattr(self, fn)(**p)

    def pim_me(self):
        u = self.users.get(self.ip)
        return {"ok": True, "ip": self.ip, "registered": u is not None, "hasPassword": bool(u and u["pw"]),
                "passVersion": u["v"] if u else 0, "kamiSet": bool(self.kami)}

    def pim_register(self, p_password):
        u = self.users.get(self.ip)
        if u and u["pw"]:
            return {"ok": False, "code": "exists"}
        v = u["v"] + 1 if u else 1
        self.users[self.ip] = {"pw": p_password, "v": v, "role": "user", "created": 1000.0, "last": 2000.0}
        return {"ok": True, "ip": self.ip, "passVersion": v}

    def pim_login(self, p_password):
        u = self.users.get(self.ip)
        if u is None:
            return {"ok": False, "code": "unknown"}
        if not u["pw"]:
            return {"ok": False, "code": "cleared"}
        if u["pw"] != p_password:
            return {"ok": False, "code": "wrong"}
        return {"ok": True, "ip": self.ip, "passVersion": u["v"]}

    def pim_kami_login(self, p_password):
        if not self.kami:
            return {"ok": False, "code": "unset"}
        if p_password != self.kami:
            return {"ok": False, "code": "wrong"}
        self.tokens.add("tok-1")
        return {"ok": True, "token": "tok-1"}

    def pim_kami_users(self, p_token):
        if p_token not in self.tokens:
            return {"ok": False, "code": "denied"}
        return {"ok": True, "users": [{"ip": ip, "role": u["role"], "hasPassword": bool(u["pw"]),
                                       "createdAt": u["created"], "lastLogin": u["last"]} for ip, u in self.users.items()]}

    def pim_kami_reset(self, p_token, p_ip, p_password):
        if p_token not in self.tokens:
            return {"ok": False, "code": "denied"}
        if p_ip not in self.users:
            return {"ok": False, "code": "unknown"}
        self.users[p_ip].update(pw=p_password or "", v=self.users[p_ip]["v"] + 1)
        return {"ok": True}

    def pim_kami_logout(self, p_token):
        self.tokens.discard(p_token)
        return {"ok": True}


def make(store, tmp_path, monkeypatch, cloud, *, client=("127.0.0.1", 50000)):
    monkeypatch.setattr(AccountManager, "_spawn", lambda self, row: None)
    mgr = AccountManager(store, Notifier(""), DailyStats(path=str(tmp_path / "d.json")))
    auth = Auth(store, desktop=True, ip_gate=True, ip_lookup=lambda: LOCAL_IP, cloud=cloud)
    return TestClient(create_app(mgr.connections, auth, manager=mgr, store=store), client=client)


def inside(c) -> bool:
    return c.get("/api/accounts").status_code == 200


def test_first_access_creates_the_account_in_the_cloud(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    c = make(store, tmp_path, monkeypatch, cloud)
    info = c.get("/api/auth/ip").json()
    assert info["ip"] == CLOUD_IP and info["registered"] is False and info["needsCode"] is False
    assert c.post("/api/auth/ip/register", json={"password": "curta"}).status_code == 400
    r = c.post("/api/auth/ip/register", json={"password": PW, "confirm": PW})
    assert r.status_code == 200 and SESSION_COOKIE in r.cookies and inside(c)
    assert cloud.users[CLOUD_IP]["pw"] == PW
    assert PW not in store.ip_user(CLOUD_IP)["password_hash"]          # a cópia local é só o hash
    assert c.post("/api/auth/ip/register", json={"password": NEW}).status_code == 409


def test_login_checks_the_password_in_the_cloud(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    cloud.pim_register(PW)
    c = make(store, tmp_path, monkeypatch, cloud)
    assert c.post("/api/auth/ip/login", json={"password": "errada-12345"}).status_code == 401
    assert not inside(c)
    assert c.post("/api/auth/ip/login", json={"password": PW}).status_code == 200 and inside(c)


def test_a_reset_by_the_kami_logs_the_person_out(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    c = make(store, tmp_path, monkeypatch, cloud)
    c.post("/api/auth/ip/register", json={"password": PW})
    assert c.get("/api/auth/status").json()["authenticated"] is True
    cloud.users[CLOUD_IP].update(pw=NEW, v=cloud.users[CLOUD_IP]["v"] + 1)      # resetada em outro computador
    c2 = make(store, tmp_path, monkeypatch, cloud)
    c2.cookies = c.cookies
    assert c2.get("/api/auth/status").json()["authenticated"] is False and not inside(c2)


def test_the_kami_lists_and_resets_in_the_cloud(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    cloud.pim_register(PW)
    c = make(store, tmp_path, monkeypatch, cloud)
    assert c.get("/api/admin/status").json()["kamiSet"] is True
    assert c.post("/api/admin/kami/setup", json={"password": "nova-kami-123"}).status_code == 409
    assert c.get("/api/admin/users").status_code == 401
    assert c.post("/api/admin/kami/login", json={"password": "errada-12345"}).status_code == 401
    assert c.post("/api/admin/kami/login", json={"password": KAMI}).status_code == 200
    users = c.get("/api/admin/users").json()["users"]
    assert users == [{"ip": CLOUD_IP, "role": "user", "hasPassword": True, "createdAt": 1000.0, "lastLogin": 2000.0}]
    assert c.post("/api/admin/users/reset", json={"ip": CLOUD_IP, "newPassword": NEW}).status_code == 200
    assert cloud.users[CLOUD_IP]["pw"] == NEW
    assert c.post("/api/admin/users/reset", json={"ip": CLOUD_IP, "clear": True}).status_code == 200
    assert cloud.users[CLOUD_IP]["pw"] == ""
    assert c.post("/api/admin/users/reset", json={"ip": "10.9.9.9", "clear": True}).status_code == 404
    c.post("/api/admin/logout")
    assert not cloud.tokens and c.get("/api/admin/users").status_code == 401


def test_without_internet_the_last_password_still_opens_the_app(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    make(store, tmp_path, monkeypatch, cloud).post("/api/auth/ip/register", json={"password": PW})
    cloud.down = cloud_users.CloudError("sem rede")
    c = make(store, tmp_path, monkeypatch, cloud)
    assert c.get("/api/auth/ip").json()["hasPassword"] is True
    assert c.post("/api/auth/ip/login", json={"password": "errada-12345"}).status_code == 401
    assert c.post("/api/auth/ip/login", json={"password": PW}).status_code == 200 and inside(c)


def test_without_internet_a_new_account_is_not_created_only_on_this_computer(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    cloud.down = cloud_users.CloudError("sem rede")
    c = make(store, tmp_path, monkeypatch, cloud)
    assert c.post("/api/auth/ip/register", json={"password": PW}).status_code == 503


def test_before_the_sql_is_installed_the_app_works_as_before(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    cloud.down = cloud_users.CloudNotReady("sem tabelas")
    c = make(store, tmp_path, monkeypatch, cloud)
    assert c.get("/api/auth/ip").json()["ip"] == LOCAL_IP
    assert c.post("/api/auth/ip/register", json={"password": PW}).status_code == 200 and inside(c)
    assert c.get("/api/admin/status").json()["kamiSet"] is False


def test_the_old_local_session_asks_to_log_in_again_once_to_reach_the_cloud(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    cloud.down = cloud_users.CloudNotReady("sem tabelas")
    c = make(store, tmp_path, monkeypatch, cloud)
    c.post("/api/auth/ip/register", json={"password": PW})
    cloud.down = None
    c2 = make(store, tmp_path, monkeypatch, cloud)
    c2.cookies = c.cookies
    assert c2.get("/api/auth/status").json()["authenticated"] is False
    assert c2.post("/api/auth/ip/register", json={"password": PW}).status_code == 200
    assert c2.get("/api/auth/status").json()["authenticated"] is True and cloud.users[CLOUD_IP]["pw"] == PW


def test_another_device_on_the_network_keeps_the_local_login(store, tmp_path, monkeypatch):
    cloud = FakeCloud()
    c = make(store, tmp_path, monkeypatch, cloud, client=("192.168.0.20", 50000))
    assert c.get("/api/auth/ip").json()["ip"] == "192.168.0.20" and not cloud.users
