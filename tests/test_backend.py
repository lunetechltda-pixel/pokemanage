"""O motor que o app Electron roda escondido: só o servidor, nunca uma janela ou o navegador."""
import os
import subprocess
import sys
import threading
import webbrowser
from types import SimpleNamespace

import pytest

import backend
import desktop


@pytest.fixture
def clean_env(tmp_path, monkeypatch):
    for k in ("UPDATE_CHECK", "DATA_DIR", "DAILY_FILE", "SESSION_FILE", "WEB_DIR", "POKEIDLE_DESKTOP",
              "POKEIDLE_PARENT_PID", "POKEIDLE_NO_BROWSER"):
        monkeypatch.setenv(k, "x")
        monkeypatch.delenv(k)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def test_engine_starts_the_server_with_the_same_data_folder_and_no_browser(clean_env, monkeypatch):
    opened, started = [], []
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: opened.append(a))
    monkeypatch.setitem(sys.modules, "main", SimpleNamespace(main=lambda: started.append(os.environ["DATA_DIR"])))
    monkeypatch.setattr(sys, "argv", ["backend.py"])
    backend.main()
    assert started == [os.path.join(str(clean_env), "PokeIdleManager", "data")]
    assert opened == []


def test_engine_leaves_when_the_app_window_process_ends():
    parent = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    left = threading.Event()
    try:
        backend.watch_parent(str(parent.pid), left.set)
        assert not left.wait(0.5)          # o app continua aberto: o bot continua
    finally:
        parent.kill()
        parent.wait()
    assert left.wait(5)


def test_without_a_parent_there_is_nothing_to_watch():
    assert backend.watch_parent(None) is None
    assert backend.watch_parent("abc") is None


def test_the_folder_app_warns_instead_of_opening_the_browser_when_its_window_fails(clean_env, monkeypatch):
    opened, warned = [], []
    monkeypatch.setitem(sys.modules, "webview", None)                      # a janela não carrega
    monkeypatch.setitem(sys.modules, "main", SimpleNamespace(main=lambda: None))
    monkeypatch.setattr(webbrowser, "open", lambda *a, **k: opened.append(a))
    monkeypatch.setattr(threading, "Timer", lambda _s, fn, args=(): SimpleNamespace(start=lambda: fn(*args)))
    monkeypatch.setattr(desktop, "warn_no_window", lambda: warned.append(True), raising=False)
    monkeypatch.setattr(desktop, "port_in_use", lambda port: False)
    monkeypatch.setattr(desktop, "start_tray", lambda *a: None)
    monkeypatch.setattr(desktop, "set_taskbar_identity", lambda: None)
    monkeypatch.setattr(sys, "argv", ["desktop.py"])
    desktop.main()
    assert opened == []
    assert warned == [True]


def test_when_the_app_starts_the_engine_its_messages_go_to_the_log_file(clean_env, monkeypatch):
    monkeypatch.setenv("POKEIDLE_PARENT_PID", "1")
    monkeypatch.setattr(backend, "watch_parent", lambda pid: None)
    monkeypatch.setitem(sys.modules, "main", SimpleNamespace(main=lambda: print("motor no ar", flush=True)))
    monkeypatch.setattr(sys, "argv", ["backend.py"])
    monkeypatch.setattr(sys, "stdout", sys.stdout)       # o teste devolve a saída original no fim
    monkeypatch.setattr(sys, "stderr", sys.stderr)
    backend.main()
    log = clean_env / "PokeIdleManager" / "bot.log"
    assert log.exists() and "motor no ar" in log.read_text(encoding="utf-8")
