import zipfile

import pytest
from fastapi.testclient import TestClient

from auth import Auth
from core_api import Core
from telemetry import create_app
from test_actions_api import H, KEY


@pytest.fixture
def setup(store, tmp_path):
    root = tmp_path / "app"
    (root / "web_dist").mkdir(parents=True)
    (root / "version.py").write_text('VERSION = "2.8.0"\n', encoding="utf-8")
    (root / "main.py").write_text("v1\n", encoding="utf-8")
    (root / "web_dist" / "index.html").write_text("v1", encoding="utf-8")
    restarts = []
    core = Core(root=str(root), home=str(tmp_path / "dados"), supervised=True, restart=lambda: restarts.append(1))
    app = create_app([], Auth(store, exposed=False, env_token=KEY), core=core)
    return TestClient(app), root, core, restarts


def package(root, files):
    (root / "atualizacoes").mkdir(exist_ok=True)
    with zipfile.ZipFile(root / "atualizacoes" / "p.zip", "w") as z:
        for rel, text in files.items():
            z.writestr(rel, text)


def test_requires_login(setup):
    c, *_ = setup
    assert c.get("/api/core").status_code == 401
    assert c.post("/api/core/update").status_code == 401


def test_shows_the_version_and_what_is_waiting(setup):
    c, root, *_ = setup
    r = c.get("/api/core", headers=H).json()
    assert (r["version"], r["pending"], r["restartNeeded"]) == ("2.8.0", [], False)
    package(root, {"main.py": "v2\n"})
    assert c.get("/api/core", headers=H).json()["pending"] == ["p.zip"]


def test_interface_only_update_reloads_the_screen_and_keeps_accounts_connected(setup):
    c, root, _, restarts = setup
    ui = c.get("/api/core", headers=H).json()["ui"]
    package(root, {"web_dist/index.html": "v2"})
    r = c.post("/api/core/update", headers=H).json()
    assert r["restarting"] is False and r["applied"] == ["p.zip"] and restarts == []
    assert c.get("/api/core", headers=H).json()["ui"] != ui


def test_code_update_restarts_the_app(setup):
    c, root, _, restarts = setup
    package(root, {"main.py": "v2\n", "version.py": 'VERSION = "2.9.0"\n'})
    r = c.post("/api/core/update", headers=H).json()
    assert r["restarting"] is True and r["version"] == "2.9.0" and restarts == [1]


def test_files_replaced_by_hand_also_restart(setup):
    c, root, _, restarts = setup
    (root / "main.py").write_text("editado\n", encoding="utf-8")
    assert c.get("/api/core", headers=H).json()["restartNeeded"] is True
    assert c.post("/api/core/update", headers=H).json()["restarting"] is True and restarts == [1]


def test_without_the_launcher_it_asks_to_reopen_instead_of_closing(setup):
    c, root, core, restarts = setup
    core.supervised = False
    (root / "main.py").write_text("editado\n", encoding="utf-8")
    r = c.post("/api/core/update", headers=H).json()
    assert r["restarting"] is False and "abra" in r["message"] and restarts == []


def test_a_bad_package_is_refused_with_a_message(setup):
    c, root, _, restarts = setup
    package(root, {"data/app.db": "x"})
    r = c.post("/api/core/update", headers=H)
    assert r.status_code == 409 and "p.zip" in r.json()["error"] and restarts == []


def test_desktop_app_drops_the_service_worker_so_updates_show_up(store, tmp_path, monkeypatch):
    web = tmp_path / "web"
    web.mkdir()
    (web / "sw.js").write_text("// cache do PWA", encoding="utf-8")
    (web / "index.html").write_text("<html></html>", encoding="utf-8")
    monkeypatch.setenv("WEB_DIR", str(web))
    monkeypatch.setenv("POKEIDLE_DESKTOP", "1")
    c = TestClient(create_app([], Auth(store, exposed=False, env_token=KEY)))
    assert "unregister" in c.get("/sw.js").text
    assert c.get("/").headers["cache-control"] == "no-cache"
    monkeypatch.delenv("POKEIDLE_DESKTOP")
    c = TestClient(create_app([], Auth(store, exposed=False, env_token=KEY)))
    assert "cache do PWA" in c.get("/sw.js").text


def test_says_which_version_is_waiting_to_be_installed(setup):
    c, root, *_ = setup
    assert c.get("/api/core", headers=H).json()["newVersion"] is None
    package(root, {"main.py": "v2\n", "version.py": 'VERSION = "2.9.0"\n'})
    assert c.get("/api/core", headers=H).json()["newVersion"] == "2.9.0"


def test_version_waiting_when_the_package_has_no_version_file_or_files_were_replaced_by_hand(setup):
    c, root, *_ = setup
    package(root, {"main.py": "v2\n"})
    assert c.get("/api/core", headers=H).json()["newVersion"] == "2.8.0"
    (root / "atualizacoes" / "p.zip").unlink()
    (root / "version.py").write_text('VERSION = "3.0.0"\n', encoding="utf-8")
    assert c.get("/api/core", headers=H).json()["newVersion"] == "3.0.0"


def test_a_broken_package_does_not_break_the_check(setup):
    c, root, *_ = setup
    (root / "atualizacoes").mkdir()
    (root / "atualizacoes" / "quebrado.zip").write_bytes(b"isto nao e um zip")
    r = c.get("/api/core", headers=H)
    assert r.status_code == 200 and r.json()["pending"] == ["quebrado.zip"]
