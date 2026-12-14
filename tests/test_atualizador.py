import os
import sqlite3
import zipfile
from pathlib import Path

import pytest

import atualizador as at


@pytest.fixture
def app(tmp_path):
    root = tmp_path / "app"
    (root / "web_dist").mkdir(parents=True)
    (root / "version.py").write_text('VERSION = "2.8.0"\n', encoding="utf-8")
    (root / "main.py").write_text("print('v1')\n", encoding="utf-8")
    (root / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    (root / "web_dist" / "index.html").write_text("<html>v1</html>", encoding="utf-8")
    return root


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "dados"
    (h / "data").mkdir(parents=True)
    with sqlite3.connect(h / "data" / "app.db") as db:
        db.execute("create table contas(nick text)")
        db.execute("insert into contas values ('Ash')")
    (h / "session_state.json").write_text("{}", encoding="utf-8")
    return h


def package(app, files: dict, name="atualizacao.zip") -> Path:
    folder = app / "atualizacoes"
    folder.mkdir(exist_ok=True)
    path = folder / name
    with zipfile.ZipFile(path, "w") as z:
        for rel, text in files.items():
            z.writestr(rel, text)
    return path


def read(app, rel):
    return (app / rel).read_text(encoding="utf-8")


def no_deps(root):
    raise AssertionError("não devia instalar dependências")


def nicks(db_path):
    db = sqlite3.connect(db_path)
    try:
        return [r[0] for r in db.execute("select nick from contas")]
    finally:
        db.close()


def test_applies_the_files_of_a_package_and_archives_it(app, home):
    package(app, {"version.py": 'VERSION = "2.9.0"\n', "main.py": "print('v2')\n", "novo.py": "x = 1\n"})
    r = at.apply_pending(str(app), str(home), install_deps=no_deps)
    assert r["applied"] == ["atualizacao.zip"] and r["version"] == "2.9.0"
    assert read(app, "main.py") == "print('v2')\n" and read(app, "novo.py") == "x = 1\n"
    assert at.pending(str(app)) == []
    assert (app / "atualizacoes" / "aplicadas" / "atualizacao.zip").is_file()


def test_never_touches_the_user_data(app, home):
    package(app, {"main.py": "print('v2')\n"})
    at.apply_pending(str(app), str(home), install_deps=no_deps)
    assert nicks(home / "data" / "app.db") == ["Ash"]


@pytest.mark.parametrize("bad", ["data/app.db", "venv/Lib/x.py", ".env", ".git/config", "backups/x",
                                 "atualizacoes/outro.zip", "../fora.py", "web/../../fora.py",
                                 "C:/Windows/x.py", "/etc/passwd", "Data/app.db"])
def test_refuses_packages_that_reach_protected_or_outside_paths(app, home, bad):
    package(app, {"main.py": "print('v2')\n", bad: "mal"})
    with pytest.raises(at.UpdateError):
        at.apply_pending(str(app), str(home), install_deps=no_deps)
    assert read(app, "main.py") == "print('v1')\n"            # nada foi aplicado
    assert not (app.parent / "fora.py").exists()


def test_accepts_a_zip_made_from_the_whole_folder(app, home):
    package(app, {"pokeidle-manager-novo/version.py": 'VERSION = "3.0.0"\n',
                  "pokeidle-manager-novo/web_dist/index.html": "<html>v3</html>"})
    at.apply_pending(str(app), str(home), install_deps=no_deps)
    assert at.read_version(str(app)) == "3.0.0" and read(app, "web_dist/index.html") == "<html>v3</html>"


def test_installs_dependencies_only_when_the_requirements_change(app, home):
    calls = []
    package(app, {"requirements.txt": "fastapi\nnovalib\n"})
    at.apply_pending(str(app), str(home), install_deps=calls.append)
    assert calls == [str(app)]


def test_undoes_everything_when_the_dependencies_fail(app, home):
    def broken(root):
        raise at.UpdateError("sem internet")

    package(app, {"requirements.txt": "novalib\n", "main.py": "print('v2')\n", "novo.py": "x = 1\n"})
    with pytest.raises(at.UpdateError, match="sem internet"):
        at.apply_pending(str(app), str(home), install_deps=broken)
    assert read(app, "main.py") == "print('v1')\n" and read(app, "requirements.txt") == "fastapi\n"
    assert not (app / "novo.py").exists()
    assert at.pending(str(app)) == ["atualizacao.zip"]        # fica para tentar de novo


def test_a_corrupted_zip_is_reported_and_changes_nothing(app, home):
    (app / "atualizacoes").mkdir()
    (app / "atualizacoes" / "quebrado.zip").write_bytes(b"isto nao e um zip")
    with pytest.raises(at.UpdateError, match="quebrado.zip"):
        at.apply_pending(str(app), str(home), install_deps=no_deps)


def test_backs_up_the_user_data_before_applying(app, home):
    package(app, {"main.py": "print('v2')\n"})
    r = at.apply_pending(str(app), str(home), install_deps=no_deps)
    saved = Path(r["backup"])
    assert nicks(saved / "data" / "app.db") == ["Ash"]
    assert (saved / "session_state.json").is_file()


def test_keeps_only_the_latest_backups(home):
    made = [at.backup_user_data(str(home), keep=3) for _ in range(5)]
    left = sorted(os.listdir(home / "backups"))
    assert len(left) == 3 and os.path.basename(made[-1]) in left


def test_without_user_data_there_is_nothing_to_back_up(tmp_path):
    assert at.backup_user_data(str(tmp_path / "vazio")) is None


def test_the_code_fingerprint_ignores_the_interface(app):
    code, ui = at.code_fingerprint(str(app)), at.ui_fingerprint(str(app))
    (app / "web_dist" / "index.html").write_text("<html>v2</html>", encoding="utf-8")
    assert at.code_fingerprint(str(app)) == code and at.ui_fingerprint(str(app)) != ui
    (app / "main.py").write_text("print('v2')\n", encoding="utf-8")
    assert at.code_fingerprint(str(app)) != code


def test_stop_app_closes_the_process_recorded_by_the_app(home):
    at.write_pid(str(home), 4321)
    ran = []

    def run(cmd, **_):
        ran.append(cmd)
        out = '"pythonw.exe","4321","Console","1","10 K"' if cmd[0] == "tasklist" and "PID eq 4321" in cmd else ""
        return type("R", (), {"stdout": out, "returncode": 0})()

    at.stop_app(str(home), run=run)
    assert ["taskkill", "/PID", "4321", "/T", "/F"] in ran
    assert not (home / "app.pid").exists()


def test_stop_app_does_not_kill_an_unrelated_process_that_reused_the_number(home):
    at.write_pid(str(home), 4321)
    ran = []

    def run(cmd, **_):
        ran.append(cmd)
        out = '"notepad.exe","4321","Console","1","10 K"' if cmd[0] == "tasklist" else ""
        return type("R", (), {"stdout": out, "returncode": 0})()

    at.stop_app(str(home), run=run)
    assert not any(c[:2] == ["taskkill", "/PID"] for c in ran)


def test_the_executable_knows_its_version_without_the_loose_file(tmp_path, monkeypatch):
    import sys

    from version import VERSION
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert at.read_version(str(tmp_path)) == VERSION   # no .exe o version.py vai compilado, não solto na pasta
