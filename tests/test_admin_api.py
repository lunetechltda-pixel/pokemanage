import json

import pytest
from fastapi.testclient import TestClient

import admin_api
from auth import Auth
from manager import AccountManager
from notify import DailyStats, Notifier
from telemetry import create_app

KEY = "chave-de-teste"
H = {"Authorization": f"Bearer {KEY}"}
TOKEN = "tok_" + "z" * 30
GOOD_JSON = json.dumps({"nick": "Ash", "token": TOKEN, "dispositivo": "dev-12345678"})


@pytest.fixture
def client(store, tmp_path, monkeypatch):
    async def fake_probe(acc, ws_url, timeout=25.0):
        if acc.token.endswith("BAD"):
            return {"ok": False, "kind": "invalid", "detail": "Sessão inválida ou expirada: reimporte a conta"}
        return {"ok": True, "kind": "ok", "detail": "", "nick": acc.nick.upper(), "level": 7, "hunts": []}

    monkeypatch.setattr(admin_api, "probe_account", fake_probe)
    monkeypatch.setattr(AccountManager, "_spawn", lambda self, row: None)  # sem rede
    mgr = AccountManager(store, Notifier(""), DailyStats(path=str(tmp_path / "d.json")))
    app = create_app(mgr.connections, Auth(store, exposed=False, env_token=KEY), manager=mgr, store=store)
    c = TestClient(app)
    c.store = store
    return c


def post(c, body):
    return c.post("/api/accounts/import", json=body, headers=H)


def test_requires_key(client):
    assert client.get("/api/accounts").status_code == 401
    assert client.get("/api/accounts", headers={"Authorization": "Bearer errada"}).status_code == 401
    assert client.get("/api/accounts", headers=H).status_code == 200
    assert client.get(f"/api/accounts?token={KEY}").status_code == 200


