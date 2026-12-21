"""Janela de login do jogo: abre o pokeidle.io num navegador embutido e devolve o token.

Roda como PROCESSO À PARTE (`python login_window.py`, ou `PokeIdleManager.exe --login-window`
no executável). O painel dispara esse processo e o usuário entra na conta como faria no
navegador. A janela NÃO fecha sozinha: dá para aceitar os termos e mexer no jogo à vontade.
A sessão é relida o tempo todo e a última vale, quando a pessoa fecha a janela ou clica em
"Concluir" no painel. Saída: uma linha JSON {"nick": ..., "token": ..., "dispositivo": ...}.

Saída: 0 = sessão lida, 2 = janela fechada sem login, 3 = navegador embutido indisponível.
A janela é privada (sem cookies de antes), então cada login começa do zero e não mistura
contas.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import threading
import time

GAME_URL = "https://pokeidle.io/app"
WIN_W, WIN_H = 480, 760
POLL_S = 0.8
READ_JS = ("JSON.stringify({s: localStorage.getItem('sessao'),"
           " d: localStorage.getItem('id-dispositivo')})")

EXIT_OK, EXIT_CLOSED, EXIT_UNAVAILABLE = 0, 2, 3
LOGIN_OPEN_S = 30 * 60          # teto para uma janela esquecida aberta; a sessão já lida não se perde
LOGOUT_POLLS = 6                # leituras seguidas sem sessão que valem como "saiu da conta"


class LoginControl:
    """O que o painel vê e pede à janela de login aberta (só há uma por vez)."""

    def __init__(self) -> None:
        self.reset()

    def reset(self, open_: bool = False) -> None:
        self.open = open_
        self.found: dict | None = None     # a sessão lida por último (tem o token: fica só neste processo)
        self.finish = False                # a pessoa clicou em "Concluir"


CONTROL = LoginControl()


def available() -> bool:
    """O navegador embutido (pywebview) está instalado e há tela para abrir a janela?"""
    if importlib.util.find_spec("webview") is None:
        return False
    if sys.platform.startswith("linux"):
        import os
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return True


def parse_session(raw: str | None) -> dict | None:
    """Converte o que READ_JS devolveu em {nick, token, dispositivo}; None se ainda não logou."""
    try:
        data = json.loads(raw or "")
        sess = json.loads(data.get("s") or "null")
    except (ValueError, TypeError, AttributeError):
        return None
    if not isinstance(sess, dict):
        return None
    nick, token = str(sess.get("nick") or "").strip(), str(sess.get("token") or "").strip()
    if not nick or not token:
        return None
    return {"nick": nick, "token": token, "dispositivo": str(data.get("d") or "").strip()}


def logged_out(raw: str | None) -> bool:
    """A leitura deu certo e a página está sem sessão (diferente de "ainda carregando", que não diz nada)."""
    try:
        data = json.loads(raw or "")
    except (ValueError, TypeError):
        return False
    return isinstance(data, dict) and not data.get("s")


class SessionWatch:
    """Guarda a sessão mais nova e só a esquece se a pessoa sair da conta de verdade."""

    def __init__(self) -> None:
        self.found: dict | None = None
        self._out = 0

    def read(self, raw: str | None) -> None:
        found = parse_session(raw)
        if found:
            self.found, self._out = found, 0
        elif logged_out(raw):
            self._out += 1
            if self._out >= LOGOUT_POLLS:
                self.found = None


class LoginError(Exception):
    """Falha ao obter a sessão; `reason` é 'closed', 'timeout' ou 'unavailable'."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _command() -> list[str]:
    if getattr(sys, "frozen", False):              # executável: ele mesmo abre a janela
        return [sys.executable, "--login-window"]
    from pathlib import Path
    return [sys.executable, str(Path(__file__).resolve())]


def _out_arg(argv: list[str]) -> str | None:
    """Caminho do arquivo de saída (`--out`): o executável sem console não tem stdout confiável."""
    return argv[argv.index("--out") + 1] if "--out" in argv and argv.index("--out") + 1 < len(argv) else None


def centered_origin(cx: float, cy: float, dpr: float) -> tuple[int, int]:
    """Canto da janela de login para que ela fique centrada no ponto (cx, cy) do painel.
    cx/cy vêm do navegador em pixels CSS; a janela nativa usa pixels da tela (× dpr)."""
    dpr = dpr if 0.5 <= dpr <= 4 else 1.0
    return max(0, round((cx - WIN_W / 2) * dpr)), max(0, round((cy - WIN_H / 2) * dpr))


