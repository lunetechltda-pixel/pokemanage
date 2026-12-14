"""Motor do bot para o app Electron: só o servidor local, sem janela, sem bandeja e sem abrir navegador.

Quem mostra a tela é o Electron (electron/main.js), que inicia este processo e o encerra ao sair.
Os dados continuam em %LOCALAPPDATA%\\PokeIdleManager, os mesmos de antes.
A janela de login e a do jogo continuam sendo processos à parte deste mesmo executável.
"""
from __future__ import annotations

import os
import sys
import threading
from typing import Callable

import desktop


def wait_for_exit(pid: int) -> None:
    """Bloqueia até o processo `pid` terminar."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel32.OpenProcess(0x00100000, False, pid)      # SYNCHRONIZE
        if not handle:
            return                                                  # já não existe
        try:
            kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)       # sem prazo
        finally:
            kernel32.CloseHandle(handle)
        return
    import time
    while True:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(1)


def watch_parent(pid: str | None, leave: Callable[[], None] = lambda: os._exit(0)) -> threading.Thread | None:
    """Se o app morrer (travou ou foi encerrado), o bot não pode continuar rodando escondido."""
    if not pid or not pid.isdigit():
        return None

    def run() -> None:
        wait_for_exit(int(pid))
        leave()

    thread = threading.Thread(target=run, daemon=True, name="vigia-do-app")
    thread.start()
    return thread


def main() -> None:
    if "--login-window" in sys.argv:
        import login_window
        sys.exit(login_window.main())
    if "--game-window" in sys.argv:
        import game_window
        sys.exit(game_window.main())
    if os.getenv("POKEIDLE_PARENT_PID"):        # aberto pelo app: não há console, tudo vai para o bot.log
        sys.stdout = sys.stderr = None
    desktop.setup_environment()
    watch_parent(os.getenv("POKEIDLE_PARENT_PID"))
    import main as bot
    bot.main()


if __name__ == "__main__":
    main()
