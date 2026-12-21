"""Proxies salvos, proxy principal/reserva por conta, teste do proxy, limite por IP e troca quando um falha."""
import asyncio
import json
import os
import sqlite3
import tempfile

import pytest
from fastapi.testclient import TestClient

import admin_api
import browser_proxy
import config
import connection
from auth import Auth
from config import AccountConfig, ProxyConfig, build_account_config
from manager import AccountManager
from notify import DailyStats, Notifier
from store import Store
from telemetry import create_app

KEY = "chave-de-teste"
H = {"Authorization": f"Bearer {KEY}"}
PROXY = {"label": "Proxy 60", "scheme": "http", "host": "p60.exemplo.net", "port": 1337,
         "username": "u60", "password": "SEGREDO60"}
OTHER = {**PROXY, "label": "Proxy 69", "host": "p69.exemplo.net", "username": "u69", "password": "SEGREDO69"}


@pytest.fixture
def client(store, tmp_path, monkeypatch):
    spawned = []
    monkeypatch.setattr(AccountManager, "_spawn", lambda self, row: spawned.append(row["id"]))  # sem rede
    mgr = AccountManager(store, Notifier(""), DailyStats(path=str(tmp_path / "d.json")))
    app = create_app(mgr.connections, Auth(store, exposed=False, env_token=KEY), manager=mgr, store=store)
    c = TestClient(app)
    c.store, c.spawned = store, spawned
    return c


def new_proxy(c, body=PROXY):
    r = c.post("/api/proxies", json=body, headers=H)
    assert r.status_code == 200, r.text
    return r.json()["proxy"]["id"]


def new_account(c, nick, **extra):
    return c.post("/api/accounts/import", headers=H,
                  json={"nick": nick, "token": f"tok_{nick}_" + "q" * 20, "skip_test": True, **extra})


def patch(c, i, body):
    return c.patch(f"/api/accounts/{i}", headers=H, json=body)


# ------------------------------------------------------------------ banco
def test_migration_adds_the_proxy_columns_to_an_old_database_and_keeps_the_accounts(tmp_path):
    path = str(tmp_path / "velho.db")
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, nick TEXT NOT NULL, token TEXT NOT NULL,"
               " device_id TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, proxy_scheme TEXT, proxy_host TEXT,"
               " proxy_port INTEGER, proxy_user TEXT, proxy_pass TEXT, opts TEXT NOT NULL DEFAULT '{}',"
               " token_status TEXT NOT NULL DEFAULT 'unknown', token_detail TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL)")
    db.execute("INSERT INTO accounts (nick, token, device_id, proxy_host, proxy_port, proxy_pass, created_at)"
               " VALUES ('Ash', 'tok', 'dev-12345678', 'velho.host', 1080, 'senha', 1)")
    db.commit()
    db.close()
    Store(path)
    row = Store(path).list_accounts()[0]                 # abrir duas vezes não quebra
    assert row["nick"] == "Ash" and row["proxy"]["host"] == "velho.host" and row["proxy"]["password"] == "senha"
    assert row["proxy_id"] is None and row["backup"] is None


def test_the_local_seed_file_adds_proxies_once_and_never_a_password(store, tmp_path):
    seed = tmp_path / "proxies_iniciais.json"
    seed.write_text(json.dumps([{**PROXY, "password": "nao-importar"}, OTHER, {"label": "sem host"}]), encoding="utf-8")
    assert store.import_proxy_seed(str(seed)) == 2
    assert store.import_proxy_seed(str(seed)) == 0
    assert [(p["label"], p["password"]) for p in store.list_proxies()] == [("Proxy 60", ""), ("Proxy 69", "")]
    assert store.import_proxy_seed(str(tmp_path / "nao-existe.json")) == 0
    for p in store.list_proxies():                       # apagado pelo usuário não volta no próximo arranque
        store.delete_proxy(p["id"])
    assert store.import_proxy_seed(str(seed)) == 0 and store.list_proxies() == []


