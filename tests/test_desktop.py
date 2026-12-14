import os

import pytest

import desktop


@pytest.fixture
def clean_env(tmp_path, monkeypatch):
    for k in ("UPDATE_CHECK", "DATA_DIR", "DAILY_FILE", "SESSION_FILE", "WEB_DIR", "POKEIDLE_DESKTOP"):
        monkeypatch.setenv(k, "x")      # registra o estado original para o teste desfazer o que o app definir
        monkeypatch.delenv(k)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def test_installed_app_does_not_self_update_from_upstream_by_default(clean_env):
    desktop.setup_environment()
    assert os.environ["UPDATE_CHECK"] == "0"


def test_explicit_update_choice_is_respected(clean_env, monkeypatch):
    monkeypatch.setenv("UPDATE_CHECK", "1")
    desktop.setup_environment()
    assert os.environ["UPDATE_CHECK"] == "1"


class _FakeWindow:
    def __init__(self):
        self.hidden = False

    def hide(self):
        self.hidden = True


def test_closing_the_window_hides_it_and_keeps_the_bot_running():
    panel = desktop.Panel("http://localhost:1")
    panel.window = _FakeWindow()
    assert panel._on_closing() is False     # cancela o fechamento
    assert panel.window.hidden


def test_secondary_view_closes_for_real():
    panel = desktop.Panel("http://localhost:1")
    panel.window = _FakeWindow()
    panel.quitting = True
    assert panel._on_closing() is True


def test_the_window_shows_the_app_icon_instead_of_pythons(tmp_path):
    icon = desktop.webview_options(str(tmp_path))["icon"]
    assert icon.endswith("favicon.ico") and os.path.isfile(icon)
