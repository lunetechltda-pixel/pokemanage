"""Escolha do navegador que o botão "Abrir Navegador" usa (Brave por padrão)."""
import asyncio
import json
import ntpath

import pytest

import browser_choice
import browser_session
import login_window

ENV = {"ProgramFiles": r"C:\Program Files", "ProgramFiles(x86)": r"C:\Program Files (x86)",
       "LOCALAPPDATA": r"C:\Users\ash\AppData\Local"}
BRAVE = r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
BRAVE_USER = r"C:\Users\ash\AppData\Local\BraveSoftware\Brave-Browser\Application\brave.exe"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


class FakeStore:
    def __init__(self):
        self.data = {}

    def get_setting(self, key):
        return self.data.get(key, "")

    def set_setting(self, key, value):
        self.data[key] = value


def installed(*paths):
    known = {ntpath.normcase(p) for p in paths}
    return lambda p: ntpath.normcase(p) in known


def test_finds_brave_in_program_files_and_in_the_user_folder():
    assert browser_choice.find("brave", ENV, installed(BRAVE)) == BRAVE
    assert browser_choice.find("brave", ENV, installed(BRAVE_USER)) == BRAVE_USER
    assert browser_choice.find("brave", ENV, installed()) is None


def test_brave_is_the_default_choice():
    store = FakeStore()
    assert browser_choice.load(store) == {"kind": "brave", "custom": ""}
    assert browser_choice.executable(store, ENV, installed(BRAVE, CHROME)) == BRAVE


def test_another_installed_browser_can_be_chosen():
    store = FakeStore()
    browser_choice.save(store, "chrome", "", installed(CHROME))
    assert browser_choice.executable(store, ENV, installed(BRAVE, CHROME)) == CHROME


def test_a_browser_that_is_not_installed_falls_back_to_the_app_window():
    store = FakeStore()
    assert browser_choice.executable(store, ENV, installed()) is None
    status = browser_choice.status(store, ENV, installed())
    assert status["using"] == "embedded" and status["kind"] == "brave"


def test_choosing_the_app_window_uses_no_external_program():
    store = FakeStore()
    browser_choice.save(store, "embedded", "", installed())
    assert browser_choice.executable(store, ENV, installed(BRAVE)) is None


def test_custom_path_must_be_an_existing_exe():
    store = FakeStore()
    mine = r"D:\Navegadores\vivaldi.exe"
    with pytest.raises(ValueError):
        browser_choice.save(store, "custom", r"D:\Navegadores\leia-me.txt", installed(r"D:\Navegadores\leia-me.txt"))
    with pytest.raises(ValueError):
        browser_choice.save(store, "custom", mine, installed())
    browser_choice.save(store, "custom", f'"{mine}"', installed(mine))     # colado com aspas do Explorer
    assert browser_choice.executable(store, ENV, installed(mine)) == mine


def test_unknown_choice_is_refused():
    with pytest.raises(ValueError):
        browser_choice.save(FakeStore(), "netscape", "", installed())


def test_status_lists_every_option_with_what_was_found():
    options = {o["id"]: o for o in browser_choice.status(FakeStore(), ENV, installed(BRAVE))["options"]}
    assert list(options) == ["brave", "chromium", "chrome", "edge", "custom", "embedded"]
    assert options["brave"]["found"] and options["brave"]["path"] == BRAVE
    assert not options["chrome"]["found"]
    assert options["embedded"]["found"]


def test_browser_starts_as_a_normal_window_with_an_isolated_profile():
    args = browser_session.launch_args(BRAVE, r"C:\tmp\perfil")
    assert args[0] == BRAVE
    assert r"--user-data-dir=C:\tmp\perfil" in args
    assert "--remote-debugging-port=0" in args
    assert not any(a.startswith("--app=") for a in args)      # com abas e barra de endereço, para conferir o IP
    assert args[-1] == "about:blank"