# ------------------------------------------------------------------ cadastro de proxies
def test_proxy_list_never_returns_the_password_and_an_empty_one_keeps_the_saved(client):
    pid = new_proxy(client)
    listed = client.get("/api/proxies", headers=H).json()
    assert listed["proxies"][0]["hasPassword"] is True and "SEGREDO60" not in json.dumps(listed)
    r = client.patch(f"/api/proxies/{pid}", headers=H, json={**PROXY, "label": "Novo nome", "password": ""})
    assert r.status_code == 200 and "SEGREDO60" not in r.text
    assert client.store.get_proxy(pid)["password"] == "SEGREDO60" and client.store.get_proxy(pid)["label"] == "Novo nome"


@pytest.mark.parametrize("bad, word", [
    ({"label": ""}, "nome"), ({"label": "x" * 41}, "nome"), ({"host": "com espaco"}, "host"), ({"host": ""}, "host"),
    ({"scheme": "socks4"}, "tipo"), ({"port": 0}, "porta"), ({"port": 70000}, "porta"),
])
def test_proxy_fields_are_validated_with_a_clear_message(client, bad, word):
    r = client.post("/api/proxies", headers=H, json={**PROXY, **bad})
    assert r.status_code == 400 and word in r.json()["error"].lower(), r.text
    assert client.store.list_proxies() == []


def test_a_proxy_in_use_cannot_be_deleted_as_primary_or_as_backup(client):
    a, b = new_proxy(client), new_proxy(client, OTHER)
    i = new_account(client, "Ash", proxy_id=a, backup_proxy_id=b).json()["account"]["numericId"]
    for pid in (a, b):
        r = client.delete(f"/api/proxies/{pid}", headers=H)
        assert r.status_code == 409 and "Ash" in r.json()["error"]
    assert patch(client, i, {"proxy_id": None, "backup_proxy_id": None}).status_code == 200
    assert client.delete(f"/api/proxies/{a}", headers=H).status_code == 200
    assert client.delete(f"/api/proxies/{a}", headers=H).status_code == 404


# ------------------------------------------------------------------ proxy da conta
def test_choosing_a_saved_proxy_fills_the_account_and_editing_it_updates_and_restarts(client):
    a, b = new_proxy(client), new_proxy(client, OTHER)
    acc = new_account(client, "Ash", proxy_id=a, backup_proxy_id=b).json()["account"]
    assert (acc["proxyId"], acc["backupProxyId"], acc["proxyLabel"], acc["backupLabel"]) == (a, b, "Proxy 60", "Proxy 69")
    assert "SEGREDO" not in json.dumps(acc)
    row = client.store.get_account(acc["numericId"])
    assert row["proxy"]["host"] == "p60.exemplo.net" and row["proxy"]["password"] == "SEGREDO60"
    assert row["backup"]["host"] == "p69.exemplo.net" and row["backup"]["password"] == "SEGREDO69"
    cfg = build_account_config(row)
    assert cfg.proxy.name == "Proxy 60" and cfg.backup_proxy.name == "Proxy 69"
    client.spawned.clear()
    client.patch(f"/api/proxies/{a}", headers=H, json={**PROXY, "port": 2000, "password": ""})
    assert client.store.get_account(acc["numericId"])["proxy"]["port"] == 2000 and client.spawned == [acc["numericId"]]


def test_typing_a_proxy_by_hand_drops_the_saved_one_and_null_means_direct(client):
    a = new_proxy(client)
    i = new_account(client, "Ash", proxy_id=a).json()["account"]["numericId"]
    patch(client, i, {"proxy": {"scheme": "socks5", "host": "mao", "port": 1}})
    row = client.store.get_account(i)
    assert row["proxy"]["host"] == "mao" and row["proxy_id"] is None
    patch(client, i, {"proxy_id": a})
    assert client.store.get_account(i)["proxy"]["host"] == "p60.exemplo.net"
    patch(client, i, {"proxy_id": None})
    assert client.store.get_account(i)["proxy"] is None


