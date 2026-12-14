import json
import sys

import game_window


def test_inject_js_sets_session_and_device_with_safe_escaping():
    js = game_window.inject_js({"nick": 'Ana"</script>', "token": "tok'en-x", "dispositivo": "dev-1"})
    assert "localStorage.setItem('sessao'" in js
    assert "localStorage.setItem('id-dispositivo'" in js
    assert "localStorage.setItem('nick'" in js
    # o valor gravado é JSON válido e preserva os caracteres especiais
    start = js.index("setItem('sessao', ") + len("setItem('sessao', ")
    literal = js[start:js.index(");", start)]
    sess = json.loads(json.loads(literal))
    assert sess["nick"] == 'Ana"</script>' and sess["token"] == "tok'en-x"


def test_inject_js_without_device_does_not_overwrite_it():
    assert "id-dispositivo" not in game_window.inject_js({"nick": "a", "token": "t", "dispositivo": ""})


def test_payload_file_is_deleted_after_read(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"nick": "a", "token": "t", "dispositivo": ""}), encoding="utf-8")
    assert game_window.read_payload(str(p))["nick"] == "a"
    assert not p.exists()


# ---------------------------------------------------------------- saber se a janela está aberta e fechar
POLITE = """
import os, sys, time
flag = sys.argv[sys.argv.index("--close-flag") + 1]
while not os.path.exists(flag):
    time.sleep(0.05)
"""
STUBBORN = "import time\ntime.sleep(60)\n"


def open_fake_window(tmp_path, monkeypatch, body, acc_id=7):
    script = tmp_path / "child.py"
    script.write_text(body, encoding="utf-8")
    monkeypatch.setattr(game_window, "_command", lambda: [sys.executable, str(script)])
    handle = game_window.launch("a", "t", "d")
    game_window.track(acc_id, handle)
    return handle


def test_window_is_listed_while_open_and_closes_when_asked(tmp_path, monkeypatch):
    handle = open_fake_window(tmp_path, monkeypatch, POLITE)
    assert game_window.is_open(7) and not game_window.is_open(8)
    assert game_window.close(7) is True
    assert not game_window.is_open(7)
    assert handle.process.returncode == 0               # saiu sozinha, sem ser derrubada


def test_window_that_ignores_the_request_is_ended_anyway(tmp_path, monkeypatch):
    handle = open_fake_window(tmp_path, monkeypatch, STUBBORN)
    assert game_window.close(7, timeout=0.5) is True
    assert handle.process.poll() is not None and not game_window.is_open(7)


def test_window_closed_by_hand_is_noticed(tmp_path, monkeypatch):
    handle = open_fake_window(tmp_path, monkeypatch, "pass\n")
    handle.process.wait(timeout=20)
    assert not game_window.is_open(7)
    assert game_window.close(7) is False


# ---------------------------------------------------------------- janela fechada pelo "X" do navegador
def test_a_window_closed_by_the_x_is_reported_once(tmp_path, monkeypatch):
    handle = open_fake_window(tmp_path, monkeypatch, "pass\n")     # sai sozinha, como quem clicou no X
    handle.process.wait(10)
    assert game_window.reap_ended() == [7]
    assert game_window.reap_ended() == []                           # só avisa uma vez
    assert not game_window.is_open(7)


def test_a_window_closed_from_the_panel_is_not_reported(tmp_path, monkeypatch):
    open_fake_window(tmp_path, monkeypatch, POLITE)
    assert game_window.close(7) is True
    assert game_window.reap_ended() == []                           # quem pediu para fechar já cuida da conta


def test_a_window_still_open_is_not_reported(tmp_path, monkeypatch):
    open_fake_window(tmp_path, monkeypatch, POLITE)
    assert game_window.reap_ended() == []
    game_window.close(7)


def test_the_control_port_is_found_next_to_the_close_flag(tmp_path, monkeypatch):
    handle = open_fake_window(tmp_path, monkeypatch, POLITE)
    assert game_window.read_port(7) is None                         # o navegador ainda não gravou
    with open(handle.port_file, "w", encoding="utf-8") as f:
        f.write("9222")
    assert game_window.read_port(7) == 9222
    game_window.close(7)
