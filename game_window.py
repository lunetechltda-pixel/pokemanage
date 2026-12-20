"""Abre o jogo (pokeidle.io) numa janela jÃ¡ logada numa conta do painel.

Roda como PROCESSO Ã€ PARTE (como login_window): o painel grava a sessÃ£o num arquivo temporÃ¡rio,
o processo filho lÃª e apaga o arquivo, grava a sessÃ£o no localStorage do jogo e recarrega a pÃ¡gina.
A janela Ã© privada: nÃ£o mistura cookies com outras contas.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time

from typing import NamedTuple

log = logging.getLogger("gamewin")

GAME_URL = "https://pokeidle.io/app"


def inject_js(s: dict) -> str:
    """JS que grava a sessÃ£o da conta no localStorage do jogo."""
    sess = json.dumps({"nick": s["nick"], "token": s["token"]})
    parts = [f"localStorage.setItem('sessao', {json.dumps(sess)});",
             f"localStorage.setItem('nick', {json.dumps(s['nick'])});"]
    if s.get("dispositivo"):
        parts.append(f"localStorage.setItem('id-dispositivo', {json.dumps(s['dispositivo'])});")
    return " ".join(parts)


def read_payload(path: str) -> dict:
    """LÃª a sessÃ£o do arquivo temporÃ¡rio e o apaga em seguida (tem o token)."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--game-window"]
    from pathlib import Path
    return [sys.executable, str(Path(__file__).resolve())]


class Window(NamedTuple):
    process: subprocess.Popen
    close_flag: str                  # criar este arquivo pede para a janela fechar

    @property
    def port_file(self) -> str:      # o navegador grava aqui a porta de controle, quando a janela está pronta
        return f"{self.close_flag}.port"


_windows: dict[int, Window] = {}     # conta -> janela aberta por este processo
_ended: set[int] = set()             # contas cuja janela foi fechada sem o painel pedir (no "X" do navegador)


def launch(nick: str, token: str, device_id: str, browser: str = "", proxy: str = "") -> Window:
    """Dispara a janela e volta na hora (não espera ela fechar). `proxy` é a URL do proxy da conta (com login):
    vai no mesmo arquivo temporário da sessão, que o processo da janela apaga ao ler."""
    import tempfile
    fd, path = tempfile.mkstemp(prefix="pokeidle-game-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"nick": nick, "token": token, "dispositivo": device_id, **({"proxy": proxy} if proxy else {})}, f)
    close_flag = f"{path}.close"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    command = [*_command(), "--in", path, "--close-flag", close_flag]
    if browser:
        command += ["--browser", browser]
    process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    return Window(process, close_flag)


def track(acc_id: int, window: Window | None) -> None:
    if window is not None:
        _windows[acc_id] = window
        _ended.discard(acc_id)


def _forget(acc_id: int) -> None:
    window = _windows.pop(acc_id, None)
    if window is not None:
        for path in (window.close_flag, window.port_file):
            try:
                os.remove(path)
            except OSError:
                pass


def is_open(acc_id: int) -> bool:
    window = _windows.get(acc_id)
    if window is None:
        return False
    if window.process.poll() is None:
        return True
    _forget(acc_id)                  # a pessoa fechou no X
    _ended.add(acc_id)               # quem cuida das contas precisa saber, para tomar a conta de volta
    return False


def reap_ended() -> list[int]:
    """Contas cuja janela acabou de ser fechada sem o painel pedir. Cada uma aparece uma vez só."""
    for acc_id in list(_windows):
        is_open(acc_id)              # confere os processos: quem já saiu entra em _ended
    done = sorted(_ended)
    _ended.clear()
    return done


def read_port(acc_id: int) -> int | None:
    """Porta de controle do navegador desta conta, ou None se a janela ainda não ficou pronta."""
    window = _windows.get(acc_id)
    if window is None:
        return None
    try:
        with open(window.port_file, encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def _kill_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":              # derruba também os processos filhos (o Python do venv e o WebView2)
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    else:
        process.kill()


def close(acc_id: int, timeout: float = 6.0) -> bool:
    """Fecha a janela da conta: pede para fechar e, se ela não obedecer, encerra o processo.
    False se não havia janela aberta."""
    if not is_open(acc_id):
        return False
    window = _windows[acc_id]
    with open(window.close_flag, "w", encoding="utf-8"):
        pass
    try:
        window.process.wait(timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(window.process)
        window.process.wait(10)
    _forget(acc_id)
    return True


def _close_when_asked(window, close_flag: str) -> None:
    """Roda dentro do processo da janela: fecha quando o painel pedir."""
    while not os.path.exists(close_flag):
        time.sleep(0.3)
    window.destroy()


def _publish_port(close_flag: str):
    """Devolve a função que grava a porta de controle ao lado do arquivo de fechar (o painel lê dali)."""
    def write(port: int) -> None:
        if not close_flag:
            return
        try:
            with open(f"{close_flag}.port", "w", encoding="utf-8") as f:
                f.write(str(port))
        except OSError as e:
            log.warning("não consegui gravar a porta de controle da janela (%s): sem ela se perde a leitura do XP com a janela aberta", e)
    return write


def main() -> int:
    argv = sys.argv[1:]
    if "--in" not in argv:
        return 2
    sess = read_payload(argv[argv.index("--in") + 1])
    flag = argv[argv.index("--close-flag") + 1] if "--close-flag" in argv else ""
    relay = None
    extra: tuple = ()
    if sess.get("proxy"):
        # Conta com proxy: a janela sai SÓ pelo proxy dela. Se o relé não subir, a janela não abre (nunca cai no seu IP).
        import browser_proxy
        try:
            relay = browser_proxy.LocalRelay(sess["proxy"])
            extra = browser_proxy.chromium_args(relay.start())
        except Exception as e:  # noqa: BLE001
            log.error("janela de %s não aberta: relé do proxy falhou (%s)", sess.get("nick"), type(e).__name__)
            return 4
    try:
        if "--browser" in argv:
            import browser_session
            import store
            if browser_session.run(argv[argv.index("--browser") + 1], sess, flag, extra_args=extra,
                                   on_ready=_publish_port(flag),
                                   profile=browser_session.profile_dir(sess["nick"], store.data_dir())):
                return 0                    # senão, cai na janela do próprio app
            if relay is not None:
                return 5                    # com proxy não há janela do app: ela não sairia pelo proxy
        elif relay is not None:
            return 5                        # sem navegador escolhido, a janela do app não usa o proxy
        return _app_window(sess, flag)
    finally:
        if relay is not None:
            relay.stop()


def _app_window(sess: dict, flag: str) -> int:
    try:
        import webview
    except ImportError:
        return 3
    window = webview.create_window(f"PokeIdle — {sess['nick']}", GAME_URL, width=480, height=820, min_size=(360, 560))
    done = {"v": False}

    def on_loaded() -> None:
        if done["v"]:
            return
        done["v"] = True
        window.evaluate_js(inject_js(sess))
        window.load_url(GAME_URL)           # recarrega jÃ¡ com a sessÃ£o gravada

    window.events.loaded += on_loaded
    if flag:
        threading.Thread(target=_close_when_asked, args=(window, flag), daemon=True).start()
    try:
        webview.start(private_mode=True)
    except Exception:
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