def test_the_backup_needs_a_primary_and_must_be_different(client):
    a, b = new_proxy(client), new_proxy(client, OTHER)
    r = new_account(client, "Ash", backup_proxy_id=b)
    assert r.status_code == 400 and "principal" in r.json()["error"]
    r = new_account(client, "Ash", proxy_id=a, backup_proxy_id=a)
    assert r.status_code == 400 and "diferente" in r.json()["error"]
    i = new_account(client, "Ash", proxy_id=a, backup_proxy_id=b).json()["account"]["numericId"]
    r = patch(client, i, {"proxy_id": None})             # tirar o principal deixando a reserva
    assert r.status_code == 400 and "principal" in r.json()["error"]
    assert new_account(client, "Misty", proxy_id=999).status_code == 400


def test_each_ip_takes_four_accounts_and_a_backup_occupies_a_seat(client):
    a, b = new_proxy(client), new_proxy(client, OTHER)
    for n in range(3):
        assert new_account(client, f"A{n}", proxy_id=a).status_code == 200
    assert new_account(client, "B0", proxy_id=b, backup_proxy_id=a).status_code == 200   # 4ª vaga do 60
    r = new_account(client, "A9", proxy_id=a)
    assert r.status_code == 409 and r.json()["error"].startswith("Limite de contas neste proxy atingido")
    for n in range(3):
        assert new_account(client, f"C{n}", proxy_id=b).status_code == 200               # 69 fecha em 4
    assert new_account(client, "C9", proxy_id=b).status_code == 409
    direct = [new_account(client, f"D{n}") for n in range(5)]
    assert [r.status_code for r in direct] == [200] * 4 + [409]
    assert "sem proxy" in direct[-1].json()["error"]


def test_the_limit_also_applies_when_moving_an_account(client):
    a = new_proxy(client)
    for n in range(4):
        new_account(client, f"A{n}", proxy_id=a)
    i = new_account(client, "D0").json()["account"]["numericId"]
    assert patch(client, i, {"proxy_id": a}).status_code == 409
    first = client.store.list_accounts()[0]["id"]
    assert patch(client, first, {"proxy_id": a, "nick": "Renomeada"}).status_code == 200   # quem já está continua editável


