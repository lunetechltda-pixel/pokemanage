"""Abre o jogo no navegador escolhido (Brave, Chrome, Edge...), já logado numa conta.

Roda dentro do processo filho de game_window. O navegador sobe como uma janela normal (abas e barra de endereço,
para conferir o IP de saída) com um perfil separado para cada conta, que não toca no seu perfil do dia a dia nem
mistura contas, e com uma porta de controle local, por onde a sessão é gravada.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
from urllib.parse import urlsplit

import websockets

import game_window

POLL_S = 0.5


def launch_args(exe: str, profile: str, url: str = "about:blank") -> list[str]:
    """A porta de controle (`--remote-debugging-port`) faz o Chromium se declarar automatizado (`navigator.webdriver`
    = true) e o Cloudflare Turnstile do login reprova por isso. Quem entra e resolve a verificação é uma pessoa; o
    app só lê a sessão depois. `AutomationControlled` desligado deixa o navegador se apresentar como é de fato."""
    return [exe, f"--user-data-dir={profile}", "--remote-debugging-port=0", "--no-first-run",
            "--no-default-browser-check", "--disable-sync", "--hide-crash-restore-bubble",
            "--disable-blink-features=AutomationControlled", "--window-size=1100,860", url]


def profile_dir(nick: str, base: str) -> str:
    """A pasta do perfil de navegador de uma conta, dentro da pasta de dados do app."""
    key = nick.strip().lower()
    safe = re.sub(r"[^a-z0-9_-]", "_", key)[:32] or "conta"
    return os.path.join(base, "browser-profiles", f"{safe}-{hashlib.sha1(key.encode()).hexdigest()[:6]}")


def guarded_script(session: dict, url: str = game_window.GAME_URL) -> str:
    """O JS que grava a sessão, valendo só no site do jogo."""
    parts = urlsplit(url)
    origin = json.dumps(f"{parts.scheme}://{parts.netloc}")
    return f"if (location.origin === {origin}) {{ {game_window.inject_js(session)} }}"


def _get_json(port: int, path: str):
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))    # nunca passa por proxy
    with direct.open(f"http://127.0.0.1:{port}{path}", timeout=3) as r:
        return json.load(r)


def _wait_for_page(profile: str, browser: subprocess.Popen, timeout: float = 30.0) -> tuple[int, str]:
    """(porta de controle, endereço da aba) assim que o navegador estiver pronto."""
    port_file = os.path.join(profile, "DevToolsActivePort")
    end = time.time() + timeout
    while time.time() < end and browser.poll() is None:
        try:
            with open(port_file, encoding="utf-8") as f:
                port = int(f.readline().strip())
            pages = [t for t in _get_json(port, "/json/list") if t.get("type") == "page"]
            if pages:
                blank = next((t for t in pages if t.get("url") == "about:blank"), pages[0])
                return port, blank["webSocketDebuggerUrl"]
        except (OSError, ValueError):
            pass                                    # ainda subindo
        time.sleep(0.2)
    raise RuntimeError("o navegador não respondeu")


async def _sign_in(ws_url: str, session: dict, url: str) -> None:
    """Leva a aba ao jogo com a sessão gravada e só volta quando a página carregou.

    O navegador ainda pode estar abrindo a página inicial dele ("Nova guia"): o aviso de "carregou" seria
    o dela, e ela pode atropelar a navegação. Por isso a conferência é pelo endereço da aba.
    """
    parts = urlsplit(url)
    origin = json.dumps(f"{parts.scheme}://{parts.netloc}")
    where = (f"document.readyState !== 'complete' ? 'loading' : "
             f"location.origin === {origin} ? 'ready' : 'elsewhere'")
    async with websockets.connect(ws_url, proxy=None, max_size=None) as ws:
        last_id = 0

        async def call(method: str, params: dict | None = None) -> dict:
            nonlocal last_id
            last_id += 1
            await ws.send(json.dumps({"id": last_id, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(await ws.recv())
                if msg.get("id") == last_id:
                    return msg.get("result") or {}

        async def state() -> str:
            r = await call("Runtime.evaluate", {"expression": where, "returnByValue": True})
            return (r.get("result") or {}).get("value") or "loading"

        async def go() -> None:
            await call("Page.enable")
            await call("Page.addScriptToEvaluateOnNewDocument", {"source": guarded_script(session, url)})
            for _ in range(20):                     # deixa a página inicial terminar
                if await state() != "loading":
                    break
                await asyncio.sleep(POLL_S)
            await call("Page.navigate", {"url": url})
            elsewhere = 0
            while True:
                await asyncio.sleep(POLL_S)
                now = await state()
                if now == "ready":
                    return
                elsewhere = elsewhere + 1 if now == "elsewhere" else 0
                if elsewhere >= 20:                 # outra página tomou o lugar: manda de novo
                    await call("Page.navigate", {"url": url})
                    elsewhere = 0

        await asyncio.wait_for(go(), 60)            # o script precisa seguir ativo até a página carregar


async def evaluate(ws_url: str, expression: str):
    """O valor de uma expressão numa aba."""
    async with websockets.connect(ws_url, proxy=None, max_size=None) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                                  "params": {"expression": expression, "returnByValue": True}}))
        while True:
            msg = json.loads(await asyncio.wait_for(ws.recv(), 5))
            if msg.get("id") == 1:
                return ((msg.get("result") or {}).get("result") or {}).get("value")


async def _ask_to_close(port: int) -> None:
    info = _get_json(port, "/json/version")
    async with websockets.connect(info["webSocketDebuggerUrl"], proxy=None) as ws:
        await ws.send(json.dumps({"id": 1, "method": "Browser.close"}))
        await asyncio.wait_for(ws.recv(), 2)


def _shut(browser: subprocess.Popen, port: int | None) -> None:
    if browser.poll() is not None:
        return
    if port is not None:
        try:
            asyncio.run(_ask_to_close(port))
        except Exception:  # noqa: BLE001 - se não atender, é encerrado abaixo
            pass
    try:
        browser.wait(3)
    except subprocess.TimeoutExpired:
        game_window._kill_tree(browser)


def _remove(profile: str) -> None:
    for _ in range(10):                             # os processos do navegador soltam os arquivos aos poucos
        shutil.rmtree(profile, ignore_errors=True)
        if not os.path.exists(profile):
            return
        time.sleep(0.2)


def run(exe: str, session: dict, close_flag: str = "", url: str = game_window.GAME_URL,
        extra_args: tuple = (), on_ready=None, profile: str = "") -> bool:
    """Abre o navegador logado e fica até a janela ser fechada (por você ou pelo painel).
    False se não deu para abrir: quem chamou usa a janela do próprio app. Sem `profile`, o perfil é temporário."""
    keep = bool(profile)
    if keep:
        os.makedirs(profile, exist_ok=True)
        # A porta de controle da vez passada não vale; e abas reabertas entrariam no jogo uma segunda vez.
        shutil.rmtree(os.path.join(profile, "Default", "Sessions"), ignore_errors=True)
        try:
            os.remove(os.path.join(profile, "DevToolsActivePort"))
        except OSError:
            pass
    else:
        profile = tempfile.mkdtemp(prefix="pokeidle-browser-")
    browser, port = None, None
    try:
        try:
            browser = subprocess.Popen([*launch_args(exe, profile), *extra_args],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            port, page = _wait_for_page(profile, browser)
            asyncio.run(_sign_in(page, session, url))
        except Exception as e:  # noqa: BLE001
            print(f"Não foi possível abrir {exe}: {type(e).__name__}: {e}")
            return False
        if on_ready:
            on_ready(port)
        gone = 0
        while browser.poll() is None and not (close_flag and os.path.exists(close_flag)) and gone < 4:
            try:
                pages = [t for t in _get_json(port, "/json/list") if t.get("type") == "page"]
                gone = 0 if pages else gone + 1
            except (OSError, ValueError):
                gone += 1
            time.sleep(0.5)
        return True
    finally:
        if browser is not None:
            _shut(browser, port)
        if not keep:
            _remove(profile)