def test_session_is_only_written_on_the_game_site():
    js = browser_session.guarded_script({"nick": "Ash", "token": "tok-123", "dispositivo": "d"},
                                        "https://pokeidle.io/app")
    assert js.startswith('if (location.origin === "https://pokeidle.io")')
    assert "tok-123" in js


def test_waits_for_the_game_page_even_if_the_startup_tab_gets_in_the_way(monkeypatch):
    """O navegador ainda está abrindo a "Nova guia": o aviso de "carregou" pode ser o dela, e ela pode
    atropelar a primeira navegação. Só vale terminar com a página do jogo carregada."""
    import asyncio
    import json

    from websockets.asyncio.server import serve

    monkeypatch.setattr(browser_session, "POLL_S", 0.01, raising=False)
    tab = {"url": "chrome://newtab/", "navigations": 0}

    async def browser(ws):
        async for raw in ws:
            msg = json.loads(raw)
            result = {}
            if msg["method"] == "Page.navigate":
                tab["navigations"] += 1
                if tab["navigations"] > 1:
                    tab["url"] = msg["params"]["url"]
            if msg["method"] == "Runtime.evaluate":
                result = {"result": {"value": "ready" if tab["url"].startswith("https://pokeidle.io") else "elsewhere"}}
            await ws.send(json.dumps({"id": msg["id"], "result": result}))
            if msg["method"] == "Page.navigate":
                await ws.send(json.dumps({"method": "Page.loadEventFired", "params": {}}))

    async def scenario():
        async with serve(browser, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            await asyncio.wait_for(browser_session._sign_in(
                f"ws://127.0.0.1:{port}", {"nick": "Ash", "token": "t", "dispositivo": ""},
                "https://pokeidle.io/app"), 20)

    asyncio.run(scenario())
    assert tab["url"] == "https://pokeidle.io/app"


CHROMIUM = r"C:\Users\ash\AppData\Local\Chromium\Application\chrome.exe"


def test_without_brave_it_falls_back_to_chromium_then_chrome():
    store = FakeStore()
    assert browser_choice.executable(store, ENV, installed(CHROMIUM, CHROME)) == CHROMIUM
    assert browser_choice.executable(store, ENV, installed(CHROME)) == CHROME
    assert browser_choice.status(store, ENV, installed(CHROME))["using"] == "chrome"


def test_each_account_has_its_own_profile_folder(tmp_path):
    a, b = browser_session.profile_dir("Ash", str(tmp_path)), browser_session.profile_dir("Gary", str(tmp_path))
    assert a != b and a.startswith(str(tmp_path)) and a == browser_session.profile_dir("ash", str(tmp_path))
    assert ".." not in browser_session.profile_dir("../../x", str(tmp_path))[len(str(tmp_path)):]


def _fake_browser(monkeypatch, pages, alive=lambda: None):
    class Proc:
        def poll(self):
            return alive()

    seen = {}

    def popen(args, **kw):
        seen["args"] = args
        return Proc()

    monkeypatch.setattr(login_window, "POLL_S", 0.01)
    monkeypatch.setattr(browser_session.subprocess, "Popen", popen)
    monkeypatch.setattr(browser_session, "_wait_for_page", lambda profile, browser: (1, "ws://x"))
    monkeypatch.setattr(browser_session, "_get_json", lambda port, path: pages)
    monkeypatch.setattr(browser_session, "_shut", lambda browser, port: seen.update(shut=True))
    return seen


GAME_PAGE = [{"type": "page", "url": "https://pokeidle.io/app", "webSocketDebuggerUrl": "ws://jogo"}]
ASH = {"nick": "Ash", "token": "tok-1", "dispositivo": "dev"}


def _storage(token):
    """O que READ_JS devolve: com `token` None a pessoa está deslogada."""
    sess = None if token is None else json.dumps({"nick": "Ash", "token": token})
    return json.dumps({"s": sess, "d": "dev"})


def _scripted_login(monkeypatch, tokens, *, pages=GAME_PAGE, close_after=True, finish_at=None):
    """Navegador falso: cada leitura devolve o próximo item de `tokens` (o último se repete). Com `close_after`, a
    pessoa fecha a janela quando a lista acaba; `finish_at` = leitura em que ela clica em "Concluir"."""
    reads = []
    seen = _fake_browser(monkeypatch, pages, alive=lambda: 0 if close_after and len(reads) >= len(tokens) else None)

    async def evaluate(ws_url, expression):
        reads.append(ws_url)
        if finish_at == len(reads):
            login_window.CONTROL.finish = True
        return _storage(tokens[min(len(reads), len(tokens)) - 1])

    monkeypatch.setattr(browser_session, "evaluate", evaluate)
    return seen, reads


def test_login_in_the_browser_reads_the_session_only_from_the_game_tab(monkeypatch):
    pages = [{"type": "page", "url": "https://api.ipify.org/", "webSocketDebuggerUrl": "ws://ip"}, *GAME_PAGE]
    seen, reads = _scripted_login(monkeypatch, ["tok-1"], pages=pages)
    found = asyncio.run(login_window.run(browser=BRAVE, proxy_port=5555, timeout=5))
    assert found == ASH and set(reads) == {"ws://jogo"}
    assert "--proxy-server=http://127.0.0.1:5555" in seen["args"] and "https://pokeidle.io/app" in seen["args"]
    assert seen["shut"] and not any("u:p@" in a for a in seen["args"])


def test_the_browser_stays_open_after_the_login_and_the_latest_session_wins(monkeypatch):
    # a pessoa ainda aceita os termos e mexe no jogo; o token troca no caminho
    seen, reads = _scripted_login(monkeypatch, [None, "tok-0", "tok-0", "tok-0", "tok-1"])
    found = asyncio.run(login_window.run(browser=BRAVE, timeout=5))
    assert found == ASH and len(reads) == 5


def test_finish_closes_the_browser_with_the_session(monkeypatch):
    seen, reads = _scripted_login(monkeypatch, ["tok-1"], close_after=False, finish_at=3)
    found = asyncio.run(login_window.run(browser=BRAVE, timeout=5))
    assert found == ASH and seen["shut"] and len(reads) <= 4
    assert login_window.CONTROL.open is False and login_window.CONTROL.found is None


def test_logging_out_inside_the_window_forgets_the_session(monkeypatch):
    _scripted_login(monkeypatch, ["tok-1"] + [None] * (login_window.LOGOUT_POLLS + 1))
    with pytest.raises(login_window.LoginError) as e:
        asyncio.run(login_window.run(browser=BRAVE, timeout=5))
    assert e.value.reason == "closed"


def test_a_timeout_with_the_window_open_still_delivers_the_session(monkeypatch):
    _scripted_login(monkeypatch, ["tok-1"], close_after=False)
    assert asyncio.run(login_window.run(browser=BRAVE, timeout=0.2)) == ASH


def test_closing_the_browser_before_logging_in_is_reported(monkeypatch):
    _fake_browser(monkeypatch, [], alive=lambda: 0)
    with pytest.raises(login_window.LoginError) as e:
        asyncio.run(login_window.run(browser=BRAVE, timeout=5))
    assert e.value.reason == "closed"


def test_a_session_open_elsewhere_is_reported_as_a_conflict():
    from websockets.asyncio.server import serve

    from config import AccountConfig
    from connection import probe_account

    async def game(ws):
        await ws.recv()
        await ws.close(4001)

    async def scenario():
        async with serve(game, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            acc = AccountConfig(index=0, nick="Ash", token="tok-12345678", device_id="dev-12345678", proxy=None)
            return await probe_account(acc, f"ws://127.0.0.1:{port}/")

    r = asyncio.run(scenario())
    assert not r["ok"] and r["kind"] == "conflict" and "outro lugar" in r["detail"]