# ------------------------------------------------------------------ teste do proxy
async def _fake_proxy(status: str, body: str = ""):
    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(f"HTTP/1.1 {status}\r\n\r\n".encode())
        if status.startswith("200"):
            await reader.readuntil(b"\r\n\r\n")           # o GET que veio por dentro do túnel
            writer.write(f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n{body}".encode())
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


PLAIN = (("ip.exemplo", 80, "/json", False),)


def test_a_working_proxy_reports_ip_latency_and_provider():
    async def run():
        server, port = await _fake_proxy("200 Connection established", '{"ip": "203.0.113.7", "org": "AS1 Exemplo"}')
        async with server:
            return await browser_proxy.check(f"http://u:p@127.0.0.1:{port}", endpoints=PLAIN)

    r = asyncio.run(run())
    assert r["ok"] is True and r["ip"] == "203.0.113.7" and r["provider"] == "AS1 Exemplo"
    assert r["latencyMs"] >= 0 and r["verdict"] == "ok" and r["error"] == ""


@pytest.mark.parametrize("status, verdict, word", [
    ("407 Proxy Authentication Required", "credenciais", "senha"),
    ("403 Forbidden", "recusado", "recusou"),
])
def test_a_refusing_proxy_says_why(status, verdict, word):
    async def run():
        server, port = await _fake_proxy(status)
        async with server:
            return await browser_proxy.check(f"http://u:p@127.0.0.1:{port}", endpoints=PLAIN)

    r = asyncio.run(run())
    assert (r["ok"], r["verdict"]) == (False, verdict) and word in r["error"] and r["ip"] is None


def test_a_closed_port_and_a_silent_proxy_have_their_own_messages():
    async def run():
        closed = await browser_proxy.check("http://127.0.0.1:1", endpoints=PLAIN, timeout=5)

        async def silent(reader, writer):
            await reader.read()

        server = await asyncio.start_server(silent, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        slow = await browser_proxy.check(f"http://127.0.0.1:{port}", endpoints=PLAIN, timeout=1)
        server.close()
        return closed, slow

    closed, slow = asyncio.run(run())
    assert closed["verdict"] == "conexao" and slow["verdict"] == "tempo"


def test_the_test_button_saves_the_result_without_leaking_the_password(client, monkeypatch):
    pid = new_proxy(client)
    seen = []

    async def fake(url, **kw):
        seen.append(url)
        return {"ok": True, "ip": "203.0.113.7", "latencyMs": 80, "provider": "Exemplo", "verdict": "ok", "error": ""}

    monkeypatch.setattr(admin_api.browser_proxy, "check", fake)
    r = client.post(f"/api/proxies/{pid}/test", headers=H)
    assert r.status_code == 200 and "SEGREDO60" not in r.text and seen == ["http://u60:SEGREDO60@p60.exemplo.net:1337"]
    p = r.json()["proxy"]
    assert (p["lastCheckOk"], p["lastIp"], p["lastLatencyMs"], p["lastProvider"], p["lastVerdict"]) == \
        (True, "203.0.113.7", 80, "Exemplo", "ok")
    assert p["lastCheckAt"] > 0


def test_the_window_flags_turn_off_quic_but_keep_http2():
    args = browser_proxy.chromium_args(4321)
    assert "--disable-http2" not in args and "--disable-quic" in args and "--proxy-server=http://127.0.0.1:4321" in args


# ------------------------------------------------------------------ troca de proxy quando um falha
P1 = ProxyConfig("http", "um.exemplo", 1, "", "", name="Proxy 60")
P2 = ProxyConfig("http", "dois.exemplo", 2, "", "", name="Proxy 69")


def conn_with(proxy, backup=None):
    acc = AccountConfig(index=1, nick="Ash", token="tok_" + "a" * 20, device_id="dev-12345678",
                        proxy=proxy, backup_proxy=backup)
    return connection.AccountConnection(acc, config.Settings("wss://jogo.invalid/ws", set(), []),
                                        Notifier(""), DailyStats(path=os.path.join(tempfile.gettempdir(), "poke-teste-diario.json")))


def run_attempts(conn, monkeypatch, attempts, tunnel):
    """Roda o supervisor de verdade (sessão até o túnel) por N tentativas; devolve [(host usado, espera)]."""
    used, waits = [], []

    async def fake_tunnel(acc, ws_url):
        used.append(acc.proxy.host)
        tunnel(acc.proxy.host)
        raise AssertionError("o teste não abre sessão de verdade")

    async def no_probe(acc_proxy):
        raise OSError("sem consulta de IP")

    async def nap(seconds):
        waits.append(seconds)
        if len(waits) >= attempts:
            raise asyncio.CancelledError

    monkeypatch.setattr(connection, "open_tunnel", fake_tunnel)
    monkeypatch.setattr(connection, "probe_exit_ip", no_probe)
    monkeypatch.setattr(conn, "_nap", nap)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(conn.run_forever())
    return list(zip(used, waits))


def refuse(host):
    raise OSError("recusou")


def test_a_failing_proxy_hands_over_to_the_backup_and_backs_off_when_both_fail(monkeypatch):
    conn = conn_with(P1, P2)
    got = run_attempts(conn, monkeypatch, 6, refuse)
    assert [h for h, _ in got] == ["um.exemplo", "dois.exemplo"] * 3
    waits = [w for _, w in got]
    assert waits[0] == waits[1] == config.RECONNECT_DELAY and waits[2] < waits[3] < waits[4] <= connection.PROXY_BACKOFF_MAX_S
    assert "proxy" in conn.last_reason.lower()


def test_without_backup_it_keeps_trying_the_same_proxy_and_never_goes_direct(monkeypatch):
    conn = conn_with(P1)
    got = run_attempts(conn, monkeypatch, 3, refuse)
    assert [h for h, _ in got] == ["um.exemplo"] * 3 and got[0][1] < got[1][1] < got[2][1]
    assert conn.proxy == P1 and conn._no_proxy is False


def test_the_log_line_names_the_proxy_in_use_and_never_says_direct(monkeypatch, caplog):
    conn = conn_with(P1, P2)
    caplog.set_level("INFO")
    run_attempts(conn, monkeypatch, 2, refuse)
    text = caplog.text
    assert "proxy=http://um.exemplo:1" in text and "proxy=http://dois.exemplo:2" in text and "DIRETO" not in text
    assert conn.on_backup is False or conn.proxy == P2


def test_the_account_goes_back_to_the_primary_when_it_answers_again(monkeypatch):
    conn = conn_with(P1, P2)
    conn._proxy_failed("teste")
    assert conn.proxy == P2 and conn.on_backup

    class Sock:
        def close(self):
            pass

    async def down(acc, ws_url):
        raise OSError("ainda fora")

    async def up(acc, ws_url):
        assert acc.proxy == P1
        return Sock()

    monkeypatch.setattr(connection, "open_tunnel", down)
    assert asyncio.run(conn.check_primary()) is False and conn.proxy == P2
    monkeypatch.setattr(connection, "open_tunnel", up)
    assert asyncio.run(conn.check_primary()) is True and conn.proxy == P1 and not conn.on_backup


# ------------------------------------------------------------------ importar em 1 clique
def _fake_check(seen):
    async def check(url):
        seen.append(url)
        return {"ok": True, "verdict": "ok", "ip": "203.0.113.7", "latencyMs": 90, "provider": None, "error": ""}
    return check


def test_import_reads_one_line_formats_saves_and_tests_them(client, monkeypatch):
    seen = []
    monkeypatch.setattr(browser_proxy, "check", _fake_check(seen))
    text = ("p1.exemplo.net:1337:usuario-um:SEGREDO:UM\n"
            "\n"
            "socks5://dois:SEGREDO-DOIS@p2.exemplo.net:1080\n"
            "isso nao e um proxy SEGREDO-TRES")
    r = client.post("/api/proxies/import", json={"text": text}, headers=H)
    assert r.status_code == 200, r.text
    assert "SEGREDO" not in r.text                                        # a senha nunca volta
    one, two, bad = r.json()["results"]
    assert (one["ok"], two["ok"], bad["ok"]) == (True, True, False) and bad["line"] == 4 and bad["error"]
    assert (one["proxy"]["scheme"], one["proxy"]["host"], one["proxy"]["port"]) == ("http", "p1.exemplo.net", 1337)
    assert (two["proxy"]["scheme"], two["proxy"]["username"]) == ("socks5", "dois")
    assert one["proxy"]["lastIp"] == "203.0.113.7" and len(seen) == 2       # já saem testados
    assert client.store.get_proxy(one["proxy"]["id"])["password"] == "SEGREDO:UM"


def test_importing_the_same_proxy_again_updates_it_instead_of_duplicating(client, monkeypatch):
    monkeypatch.setattr(browser_proxy, "check", _fake_check([]))
    for password in ("SEGREDO-A", "SEGREDO-B"):
        client.post("/api/proxies/import", json={"text": f"p1.exemplo.net:1337:u:{password}"}, headers=H)
    saved = client.store.list_proxies()
    assert len(saved) == 1 and saved[0]["password"] == "SEGREDO-B"


@pytest.mark.parametrize("line", ["", "https://a:b@p1.exemplo.net:443", "socks4://p1.exemplo.net:1080",
                                  "p1.exemplo.net:99999:u:s", "p1.exemplo.net"])
def test_import_refuses_what_the_game_cannot_use(client, line):
    r = client.post("/api/proxies/import", json={"text": line}, headers=H)
    assert r.status_code == 400 or r.json()["results"][0]["ok"] is False
    assert client.store.list_proxies() == []


def test_the_list_tells_the_seats_of_each_ip_and_who_is_direct(client):
    pid = new_proxy(client)
    assert new_account(client, "Direto").json()["ok"]
    assert new_account(client, "Ash", proxy_id=pid).json()["ok"]
    j = client.get("/api/proxies", headers=H).json()
    assert j["direct"] == ["Direto"] and j["proxies"][0]["seats"] == 1