def test_brute_force_is_limited(client):
    bad = {"Authorization": "Bearer x"}
    codes = [client.get("/api/accounts", headers=bad).status_code for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    assert client.get("/api/accounts", headers=H).status_code == 429  # bloqueado até com a chave certa


@pytest.mark.parametrize("text", [
    GOOD_JSON,
    json.dumps({"t": "hello", "nick": "Ash", "token": TOKEN, "delta": 1, "dispositivo": "dev-12345678"}),
    "frame: " + GOOD_JSON,
    json.dumps({"sessao": json.dumps({"nick": "Ash", "token": TOKEN}), "id-dispositivo": "dev-12345678"}),
])
def test_import_accepts_formats(client, text):
    r = post(client, {"text": text})
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    acc = r.json()["account"]
    assert acc["nick"] == "ASH"  # o nome oficial vem do welcome
    assert TOKEN not in r.text and "z" * 20 not in r.text  # token nunca volta pela API
    assert client.store.get_account(acc["numericId"])["device_id"] == "dev-12345678"


def test_import_generates_device_and_warns_without_proxy(client):
    j = post(client, {"nick": "Ash", "token": TOKEN}).json()
    assert j["generatedDevice"] is True
    assert any("sem proxy" in w for w in j["warnings"])


@pytest.mark.parametrize("body", [
    {"text": ""}, {"text": "abc"}, {"text": json.dumps({"nick": "A"})},
    {"nick": "Ash", "token": "curto"}, {"nick": "", "token": TOKEN},
    {"nick": "Ash", "token": TOKEN, "device_id": "inválido!"},
])
def test_import_rejects_bad_input(client, body):
    r = post(client, body)
    assert r.status_code == 400 and "error" in r.json()
    assert client.store.count_accounts() == 0


def test_failed_probe_does_not_save_but_skip_test_does(client):
    bad = {"nick": "Ash", "token": "tok_" + "y" * 20 + "BAD"}
    r = post(client, bad)
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["test"]["kind"] == "invalid"
    assert client.store.count_accounts() == 0
    assert post(client, {**bad, "skip_test": True}).json()["ok"] is True
    assert client.store.count_accounts() == 1


def test_duplicate_and_limit(client):
    assert post(client, {"text": GOOD_JSON}).json()["ok"]
    assert post(client, {"text": GOOD_JSON}).status_code == 409
    for i in range(3):
        assert post(client, {"nick": f"N{i}", "token": f"tok_{i}" + "q" * 20}).json()["ok"]
    r = post(client, {"nick": "Quinta", "token": "tok_5" + "q" * 20})
    assert r.status_code == 409 and "Limite" in r.json()["error"]


def test_patch_keeps_proxy_password_and_can_remove_proxy(client):
    acc = post(client, {"nick": "Ash", "token": TOKEN,
                        "proxy": {"scheme": "socks5", "host": "h", "port": 1080,
                                  "username": "u", "password": "seg"}}).json()["account"]
    assert acc["proxy"]["hasPassword"] is True and "seg" not in json.dumps(acc)
    i = acc["numericId"]
    r = client.patch(f"/api/accounts/{i}", headers=H,
                     json={"proxy": {"scheme": "socks5", "host": "novo", "port": 1081, "username": "u"}})
    assert r.status_code == 200
    row = client.store.get_account(i)
    assert row["proxy"]["host"] == "novo" and row["proxy"]["password"] == "seg"  # senha mantida
    client.patch(f"/api/accounts/{i}", headers=H, json={"proxy": None})
    assert client.store.get_account(i)["proxy"] is None
    r = client.patch(f"/api/accounts/{i}", headers=H, json={"proxy": {"scheme": "ftp", "host": "h", "port": 1}})
    assert r.status_code == 400
    assert client.patch("/api/accounts/999", headers=H, json={"nick": "x"}).status_code == 404


def test_toggle_restart_delete(client):
    i = post(client, {"text": GOOD_JSON}).json()["account"]["numericId"]
    r = client.patch(f"/api/accounts/{i}", headers=H, json={"enabled": False})
    assert r.json()["account"]["enabled"] is False and r.json()["account"]["state"] == "STOPPED"
    assert client.post(f"/api/accounts/{i}/restart", headers=H).status_code == 200
    assert client.delete(f"/api/accounts/{i}", headers=H).status_code == 200
    assert client.delete(f"/api/accounts/{i}", headers=H).status_code == 404


def test_settings_validation_and_secret_masking(client):
    hook = "https://discord.com/api/webhooks/123456/abcDEF-_ghi"
    assert client.put("/api/settings", headers=H, json={"discord_webhook": "http://evil.example/x"}).status_code == 400
    assert client.put("/api/settings", headers=H, json={"ws_url": "http://x"}).status_code == 400
    assert client.put("/api/settings", headers=H, json={"report_tz": "Marte/Olimpo"}).status_code == 400
    assert client.put("/api/settings", headers=H, json={"report_hour": 24}).status_code == 422
    r = client.put("/api/settings", headers=H, json={"discord_webhook": hook, "report_hour": 5,
                                                      "public_url": "https://x.example/"})
    j = r.json()
    assert r.status_code == 200 and j["hasWebhook"] is True and hook not in r.text
    assert j["public_url"] == "https://x.example" and j["report_hour"] == 5
    client.put("/api/settings", headers=H, json={"report_hour": 6})  # sem o campo: mantém o webhook
    assert client.get("/api/settings", headers=H).json()["hasWebhook"] is True
    client.put("/api/settings", headers=H, json={"discord_webhook": ""})  # vazio: limpa
    assert client.get("/api/settings", headers=H).json()["hasWebhook"] is False


def test_alert_settings_roundtrip(client):
    r = client.get("/api/settings", headers=H).json()
    assert r["alert_sell"] is True and r["alert_sold"] is True and r["alert_sell_pct"] == 30
    r = client.put("/api/settings", headers=H, json={"alert_sell": False, "alert_sell_pct": 50}).json()
    assert r["alert_sell"] is False and r["alert_sell_pct"] == 50
    assert client.put("/api/settings", headers=H, json={"alert_sell_pct": 1}).status_code == 422


# ----------------------------------------------------------------- login pela janela do jogo
@pytest.fixture
def local(monkeypatch):
    monkeypatch.setattr(admin_api, "LOOPBACK_CLIENTS", ("testclient",))
    monkeypatch.setattr(admin_api.login_window, "available", lambda: True)
    monkeypatch.setattr(admin_api.browser_choice, "executable", lambda store: None)     # nunca abre um navegador de verdade


def test_login_window_only_for_local_clients(client):
    assert client.get("/api/login-window", headers=H).json() == {"available": False}   # "testclient" não é loopback
    assert client.post("/api/login-window", headers=H).status_code == 400


def test_login_window_flow_keeps_token_server_side(client, local, monkeypatch):
    async def fake_run(timeout=300.0, center=None):
        return {"nick": "Ash", "token": TOKEN, "dispositivo": "dev-12345678"}

    monkeypatch.setattr(admin_api.login_window, "run", fake_run)
    assert client.get("/api/login-window", headers=H).json() == {"available": True}
    r = client.post("/api/login-window", headers=H)
    assert r.status_code == 200 and r.json()["nick"] == "Ash"
    assert TOKEN not in r.text                                   # o token nunca volta ao painel
    login_id = r.json()["loginId"]
    ok = client.post("/api/accounts/import", json={"login_id": login_id}, headers=H).json()
    assert ok["ok"] and ok["account"]["nick"] == "ASH"
    again = client.post("/api/accounts/import", json={"login_id": login_id}, headers=H)
    assert again.status_code == 400                              # o código vale uma vez só


def test_login_window_failures_and_unknown_id(client, local, monkeypatch):
    async def closed(timeout=300.0, center=None):
        raise admin_api.login_window.LoginError("closed")

    monkeypatch.setattr(admin_api.login_window, "run", closed)
    r = client.post("/api/login-window", headers=H)
    assert r.status_code == 409 and "fechada" in r.json()["error"]
    bad = client.post("/api/accounts/import", json={"login_id": "nao-existe"}, headers=H)
    assert bad.status_code == 400 and "expirou" in bad.json()["error"]


def test_the_panel_can_see_and_finish_the_login_window(client, local, monkeypatch):
    control = admin_api.login_window.CONTROL
    monkeypatch.setattr(control, "open", False)
    monkeypatch.setattr(control, "found", None)
    monkeypatch.setattr(control, "finish", False)
    assert client.get("/api/login-window/state", headers=H).json() == {"open": False, "nick": None}
    assert client.post("/api/login-window/finish", headers=H).status_code == 409      # não há janela
    control.open = True
    r = client.post("/api/login-window/finish", headers=H)
    assert r.status_code == 409 and "entre na conta" in r.json()["error"] and control.finish is False
    control.found = {"nick": "Ash", "token": TOKEN, "dispositivo": "dev-12345678"}
    state = client.get("/api/login-window/state", headers=H)
    assert state.json() == {"open": True, "nick": "Ash"} and TOKEN not in state.text
    assert client.post("/api/login-window/finish", headers=H).json() == {"ok": True} and control.finish is True
    assert client.post("/api/login-window/finish").status_code == 401


def test_logging_into_a_saved_account_updates_its_session(client, local, monkeypatch):
    tokens = iter([TOKEN, TOKEN[:-1] + ("0" if TOKEN[-1] != "0" else "1")])

    async def fake_run(timeout=300.0, center=None):
        return {"nick": "Ash", "token": next(tokens), "dispositivo": "dev-12345678"}

    monkeypatch.setattr(admin_api.login_window, "run", fake_run)
    first = client.post("/api/login-window", headers=H).json()["loginId"]
    acc = client.post("/api/accounts/import", json={"login_id": first}, headers=H).json()["account"]
    second = client.post("/api/login-window", headers=H).json()["loginId"]
    r = client.post("/api/accounts/import", json={"login_id": second}, headers=H).json()
    assert r["ok"] and r["updated"] is True and r["account"]["numericId"] == acc["numericId"]
    assert r["account"]["tokenHint"] != acc["tokenHint"]


def test_parse_session_reads_game_storage():
    from login_window import parse_session
    raw = json.dumps({"s": json.dumps({"nick": "Ash", "token": TOKEN}), "d": "dev-12345678"})
    assert parse_session(raw) == {"nick": "Ash", "token": TOKEN, "dispositivo": "dev-12345678"}
    assert parse_session(json.dumps({"s": None, "d": None})) is None          # ainda sem login
    assert parse_session("lixo") is None


def test_login_window_opens_centered_over_the_panel(client, local, monkeypatch):
    seen = {}

    async def fake_run(timeout=300.0, center=None):
        seen["center"] = center
        return {"nick": "Ash", "token": TOKEN, "dispositivo": "dev-12345678"}

    monkeypatch.setattr(admin_api.login_window, "run", fake_run)
    client.post("/api/login-window", json={"cx": 960, "cy": 540, "dpr": 1.25}, headers=H)
    assert seen["center"] == (960, 540, 1.25)
    client.post("/api/login-window", headers=H)                # sem posição: abre onde o sistema quiser
    assert seen["center"] is None


def test_centered_origin_accounts_for_screen_scaling():
    from login_window import WIN_H, WIN_W, centered_origin
    assert centered_origin(1000, 600, 1) == (1000 - WIN_W // 2, 600 - WIN_H // 2)
    assert centered_origin(1000, 600, 1.5) == (round((1000 - WIN_W / 2) * 1.5), round((600 - WIN_H / 2) * 1.5))
    assert centered_origin(100, 100, 1) == (0, 0)              # nunca fora da tela
    assert centered_origin(1000, 600, 99) == centered_origin(1000, 600, 1)   # escala absurda é ignorada


def test_patch_rejects_max_stock_below_min_and_saves_valid(client):
    acc = post(client, {"nick": "Ash", "token": TOKEN}).json()["account"]
    i = acc["numericId"]
    bad = client.patch(f"/api/accounts/{i}", headers=H,
                       json={"options": {"ball_restock_threshold": 50, "ball_restock_max": 20}})
    assert bad.status_code == 400 and "máximo" in bad.json()["error"]
    ok = client.patch(f"/api/accounts/{i}", headers=H,
                      json={"options": {"ball_restock_threshold": 20, "ball_restock_max": 100}})
    assert ok.status_code == 200
    assert client.store.get_account(i)["options"]["ball_restock_max"] == 100


def test_open_game_launches_window_with_the_account_session(client, monkeypatch):
    import game_window
    calls = []
    monkeypatch.setattr(game_window, "launch", lambda nick, token, dev: calls.append((nick, token, dev)))
    monkeypatch.setattr(admin_api.browser_choice, "executable", lambda store: None)      # janela do próprio app
    monkeypatch.setattr(admin_api, "LOOPBACK_CLIENTS", ("testclient",))
    i = post(client, {"text": GOOD_JSON}).json()["account"]["numericId"]
    r = client.post(f"/api/accounts/{i}/open-game", headers=H)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert calls == [("ASH", TOKEN, "dev-12345678")]   # nick como o jogo o devolveu
    assert TOKEN not in r.text


def test_open_game_refuses_remote_clients_and_unknown_accounts(client, monkeypatch):
    import game_window
    calls = []
    monkeypatch.setattr(game_window, "launch", lambda *a: calls.append(a))
    i = post(client, {"text": GOOD_JSON}).json()["account"]["numericId"]
    assert client.post(f"/api/accounts/{i}/open-game", headers=H).status_code == 400   # não é local
    monkeypatch.setattr(admin_api, "LOOPBACK_CLIENTS", ("testclient",))
    assert client.post("/api/accounts/9999/open-game", headers=H).status_code == 404
    assert calls == []


def test_open_game_uses_the_chosen_browser(client, monkeypatch):
    import game_window
    calls = []
    monkeypatch.setattr(game_window, "launch", lambda *a: calls.append(a))
    monkeypatch.setattr(admin_api.browser_choice, "executable", lambda store: r"C:\Brave\brave.exe")
    monkeypatch.setattr(admin_api.login_window, "available", lambda: False)   # nem precisa do WebView2
    monkeypatch.setattr(admin_api, "LOOPBACK_CLIENTS", ("testclient",))
    i = post(client, {"text": GOOD_JSON}).json()["account"]["numericId"]
    assert client.post(f"/api/accounts/{i}/open-game", headers=H).status_code == 200
    assert calls == [("ASH", TOKEN, "dev-12345678", r"C:\Brave\brave.exe")]


def test_browser_setting_is_saved_and_bad_paths_are_refused(client, monkeypatch):
    monkeypatch.setattr(admin_api, "LOOPBACK_CLIENTS", ("testclient",))
    assert client.get("/api/browser", headers=H).json()["kind"] == "brave"
    r = client.put("/api/browser", headers=H, json={"kind": "embedded"})
    assert r.status_code == 200 and r.json()["kind"] == "embedded"
    assert client.get("/api/browser", headers=H).json()["kind"] == "embedded"
    bad = client.put("/api/browser", headers=H, json={"kind": "custom", "custom": r"C:\nao\existe.exe"})
    assert bad.status_code == 400 and bad.json()["error"]


def test_only_this_computer_can_change_which_program_is_opened(client):
    """O caminho escolhido é um programa que o bot executa: não pode ser trocado de fora."""
    r = client.put("/api/browser", headers=H, json={"kind": "embedded"})
    assert r.status_code == 400


class _HeldConn:
    """A conta como o bot a vê enquanto a janela do navegador está com ela."""
    def __init__(self):
        self.on_browser, self.released = True, 0

    def release_browser(self):
        self.on_browser, self.released = False, self.released + 1


def _game_window_spies(monkeypatch, was_open: bool):
    import game_window
    closed, restarted = [], []

    async def fake_restart(self, acc_id):
        restarted.append(acc_id)
        return True

    monkeypatch.setattr(game_window, "close", lambda acc_id: closed.append(acc_id) or was_open)
    monkeypatch.setattr(AccountManager, "restart", fake_restart)
    return closed, restarted


def test_close_game_closes_the_window_and_brings_the_account_back(client, local, monkeypatch):
    i = post(client, {"text": GOOD_JSON}).json()["account"]["numericId"]
    closed, restarted = _game_window_spies(monkeypatch, was_open=True)
    held = _HeldConn()
    monkeypatch.setattr(AccountManager, "get", lambda self, acc_id: held)
    r = client.post(f"/api/accounts/{i}/close-game", headers=H)
    assert r.status_code == 200 and r.json() == {"ok": True, "closed": True}
    assert closed == [i] and held.released == 1 and restarted == []     # volta na hora, sem derrubar a conta


def test_open_game_makes_the_bot_wait_for_the_window(client, local, monkeypatch):
    import game_window
    i = post(client, {"text": GOOD_JSON}).json()["account"]["numericId"]
    calls = []

    class Conn:
        def hold_for_browser(self):
            calls.append("hold")

    monkeypatch.setattr(AccountManager, "get", lambda self, acc_id: Conn())
    monkeypatch.setattr(game_window, "is_open", lambda acc_id: False)
    monkeypatch.setattr(game_window, "launch", lambda *a, **k: calls.append("launch") or object())
    monkeypatch.setattr(game_window, "track", lambda *a, **k: None)
    monkeypatch.setattr("browser_choice.executable", lambda store: "C:/b.exe")
    assert client.post(f"/api/accounts/{i}/open-game", headers=H).status_code == 200
    assert calls == ["hold", "launch"]                      # o bot espera ANTES de a janela tomar a conta


def test_close_game_with_no_window_leaves_the_account_alone(client, local, monkeypatch):
    i = post(client, {"text": GOOD_JSON}).json()["account"]["numericId"]
    closed, restarted = _game_window_spies(monkeypatch, was_open=False)
    assert client.post(f"/api/accounts/{i}/close-game", headers=H).json() == {"ok": True, "closed": False}
    assert restarted == []


def test_close_game_refuses_remote_clients(client, monkeypatch):
    i = post(client, {"text": GOOD_JSON}).json()["account"]["numericId"]
    closed, _ = _game_window_spies(monkeypatch, was_open=True)
    assert client.post(f"/api/accounts/{i}/close-game", headers=H).status_code == 400
    assert closed == []


def test_login_opens_in_the_chosen_browser_when_there_is_one(client, local, monkeypatch):
    seen = {}

    async def fake_run(timeout=300.0, center=None, browser=None):
        seen["browser"] = browser
        return {"nick": "Ash", "token": TOKEN, "dispositivo": "dev-12345678"}

    monkeypatch.setattr(admin_api.login_window, "run", fake_run)
    monkeypatch.setattr(admin_api.login_window, "available", lambda: False)
    monkeypatch.setattr(admin_api.browser_choice, "executable", lambda store: r"C:\Brave\brave.exe")
    assert client.get("/api/login-window", headers=H).json() == {"available": True}
    assert client.post("/api/login-window", headers=H).status_code == 200
    assert seen["browser"] == r"C:\Brave\brave.exe"


def test_the_dashboard_layout_is_kept_in_the_database(client):
    assert client.get("/api/dashboard/layout", headers=H).json() == {"order": [], "breaks": []}
    body = {"order": ["acc2", "acc1", "acc1", 5], "breaks": ["acc1"], "lixo": 1}
    assert client.put("/api/dashboard/layout", json=body, headers=H).status_code == 200
    assert client.get("/api/dashboard/layout", headers=H).json() == {"order": ["acc2", "acc1"], "breaks": ["acc1"]}
    assert client.put("/api/dashboard/layout", json=body).status_code == 401
