"""Banco local antigo ou estragado: a inicialização conserta sem perder dados."""
import glob
import sqlite3

from store import Store

OLD = """
CREATE TABLE accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, nick TEXT NOT NULL, token TEXT NOT NULL,
    device_id TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, proxy_scheme TEXT, proxy_host TEXT,
    proxy_port INTEGER, proxy_user TEXT, proxy_pass TEXT, opts TEXT NOT NULL DEFAULT '{}', created_at REAL NOT NULL);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE item_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL,
    name TEXT NOT NULL, qty INTEGER NOT NULL, text TEXT NOT NULL);
INSERT INTO accounts(nick, token, device_id, created_at) VALUES('antiga', 'tok-antigo', 'device-12345678', 1);
INSERT INTO settings VALUES('discord_webhook', 'https://exemplo.invalid/x');
"""


def old_db(tmp_path) -> str:
    path = str(tmp_path / "app.db")
    db = sqlite3.connect(path)
    db.executescript(OLD)
    db.commit()
    db.close()
    return path


def test_an_old_database_gains_the_missing_columns_and_keeps_everything(tmp_path):
    path = old_db(tmp_path)
    store = Store(path)                    # item_log sem account_id derrubava a criação do índice
    acc = store.list_accounts()[0]
    assert acc["nick"] == "antiga" and acc["token"] == "tok-antigo"
    assert store.get_setting("discord_webhook") == "https://exemplo.invalid/x"
    store.set_token_status(acc["id"], "ok")
    assert len(glob.glob(path + ".bak-*")) == 1          # cópia feita antes de mexer
    Store(path)
    assert len(glob.glob(path + ".bak-*")) == 1          # nada a consertar: sem cópia nova


def test_a_new_database_needs_no_backup(tmp_path):
    path = str(tmp_path / "app.db")
    Store(path)
    Store(path)
    assert not glob.glob(path + ".bak-*")


def test_a_damaged_file_is_set_aside_not_deleted(tmp_path):
    path = str(tmp_path / "app.db")
    with open(path, "wb") as f:
        f.write(b"isto nao e um banco " * 100)
    store = Store(path)
    assert store.list_accounts() == []
    kept = glob.glob(path + ".corrompido-*")
    assert len(kept) == 1 and open(kept[0], "rb").read().startswith(b"isto nao e um banco")


def test_a_busy_database_is_never_set_aside(tmp_path, monkeypatch):
    path = old_db(tmp_path)

    def busy(self):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Store, "_prepare", busy)
    try:
        Store(path)
    except sqlite3.OperationalError:
        pass
    assert not glob.glob(path + ".corrompido-*")