async def run_in_browser(exe: str, timeout: float, extra_args: tuple = ()) -> dict:
    """Login no navegador (Brave etc.): janela normal, com perfil novo que é apagado no fim. Lê a sessão da aba
    do jogo; as outras abas (conferir o IP, por exemplo) não são tocadas. A janela fica aberta até a pessoa fechar
    ou clicar em "Concluir": vale a última sessão lida."""
    import asyncio
    import subprocess
    import tempfile
    from urllib.parse import urlparse

    import browser_session

    host = urlparse(GAME_URL).netloc
    profile = tempfile.mkdtemp(prefix="pokeidle-login-")
    browser, port = None, None
    try:
        try:
            browser = subprocess.Popen([*browser_session.launch_args(exe, profile, GAME_URL), *extra_args],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            port, _ = await asyncio.to_thread(browser_session._wait_for_page, profile, browser)
        except (OSError, RuntimeError):
            raise LoginError("unavailable") from None
        clock = asyncio.get_running_loop()
        end, gone = clock.time() + timeout, 0
        watch, reason = SessionWatch(), "closed"
        while not (CONTROL.finish and watch.found):
            if browser.poll() is not None:
                break
            if clock.time() >= end:
                reason = "timeout"
                break
            try:
                targets = await asyncio.to_thread(browser_session._get_json, port, "/json/list")
            except (OSError, ValueError):
                targets = []
            pages = [t for t in targets if t.get("type") == "page"]
            gone = 0 if pages else gone + 1
            if gone >= 4:
                break
            for tab in pages:
                if urlparse(str(tab.get("url") or "")).netloc != host:
                    continue
                try:
                    watch.read(await browser_session.evaluate(tab["webSocketDebuggerUrl"], READ_JS))
                except Exception:  # noqa: BLE001 - a página ainda está carregando ou a aba fechou
                    continue
            CONTROL.found = watch.found
            await asyncio.sleep(POLL_S)
        if watch.found:
            return watch.found
        raise LoginError(reason)
    finally:
        if browser is not None:
            await asyncio.to_thread(browser_session._shut, browser, port)
        await asyncio.to_thread(browser_session._remove, profile)


def _read_result(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and found.get("nick") and found.get("token") else None


def _write_result(path: str, found: dict | None) -> None:
    """Grava (ou apaga, com None) a sessão para o processo do bot ler. A troca é atômica."""
    import os
    try:
        if found is None:
            os.remove(path)
            return
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(found, f)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


async def _run_embedded(timeout: float, center, proxy_port: int | None) -> dict:
    """A janela própria do app (sem navegador instalado): um processo filho que vai gravando a sessão num arquivo."""
    import asyncio
    import os
    import tempfile
    fd, out_path = tempfile.mkstemp(prefix="pokeidle-login-", suffix=".json")
    os.close(fd)
    proc = await asyncio.create_subprocess_exec(
        *_command(), "--out", out_path,
        *(["--at", *(f"{v:.2f}" for v in center)] if center else []),
        *(["--proxy-port", str(int(proxy_port))] if proxy_port else []), stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)

    async def stop() -> None:
        proc.kill()
        await proc.wait()

    try:
        clock = asyncio.get_running_loop()
        end = clock.time() + timeout
        while True:
            try:
                await asyncio.wait_for(proc.wait(), POLL_S)
                break
            except asyncio.TimeoutError:
                pass
            CONTROL.found = _read_result(out_path)
            if CONTROL.finish and CONTROL.found:
                await stop()
                return CONTROL.found
            if clock.time() >= end:
                await stop()
                found = _read_result(out_path)
                if found:
                    return found
                raise LoginError("timeout")
        found = _read_result(out_path)
        if found:
            return found
        raise LoginError("unavailable" if proc.returncode == EXIT_UNAVAILABLE else "closed")
    except asyncio.CancelledError:
        proc.kill()
        raise
    finally:                                         # o arquivo tem o token: nunca fica no disco
        for path in (out_path, out_path + ".tmp"):
            try:
                os.remove(path)
            except OSError:
                pass


async def run(timeout: float = LOGIN_OPEN_S, center: tuple[float, float, float] | None = None,
              proxy_port: int | None = None, browser: str | None = None) -> dict:
    """Abre a janela de login e devolve {nick, token, dispositivo}. Levanta LoginError.
    `center` = (cx, cy, dpr): ponto do painel sobre o qual a janela abre centralizada."""
    CONTROL.reset(open_=True)
    try:
        if browser:
            import browser_proxy
            return await run_in_browser(browser, timeout, browser_proxy.chromium_args(proxy_port) if proxy_port else ())
        if not available() or (proxy_port and sys.platform != "win32"):   # só o WebView2 aceita o proxy
            raise LoginError("unavailable")
        return await _run_embedded(timeout, center, proxy_port)
    finally:
        CONTROL.reset()


def main() -> int:
    try:
        import webview
    except ImportError:
        print("pywebview não instalado", file=sys.stderr)
        return EXIT_UNAVAILABLE

    result: dict = {}
    pos: dict = {}
    argv = sys.argv[1:]
    if "--at" in argv:
        try:
            cx, cy, dpr = (float(v) for v in argv[argv.index("--at") + 1:argv.index("--at") + 4])
            pos["x"], pos["y"] = centered_origin(cx, cy, dpr)
        except (ValueError, IndexError):
            pos = {}
    if "--proxy-port" in argv:            # o relé fica no processo do bot: aqui só o endereço local dele
        import os
        import browser_proxy
        port = int(argv[argv.index("--proxy-port") + 1])
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(browser_proxy.chromium_args(port))
    window = webview.create_window("Entrar no PokeIdle", GAME_URL, width=WIN_W, height=WIN_H,
                                   min_size=(360, 560), **pos)   # não fica presa na frente: o painel tem o "Concluir"
    out = _out_arg(argv)

    def watch() -> None:
        session = SessionWatch()
        while True:                     # a janela fica aberta; quem fecha é a pessoa (ou o painel)
            time.sleep(POLL_S)
            try:
                session.read(window.evaluate_js(READ_JS))
            except Exception:           # janela fechando ou página ainda carregando
                continue
            if session.found != (result or None):
                result.clear()
                result.update(session.found or {})
                if out:
                    _write_result(out, session.found)

    threading.Thread(target=watch, daemon=True).start()
    try:
        webview.start(private_mode=True)
    except Exception as e:              # sem WebView2/GTK/WebKit
        print(f"navegador embutido indisponível: {e}", file=sys.stderr)
        return EXIT_UNAVAILABLE
    if not result:
        return EXIT_CLOSED
    if out:
        _write_result(out, dict(result))
    else:
        print(json.dumps(result), flush=True)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
