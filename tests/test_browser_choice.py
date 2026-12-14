"""Escolha do navegador que o botão "Abrir Navegador" usa (Brave por padrão)."""
import ntpath

import pytest

import browser_choice
import browser_session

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
    assert list(options) == ["brave", "chrome", "edge", "custom", "embedded"]
    assert options["brave"]["found"] and options["brave"]["path"] == BRAVE
    assert not options["chrome"]["found"]
    assert options["embedded"]["found"]


def test_browser_starts_with_its_own_temporary_profile():
    args = browser_session.launch_args(BRAVE, r"C:\tmp\perfil")
    assert args[0] == BRAVE
    assert r"--user-data-dir=C:\tmp\perfil" in args
    assert "--remote-debugging-port=0" in args
    assert any(a.startswith("--app=") for a in args)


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
