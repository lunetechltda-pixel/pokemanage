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
