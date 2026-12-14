"""App do Windows (PokeIdleManager.exe): o mesmo bot e painel, sem precisar instalar Python, Git ou Node.

- Dados (contas, tokens, estatísticas) ficam em %LOCALAPPDATA%\\PokeIdleManager, fora da pasta do
  programa: atualizar ou reinstalar não apaga nada.
- Ícone na bandeja do sistema: abrir o painel, sair.
- O painel abre numa janela própria; fechar a janela esconde (o bot segue na bandeja). O navegador nunca abre sozinho.
- `--login-window`: o próprio executável abre a janela de login do jogo (ver login_window.py).

Roda direto da pasta do projeto pelo `lancador.py` (instalar.bat), e aí é atualizado trocando arquivos
(ver atualizador.py), sem gerar instalador.
"""
from __future__ import annotations

import os
import socket
import sys
import threading
import webbrowser

APP_NAME = "PokeIdleManager"
FROZEN = bool(getattr(sys, "frozen", False))


def bundle_dir() -> str:
    """Pasta com o dashboard compilado: dentro do executável, ou ao lado do código."""
    return getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))


def app_home() -> str:
    base = os.getenv("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(base, APP_NAME)


def setup_environment() -> str:
    """Aponta dados, estado e dashboard para os lugares certos. Devolve a pasta do app."""
    home = app_home()
    os.makedirs(os.path.join(home, "data"), exist_ok=True)
    os.environ.setdefault("DATA_DIR", os.path.join(home, "data"))
    os.environ.setdefault("DAILY_FILE", os.path.join(home, "daily_state.json"))
    os.environ.setdefault("SESSION_FILE", os.path.join(home, "session_state.json"))
    os.environ.setdefault("WEB_DIR", os.path.join(bundle_dir(), "web_dist"))
    os.environ["POKEIDLE_DESKTOP"] = "1"
    # Esta versão tem funções próprias: a atualização automática olharia a Release do projeto original e
    # poderia trocar o app instalado por ele. Quem quiser ligar de novo define UPDATE_CHECK=1.
    os.environ.setdefault("UPDATE_CHECK", "0")
    if sys.stdout is None or sys.stderr is None:       # sem console (executável "janelado"): vai para arquivo
        log = RotatingLog(os.path.join(home, "bot.log"))
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    return home


LOG_MAX_BYTES = 10 * 1024 * 1024


class RotatingLog:
    """O bot.log com teto: ao passar de `max_bytes` vira bot.log.1 (só uma cópia antiga fica) e começa de novo."""

    encoding = "utf-8"

    def __init__(self, path: str, max_bytes: int = LOG_MAX_BYTES) -> None:
        self.path, self.max_bytes = path, max_bytes
        self._lock = threading.Lock()
        self._open()
        self._limit = max_bytes

    def _open(self) -> None:
        self._file = open(self.path, "a", encoding="utf-8", errors="replace", newline="", buffering=1)
        self._size = os.path.getsize(self.path)

    def _rotate(self) -> None:
        self._file.close()
        try:
            os.replace(self.path, self.path + ".1")
            self._limit = self.max_bytes
        except OSError:                       # outro programa está com o arquivo aberto: tenta de novo mais adiante
            self._limit += self.max_bytes
        self._open()

    def write(self, text: str) -> int:
        with self._lock:
            size = len(text.encode("utf-8", "replace"))
            if self._size and self._size + size > self._limit:
                self._rotate()
            self._file.write(text)
            self._size += size
        return len(text)

    def flush(self) -> None:
        self._file.flush()

    def fileno(self) -> int:
        return self._file.fileno()

    def isatty(self) -> bool:
        return False


def webview_options(home: str) -> dict:
    """A janela guarda login, ordem dos cards e preferências entre uma abertura e outra
    (o padrão do pywebview é esquecer tudo ao fechar) e mostra o ícone do app, não o do Python."""
    return {"private_mode": False, "storage_path": os.path.join(home, "webview"),
            "icon": os.path.join(bundle_dir(), "web_dist", "favicon.ico")}


def set_taskbar_identity() -> None:
    """Rodando pelo pythonw, sem isto o Windows agrupa a janela como "Python" na barra de tarefas."""
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PokeIdle.Bot")
    except (AttributeError, OSError):
        pass                            # fora do Windows


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


class Panel:
    """Janela do aplicativo (pywebview). Fechar esconde a janela: o bot continua na bandeja."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.window = None
        self.quitting = False

    def create(self):
        import webview
        self.window = webview.create_window("PokeIdle Manager", self.url, width=1280, height=820,
                                            min_size=(900, 600), background_color="#07090d")
        self.window.events.closing += self._on_closing
        return self.window

    def _on_closing(self) -> bool:
        if self.quitting:
            return True
        self.window.hide()
        return False                    # cancela o fechamento real

    def show(self) -> None:
        if self.window is not None:
            self.window.show()
            self.window.restore()

    def quit(self) -> None:
        self.quitting = True
        os._exit(0)


def start_tray(url: str, panel: "Panel | None" = None) -> None:
    """Ícone na bandeja. Sem pystray/Pillow (ou sem bandeja) o bot segue funcionando normalmente."""
    try:
        import pystray
        from PIL import Image
    except ImportError:
        return
    icon_path = os.path.join(bundle_dir(), "web_dist", "icon-192.png")
    try:
        image = Image.open(icon_path)
    except OSError:
        image = Image.new("RGBA", (64, 64), (46, 230, 200, 255))

    def quit_app(icon, _item) -> None:
        icon.stop()
        os._exit(0)

    open_panel = (lambda *_: panel.show()) if panel else (lambda *_: webbrowser.open(url))
    items = [pystray.MenuItem("Abrir o painel", open_panel, default=True)]
    if panel:
        items.append(pystray.MenuItem("Abrir no navegador", lambda *_: webbrowser.open(url)))
    items.append(pystray.MenuItem("Sair", quit_app))
    tray = pystray.Icon(APP_NAME, image, "PokeIdle Manager", pystray.Menu(*items))
    threading.Thread(target=tray.run, daemon=True).start()


def warn_no_window() -> None:
    """Sem a janela própria o app não abre o navegador sozinho: avisa e segue rodando na bandeja."""
    text = ("Não consegui abrir a janela do PokeIdle Manager (falta o WebView2 da Microsoft).\n\n"
            "O bot continua rodando. Para ver o painel, clique no ícone dele ao lado do relógio.")
    try:
        import ctypes
        show = ctypes.windll.user32.MessageBoxW
    except (AttributeError, OSError):
        print(text)                     # fora do Windows
        return
    threading.Thread(target=show, args=(None, text, "PokeIdle Manager", 0x30), daemon=True).start()


def wait_for_port(port: int, timeout: float = 30.0) -> bool:
    import time
    end = time.time() + timeout
    while time.time() < end:
        if port_in_use(port):
            return True
        time.sleep(0.3)
    return False


def main() -> None:
    if "--login-window" in sys.argv:
        import login_window
        sys.exit(login_window.main())
    if "--game-window" in sys.argv:
        import game_window
        sys.exit(game_window.main())
    home = setup_environment()
    set_taskbar_identity()
    port = int(os.getenv("TELEMETRY_PORT", "8080"))
    url = f"http://localhost:{port}"
    no_window = bool(os.getenv("POKEIDLE_NO_BROWSER"))
    try:
        import webview  # noqa: F401
        have_window = not no_window
    except Exception:
        have_window = False
    if port_in_use(port):               # já está rodando: abre outra janela do painel
        if have_window:
            panel = Panel(url)
            panel.quitting = True       # esta janela é só uma visão: fechar encerra este processo
            panel.create()
            import webview
            webview.start(**webview_options(home))
        elif not no_window:
            warn_no_window()
        return
    if not FROZEN:                      # o atualizar.bat usa este número para fechar o app com segurança
        import atualizador
        atualizador.write_pid(home)
    if not have_window:                 # sem WebView2/pywebview: o bot roda na bandeja
        start_tray(url)
        if not no_window:
            warn_no_window()
        import main as bot
        bot.main()
        return
    import main as bot
    threading.Thread(target=bot.main, daemon=True, name="bot").start()
    wait_for_port(port)
    panel = Panel(url)
    panel.create()
    start_tray(url, panel)
    try:
        import webview
        webview.start(**webview_options(home))     # bloqueia na thread principal até o app sair
    except Exception:
        warn_no_window()
        threading.Event().wait()


if __name__ == "__main__":
    main()
