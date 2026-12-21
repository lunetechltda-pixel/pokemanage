"""Persistência em SQLite: contas e configurações globais do painel.

Arquivo: $DATA_DIR/app.db (padrão: ./data/app.db ao lado do código). Guarda tokens e
senhas de proxy em texto puro, então o arquivo é criado com permissão restrita
(0600 em Linux/macOS). Não exponha a pasta de dados nem faça commit dela.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time

import config

log = logging.getLogger("store")

DEVICE_ID_RE = re.compile(r"^[a-zA-Z0-9-]{8,64}$")  # mesmo formato aceito pelo jogo

# Configurações globais: chave -> (padrão, é segredo)
SETTING_DEFAULTS: dict[str, str] = {
    "ws_url": config.DEFAULT_WS_URL,
    "discord_webhook": "",
    "report_hour": "0",
    "report_tz": "America/Sao_Paulo",
    "public_url": "",
    "sniper_enabled": "0",   # chave geral: sem ela ligada, nenhuma regra de compra automática roda
    "alert_sell": "1",       # Discord: item meu está bem acima da média (bom momento de vender)
    "alert_sell_pct": "30",  # quanto acima da média (%) para avisar
    "alert_sold": "1",       # Discord: um anúncio de uma das minhas contas foi vendido
    "external_login_wait_min": "5",   # min de espera antes de reconectar uma conta aberta em outro lugar
    "center_pause_min": "2",          # min de pausa da automação quando a pessoa clica em ir ao Centro Pokémon (0 desliga)
    "surrender_pause_min": "3",       # min sem caçar depois de "Desistir do combate" na janela do jogo (0 desliga)
    "economy_mode": "0",     # modo economia (bateria/dados): painel só recebe o que mudou, aba oculta em repouso, laços por evento
}
SECRET_SETTINGS = {"discord_webhook"}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nick TEXT NOT NULL,
    token TEXT NOT NULL,
    device_id TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    proxy_scheme TEXT, proxy_host TEXT, proxy_port INTEGER,
    proxy_user TEXT, proxy_pass TEXT,
    opts TEXT NOT NULL DEFAULT '{}',
    token_status TEXT NOT NULL DEFAULT 'unknown',
    token_detail TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ip_users (
    ip TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'user',
    created_at REAL NOT NULL,
    last_login REAL
);
CREATE TABLE IF NOT EXISTS session_ip (
    token_hash TEXT PRIMARY KEY,
    ip TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS market_favs (
    item_id INTEGER PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS market_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,            -- 'alert' | 'snipe'
    enabled INTEGER NOT NULL DEFAULT 1,
    spec TEXT NOT NULL,            -- JSON: alvo, moeda, preço máximo, filtros, conta, orçamento...
    spent REAL NOT NULL DEFAULT 0, -- gasto no dia (snipe)
    spent_day TEXT NOT NULL DEFAULT '',
    last_fire REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS price_history (
    ts INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    min_gold INTEGER, min_orb INTEGER,
    ads INTEGER NOT NULL, units INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_price_item ON price_history(item_id, ts);
CREATE TABLE IF NOT EXISTS market_sales (
    id INTEGER PRIMARY KEY,          -- id da venda no jogo (único e crescente)
    ts INTEGER NOT NULL,             -- ms
    kind TEXT NOT NULL,              -- item | pokemon
    moeda TEXT NOT NULL,             -- gold | orb
    price REAL NOT NULL,             -- valor total da venda
    qty INTEGER NOT NULL,
    name TEXT NOT NULL,
    species INTEGER,
    shiny INTEGER NOT NULL DEFAULT 0,
    iv INTEGER,
    level INTEGER,
    look INTEGER                     -- looktype do Pokémon (sprite)
);
CREATE INDEX IF NOT EXISTS idx_sales_ts ON market_sales(ts);
CREATE INDEX IF NOT EXISTS idx_sales_name ON market_sales(kind, moeda, name, ts);
CREATE TABLE IF NOT EXISTS market_rule_spend (
    rule_id INTEGER NOT NULL,
    account_id INTEGER NOT NULL,
    day TEXT NOT NULL,
    spent REAL NOT NULL DEFAULT 0,   -- gasto do dia desta conta nesta regra (o orçamento vale por conta)
    PRIMARY KEY (rule_id, account_id)
);
CREATE TABLE IF NOT EXISTS market_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    account_id INTEGER,
    rule_id INTEGER,
    status TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS item_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    account_id INTEGER NOT NULL,
    kind TEXT NOT NULL,              -- drop | anunciado | vendido | retornou | comprado | outro
    item_id INTEGER,
    name TEXT NOT NULL,
    qty INTEGER NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_item_log_acc ON item_log(account_id, id);
CREATE TABLE IF NOT EXISTS route_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    level INTEGER NOT NULL,
    slug TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_route_steps_account ON route_steps(account_id, position);
CREATE TABLE IF NOT EXISTS proxies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    label TEXT NOT NULL,
    scheme TEXT NOT NULL DEFAULT 'http',
    host TEXT NOT NULL,
    port INTEGER NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    password TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    last_check_at REAL,
    last_check_ok INTEGER,
    last_ip TEXT,
    last_latency_ms INTEGER,
    last_provider TEXT,
    last_verdict TEXT,
    last_error TEXT
);
"""

# Colunas acrescentadas depois da primeira versão: (tabela, coluna, tipo). Só soma, nunca apaga.
_NEW_COLUMNS = (("accounts", "proxy_id", "INTEGER"), ("accounts", "backup_proxy_id", "INTEGER"))
_PROXY_FIELDS = ("label", "scheme", "host", "port", "username", "password")


def data_dir() -> str:
    d = os.getenv("DATA_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    os.makedirs(d, exist_ok=True)
    return d


def new_device_id() -> str:
    import uuid
    return str(uuid.uuid4())


def mask(secret: str, keep: int = 4) -> str:
    """'abcdef123456' -> '…3456' (nunca devolve o segredo inteiro)."""
    if not secret:
        return ""
    return "…" + secret[-keep:] if len(secret) > keep * 2 else "…"


class Store:
    def __init__(self, path: str | None = None) -> None:
        self.path = path or os.path.join(data_dir(), "app.db")
        new = not os.path.exists(self.path)
        self._lock = threading.Lock()
        try:
            self._open()
        except sqlite3.DatabaseError as e:
            # Só arquivo estragado sai do caminho: banco ocupado ou disco com erro continuam parando o app.
            if not any(s in str(e) for s in ("not a database", "malformed")):
                raise
            self._set_aside(e)
            self._open()
        if new:
            try:
                os.chmod(self.path, 0o600)  # no Windows é ignorado
            except OSError:
                pass

    # ----------------------------------------------------------- abertura e conserto
    def _open(self) -> None:
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        try:
            with self._lock:
                self._prepare()
        except sqlite3.Error:
            self._db.close()
            raise

    def _prepare(self) -> None:
        """Cria o que falta. Banco antigo ganha as colunas antes dos índices, com uma cópia feita antes."""
        missing = self._missing_columns()
        if missing:
            self._backup()
            for table, definition in missing:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")
        self._db.executescript(_SCHEMA)
        for table, column, kind in _NEW_COLUMNS:
            if column not in [r[1] for r in self._db.execute(f"PRAGMA table_info({table})")]:
                self._db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
        self._db.commit()

    def _missing_columns(self) -> list[tuple[str, str]]:
        """(tabela, definição) das colunas que o esquema atual tem e o banco em disco não."""
        ref = sqlite3.connect(":memory:")
        try:
            ref.executescript(_SCHEMA)
            for table, column, kind in _NEW_COLUMNS:
                ref.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
            out = []
            for (table,) in ref.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
                have = {r[1] for r in self._db.execute(f"PRAGMA table_info({table})")}
                if not have:
                    continue                        # tabela inteira falta: o esquema cria
                for _, name, kind, notnull, default, pk in ref.execute(f"PRAGMA table_info({table})"):
                    if name in have or pk:
                        continue
                    if notnull and default is None:  # o SQLite exige um padrão para coluna obrigatória
                        default = "''" if kind == "TEXT" else "0"
                    definition = f"{name} {kind}" + (" NOT NULL" if notnull else "")
                    out.append((table, definition + (f" DEFAULT {default}" if default is not None else "")))
            return out
        finally:
            ref.close()

    def _backup(self) -> None:
        target = f"{self.path}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
        copy = sqlite3.connect(target)
        try:
            self._db.backup(copy)
        finally:
            copy.close()
        log.warning("banco antigo: cópia de segurança em %s antes de atualizar", target)

    def _set_aside(self, error: Exception) -> None:
        """Arquivo que não abre é renomeado (nunca apagado) e o app segue com um banco vazio."""
        mark = f".corrompido-{time.strftime('%Y%m%d-%H%M%S')}"
        os.replace(self.path, self.path + mark)
        for extra in ("-journal", "-wal", "-shm"):
            if os.path.exists(self.path + extra):
                os.replace(self.path + extra, self.path + mark + extra)
        log.error("banco ilegível (%s): o arquivo foi guardado em %s e um novo foi criado", error, self.path + mark)

    # ----------------------------------------------------------- contas
    def _row(self, r: sqlite3.Row, saved: dict[int, dict]) -> dict:
        proxy = None
        if r["proxy_host"]:
            proxy = {"scheme": r["proxy_scheme"] or "socks5", "host": r["proxy_host"],
                     "port": r["proxy_port"], "username": r["proxy_user"] or "",
                     "password": r["proxy_pass"] or "",
                     "label": (saved.get(r["proxy_id"]) or {}).get("label", "")}
        spare = saved.get(r["backup_proxy_id"])
        try:
            options = json.loads(r["opts"] or "{}")
        except ValueError:
            options = {}
        return {"id": r["id"], "nick": r["nick"], "token": r["token"], "device_id": r["device_id"],
                "enabled": bool(r["enabled"]), "proxy": proxy, "options": options,
                "proxy_id": r["proxy_id"] if proxy else None, "backup_proxy_id": r["backup_proxy_id"],
                "backup": {k: spare[k] for k in _PROXY_FIELDS} if spare else None,
                "token_status": r["token_status"], "token_detail": r["token_detail"],
                "created_at": r["created_at"]}

    def list_accounts(self) -> list[dict]:
        saved = {p["id"]: p for p in self.list_proxies()}
        with self._lock:
            rows = self._db.execute("SELECT * FROM accounts ORDER BY id").fetchall()
        return [self._row(r, saved) for r in rows]

    def get_account(self, acc_id: int) -> dict | None:
        saved = {p["id"]: p for p in self.list_proxies()}
        with self._lock:
            r = self._db.execute("SELECT * FROM accounts WHERE id=?", (acc_id,)).fetchone()
        return self._row(r, saved) if r else None

    def count_accounts(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]

    def resolve_proxy(self, changes: dict) -> dict:
        """Escolher um proxy salvo (`proxy_id`) copia os dados dele para a conta, que continua guardando o proxy que
        usa nas colunas de sempre. Proxy digitado à mão (`proxy`) solta o vínculo com o salvo."""
        if changes.get("proxy_id") is not None:
            saved = self.get_proxy(changes["proxy_id"])
            if saved is None:
                raise ValueError("Esse proxy não existe mais. Escolha outro.")
            return {**changes, "proxy": {k: saved[k] for k in _PROXY_FIELDS}}
        if "proxy_id" in changes:                      # "sem proxy"
            return {**changes, "proxy": changes.get("proxy")}
        return {**changes, "proxy_id": None} if "proxy" in changes else changes

    def add_account(self, d: dict, acc_id: int | None = None) -> int:
        d = self.resolve_proxy(d)
        p = d.get("proxy") or {}
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO accounts (id, nick, token, device_id, enabled, proxy_scheme, proxy_host,"
                " proxy_port, proxy_user, proxy_pass, opts, created_at, proxy_id, backup_proxy_id)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (acc_id, d["nick"], d["token"], d["device_id"], 1 if d.get("enabled", True) else 0,
                 p.get("scheme"), p.get("host"), p.get("port"), p.get("username"), p.get("password"),
                 json.dumps(d.get("options") or {}), time.time(), d.get("proxy_id"), d.get("backup_proxy_id")))
            self._db.commit()
            return int(cur.lastrowid)

    def update_account(self, acc_id: int, changes: dict) -> None:
        """Atualiza só as chaves presentes: nick, token, device_id, enabled, proxy (None limpa), options (mescla)."""
        changes = self.resolve_proxy(changes)
        cols: list[str] = []
        vals: list = []
        for k in ("nick", "token", "device_id", "proxy_id", "backup_proxy_id"):
            if k in changes:
                cols.append(f"{k}=?")
                vals.append(changes[k])
        if "enabled" in changes:
            cols.append("enabled=?")
            vals.append(1 if changes["enabled"] else 0)
        if "proxy" in changes:
            p = changes["proxy"] or {}
            for col, key in (("proxy_scheme", "scheme"), ("proxy_host", "host"), ("proxy_port", "port"),
                             ("proxy_user", "username"), ("proxy_pass", "password")):
                cols.append(f"{col}=?")
                vals.append(p.get(key))
        if "options" in changes:
            cur = self.get_account(acc_id)
            merged = {**(cur["options"] if cur else {}), **(changes["options"] or {})}
            cols.append("opts=?")
            vals.append(json.dumps(merged))
        if "token" in changes or "nick" in changes:
            cols += ["token_status=?", "token_detail=?"]
            vals += ["unknown", ""]
        if not cols:
            return
        with self._lock:
            self._db.execute(f"UPDATE accounts SET {', '.join(cols)} WHERE id=?", (*vals, acc_id))
            self._db.commit()

    def set_token(self, acc_id: int, token: str) -> None:
        """Token renovado pelo servidor (sessao.renovada): não zera o status."""
        with self._lock:
            self._db.execute("UPDATE accounts SET token=? WHERE id=?", (token, acc_id))
            self._db.commit()

    def set_token_status(self, acc_id: int, status: str, detail: str = "") -> None:
        with self._lock:
            self._db.execute("UPDATE accounts SET token_status=?, token_detail=? WHERE id=?",
                             (status, detail, acc_id))
            self._db.commit()

    def delete_account(self, acc_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM accounts WHERE id=?", (acc_id,))
            self._db.execute("DELETE FROM route_steps WHERE account_id=?", (acc_id,))
            self._db.execute("DELETE FROM settings WHERE key IN (?, ?)",
                             (f"route_enabled:{acc_id}", f"return_to_hunt:{acc_id}"))
            self._db.commit()

    # ----------------------------------------------------------- proxies salvos
    def list_proxies(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute("SELECT * FROM proxies ORDER BY id").fetchall()]

    def get_proxy(self, proxy_id: int) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM proxies WHERE id=?", (proxy_id,)).fetchone()
        return dict(r) if r else None

    def add_proxy(self, d: dict) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO proxies (label, scheme, host, port, username, password, created_at) VALUES (?,?,?,?,?,?,?)",
                (*(d.get(k, "") for k in _PROXY_FIELDS), time.time()))
            self._db.commit()
            return int(cur.lastrowid)

    def update_proxy(self, proxy_id: int, d: dict) -> list[int]:
        """Grava o proxy e leva os dados novos para quem o usa. Devolve as contas que precisam reconectar."""
        keys = [k for k in _PROXY_FIELDS if k in d]
        with self._lock:
            self._db.execute(f"UPDATE proxies SET {', '.join(k + '=?' for k in keys)} WHERE id=?",
                             (*(d[k] for k in keys), proxy_id))
            r = self._db.execute("SELECT scheme, host, port, username, password FROM proxies WHERE id=?",
                                 (proxy_id,)).fetchone()
            self._db.execute("UPDATE accounts SET proxy_scheme=?, proxy_host=?, proxy_port=?, proxy_user=?,"
                             " proxy_pass=? WHERE proxy_id=?", (*tuple(r), proxy_id))
            self._db.commit()
        return self.proxy_users(proxy_id)

    def proxy_users(self, proxy_id: int) -> list[int]:
        """Contas que usam o proxy, como principal ou reserva."""
        with self._lock:
            return [r[0] for r in self._db.execute(
                "SELECT id FROM accounts WHERE proxy_id=? OR backup_proxy_id=? ORDER BY id", (proxy_id, proxy_id))]

    def delete_proxy(self, proxy_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM proxies WHERE id=?", (proxy_id,))
            self._db.commit()

    def save_proxy_check(self, proxy_id: int, r: dict) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE proxies SET last_check_at=?, last_check_ok=?, last_ip=?, last_latency_ms=?, last_provider=?,"
                " last_verdict=?, last_error=? WHERE id=?",
                (time.time(), 1 if r.get("ok") else 0, r.get("ip"), r.get("latencyMs"), r.get("provider"),
                 r.get("verdict"), r.get("error"), proxy_id))
            self._db.commit()

    def import_proxy_seed(self, path: str) -> int:
        """Cadastra uma vez os proxies de um arquivo local (fora do repositório). Nunca importa senha: quem digita é
        o usuário, na tela. O que já foi oferecido não volta, mesmo que o usuário apague."""
        try:
            with open(path, encoding="utf-8") as f:
                items = json.load(f)
        except (OSError, ValueError):
            return 0
        done = set(json.loads(self.get_setting("proxy_seed_done") or "[]"))
        known = {(p["host"].lower(), p["port"], p["username"]) for p in self.list_proxies()}
        added = 0
        for it in items if isinstance(items, list) else []:
            try:
                d = {"label": str(it["label"])[:40], "scheme": str(it.get("scheme") or "http"),
                     "host": str(it["host"]).strip(), "port": int(it["port"]),
                     "username": str(it.get("username") or ""), "password": ""}
            except (TypeError, KeyError, ValueError):
                continue
            key = f"{d['host'].lower()}:{d['port']}:{d['username']}"
            if key not in done and (d["host"].lower(), d["port"], d["username"]) not in known:
                self.add_proxy(d)
                added += 1
            done.add(key)
        self.set_setting("proxy_seed_done", json.dumps(sorted(done)))
        return added

    # ----------------------------------------------------------- rota de evolução
    def list_route(self, account_id: int) -> list[dict]:
        """Degraus da rota da conta, em ordem: {id, account_id, position, level, slug, done}."""
        with self._lock:
            rows = self._db.execute(
                "SELECT id, account_id, position, level, slug, done FROM route_steps "
                "WHERE account_id=? ORDER BY position", (account_id,)).fetchall()
        return [{**dict(r), "done": bool(r["done"])} for r in rows]

    def set_route(self, account_id: int, steps: list[dict]) -> None:
        """Troca a rota inteira da conta; todos os degraus entram como não feitos."""
        with self._lock:
            self._db.execute("DELETE FROM route_steps WHERE account_id=?", (account_id,))
            self._db.executemany(
                "INSERT INTO route_steps(account_id, position, level, slug, done) VALUES (?, ?, ?, ?, 0)",
                [(account_id, i, int(st["level"]), str(st["slug"])) for i, st in enumerate(steps)])
            self._db.commit()

    def mark_route_done(self, step_ids: list[int]) -> None:
        if not step_ids:
            return
        with self._lock:
            self._db.executemany("UPDATE route_steps SET done=1 WHERE id=?", [(i,) for i in step_ids])
            self._db.commit()

    def get_flag(self, key: str) -> bool:
        with self._lock:
            r = self._db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return bool(r) and r["value"] == "1"

    def set_flag(self, key: str, on: bool) -> None:
        self.set_setting(key, "1" if on else "0")

    # ----------------------------------------------------------- configurações
    def get_setting(self, key: str) -> str:
        with self._lock:
            r = self._db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return r["value"] if r else SETTING_DEFAULTS.get(key, "")

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO settings(key, value) VALUES(?, ?) "
                             "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
            self._db.commit()

    def all_settings(self) -> dict[str, str]:
        return {k: self.get_setting(k) for k in SETTING_DEFAULTS}

    # ----------------------------------------------------------- sessões do painel
    def add_session(self, token_hash: str, expires: float, ip: str | None = None) -> None:
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))
            self._db.execute("DELETE FROM session_ip WHERE token_hash NOT IN (SELECT token_hash FROM sessions)")
            self._db.execute("INSERT OR REPLACE INTO sessions(token_hash, expires) VALUES(?, ?)",
                             (token_hash, expires))
            if ip:
                self._db.execute("INSERT OR REPLACE INTO session_ip(token_hash, ip) VALUES(?, ?)", (token_hash, ip))
            self._db.commit()

    # ----------------------------------------------------------- usuários por IP (login do painel)
    def ip_user(self, ip: str) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM ip_users WHERE ip=?", (ip,)).fetchone()
        return dict(r) if r else None

    def ip_users(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM ip_users ORDER BY created_at, ip").fetchall()
        return [dict(r) for r in rows]

    def ip_user_add(self, ip: str, password_hash: str, role: str = "user") -> None:
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO ip_users(ip, password_hash, role, created_at) VALUES(?, ?, ?, ?)",
                             (ip, password_hash, role, time.time()))
            self._db.commit()

    def ip_user_set_hash(self, ip: str, password_hash: str) -> None:
        with self._lock:
            self._db.execute("UPDATE ip_users SET password_hash=? WHERE ip=?", (password_hash, ip))
            self._db.commit()

    def ip_user_touch(self, ip: str) -> None:
        with self._lock:
            self._db.execute("UPDATE ip_users SET last_login=? WHERE ip=?", (time.time(), ip))
            self._db.commit()

    def delete_sessions_of_ip(self, ip: str) -> None:
        """Encerra todas as sessões abertas por esse IP (depois de um reset de senha)."""
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE token_hash IN (SELECT token_hash FROM session_ip WHERE ip=?)", (ip,))
            self._db.execute("DELETE FROM session_ip WHERE ip=?", (ip,))
            self._db.commit()

    def session_valid(self, token_hash: str) -> bool:
        with self._lock:
            r = self._db.execute("SELECT expires FROM sessions WHERE token_hash=?", (token_hash,)).fetchone()
        return bool(r) and r["expires"] > time.time()

    def delete_session(self, token_hash: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
            self._db.commit()

    def clear_sessions(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM sessions")
            self._db.commit()

    # ----------------------------------------------------------- mercado
    def market_favs(self) -> list[int]:
        with self._lock:
            return [r[0] for r in self._db.execute("SELECT item_id FROM market_favs ORDER BY item_id")]

    def set_market_fav(self, item_id: int, on: bool) -> None:
        with self._lock:
            if on:
                self._db.execute("INSERT OR IGNORE INTO market_favs(item_id) VALUES(?)", (item_id,))
            else:
                self._db.execute("DELETE FROM market_favs WHERE item_id=?", (item_id,))
            self._db.commit()

    @staticmethod
    def _rule(r: sqlite3.Row) -> dict:
        try:
            spec = json.loads(r["spec"] or "{}")
        except ValueError:
            spec = {}
        return {"id": r["id"], "kind": r["kind"], "enabled": bool(r["enabled"]), "spec": spec,
                "spent": r["spent"], "spent_day": r["spent_day"], "last_fire": r["last_fire"],
                "created_at": r["created_at"]}

    def list_rules(self, kind: str | None = None) -> list[dict]:
        with self._lock:
            if kind:
                rows = self._db.execute("SELECT * FROM market_rules WHERE kind=? ORDER BY id", (kind,)).fetchall()
            else:
                rows = self._db.execute("SELECT * FROM market_rules ORDER BY id").fetchall()
        return [self._rule(r) for r in rows]

    def get_rule(self, rule_id: int) -> dict | None:
        with self._lock:
            r = self._db.execute("SELECT * FROM market_rules WHERE id=?", (rule_id,)).fetchone()
        return self._rule(r) if r else None

    def add_rule(self, kind: str, spec: dict, enabled: bool = True) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO market_rules(kind, enabled, spec, created_at) VALUES(?,?,?,?)",
                (kind, 1 if enabled else 0, json.dumps(spec), time.time()))
            self._db.commit()
            return int(cur.lastrowid)

    def update_rule(self, rule_id: int, *, spec: dict | None = None, enabled: bool | None = None) -> None:
        cols, vals = [], []
        if spec is not None:
            cols.append("spec=?")
            vals.append(json.dumps(spec))
        if enabled is not None:
            cols.append("enabled=?")
            vals.append(1 if enabled else 0)
        if not cols:
            return
        with self._lock:
            self._db.execute(f"UPDATE market_rules SET {', '.join(cols)} WHERE id=?", (*vals, rule_id))
            self._db.commit()

    def delete_rule(self, rule_id: int) -> None:
        with self._lock:
            self._db.execute("DELETE FROM market_rules WHERE id=?", (rule_id,))
            self._db.execute("DELETE FROM market_rule_spend WHERE rule_id=?", (rule_id,))
            self._db.commit()

    def rule_spent(self, rule_id: int, day: str) -> float:
        """Gasto do dia da regra (zera sozinho quando o dia vira)."""
        with self._lock:
            r = self._db.execute("SELECT spent, spent_day FROM market_rules WHERE id=?", (rule_id,)).fetchone()
        return float(r["spent"]) if r and r["spent_day"] == day else 0.0

    def account_spent(self, rule_id: int, account_id: int, day: str) -> float:
        """Gasto do dia de UMA conta numa regra (o orçamento diário vale por conta)."""
        with self._lock:
            r = self._db.execute("SELECT spent, day FROM market_rule_spend WHERE rule_id=? AND account_id=?",
                                 (rule_id, account_id)).fetchone()
        return float(r["spent"]) if r and r["day"] == day else 0.0

    def add_rule_spent(self, rule_id: int, day: str, amount: float, account_id: int | None = None) -> None:
        if account_id is not None:
            base = self.account_spent(rule_id, account_id, day)
            with self._lock:
                self._db.execute("INSERT INTO market_rule_spend(rule_id, account_id, day, spent) VALUES(?,?,?,?) "
                                 "ON CONFLICT(rule_id, account_id) DO UPDATE SET day=excluded.day, spent=excluded.spent",
                                 (rule_id, account_id, day, base + amount))
                self._db.commit()
        with self._lock:
            r = self._db.execute("SELECT spent, spent_day FROM market_rules WHERE id=?", (rule_id,)).fetchone()
            if not r:
                return
            base = float(r["spent"]) if r["spent_day"] == day else 0.0
            self._db.execute("UPDATE market_rules SET spent=?, spent_day=? WHERE id=?", (base + amount, day, rule_id))
            self._db.commit()

    def touch_rule(self, rule_id: int) -> None:
        with self._lock:
            self._db.execute("UPDATE market_rules SET last_fire=? WHERE id=?", (time.time(), rule_id))
            self._db.commit()

    def add_price_snapshot(self, ts: int, rows: list[tuple]) -> None:
        """rows: (item_id, min_gold, min_orb, anuncios, unidades). Poda o que passa de 45 dias."""
        with self._lock:
            self._db.executemany(
                "INSERT INTO price_history(ts, item_id, min_gold, min_orb, ads, units) VALUES(?,?,?,?,?,?)",
                [(ts, *r) for r in rows])
            self._db.execute("DELETE FROM price_history WHERE ts < ?", (ts - 45 * 86400 * 1000,))
            self._db.commit()

    def price_history(self, item_id: int, since_ms: int) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT ts, min_gold, min_orb, ads, units FROM price_history WHERE item_id=? AND ts>=? ORDER BY ts",
                (item_id, since_ms)).fetchall()
        return [{"ts": r["ts"], "minGold": r["min_gold"], "minOrb": r["min_orb"],
                 "ads": r["ads"], "units": r["units"]} for r in rows]

    def last_price_snapshot_ts(self) -> int:
        with self._lock:
            r = self._db.execute("SELECT MAX(ts) FROM price_history").fetchone()
        return int(r[0] or 0)

    # ----------------------------------------------------------- vendas do servidor (análise do mercado)
    SALES_KEEP_DAYS = 60

    def last_sale_id(self) -> int:
        with self._lock:
            r = self._db.execute("SELECT MAX(id) FROM market_sales").fetchone()
        return int(r[0] or 0)

    def add_sales(self, rows: list[tuple]) -> int:
        """rows: (id, ts, kind, moeda, price, qty, name, species, shiny, iv, level, look). Ignora ids já gravados."""
        if not rows:
            return 0
        with self._lock:
            before = self._db.total_changes
            self._db.executemany(
                "INSERT OR IGNORE INTO market_sales(id, ts, kind, moeda, price, qty, name, species, shiny, iv, level, look) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            added = self._db.total_changes - before
            self._db.execute("DELETE FROM market_sales WHERE ts < ?",
                             (int(time.time() * 1000) - self.SALES_KEEP_DAYS * 86_400_000,))
            self._db.commit()
        return added

    def sales_query(self, sql: str, params: dict) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, params).fetchall()

    def add_market_log(self, account_id: int | None, rule_id: int | None, status: str, text: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO market_log(ts, account_id, rule_id, status, text) VALUES(?,?,?,?,?)",
                             (time.time(), account_id, rule_id, status, text[:500]))
            self._db.execute(
                "DELETE FROM market_log WHERE id NOT IN (SELECT id FROM market_log ORDER BY id DESC LIMIT 300)")
            self._db.commit()

    def market_log(self, limit: int = 100) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM market_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{"id": r["id"], "ts": r["ts"], "accountId": r["account_id"], "ruleId": r["rule_id"],
                 "status": r["status"], "text": r["text"]} for r in rows]

    # ----------------------------------------------------------- histórico de itens (aba Inventário)
    ITEM_LOG_KEEP = 1500        # por conta

    def add_item_log(self, account_id: int, kind: str, item_id: int | None, name: str, qty: int, text: str,
                     ts: float | None = None) -> None:
        with self._lock:
            self._db.execute("INSERT INTO item_log(ts, account_id, kind, item_id, name, qty, text) VALUES(?,?,?,?,?,?,?)",
                             (time.time() if ts is None else ts, account_id, kind, item_id, name[:120], int(qty), text[:300]))
            self._db.execute(
                "DELETE FROM item_log WHERE account_id=? AND id NOT IN "
                "(SELECT id FROM item_log WHERE account_id=? ORDER BY id DESC LIMIT ?)",
                (account_id, account_id, self.ITEM_LOG_KEEP))
            self._db.commit()

    def item_log(self, account_id: int | None = None, limit: int = 200, item_id: int | None = None) -> list[dict]:
        sql, args = "SELECT * FROM item_log WHERE 1=1", []
        if account_id is not None:
            sql += " AND account_id=?"
            args.append(account_id)
        if item_id is not None:
            sql += " AND item_id=?"
            args.append(item_id)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(max(1, min(int(limit), 1000)))
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [{"id": r["id"], "ts": r["ts"], "accountId": r["account_id"], "kind": r["kind"], "itemId": r["item_id"],
                 "name": r["name"], "qty": r["qty"], "text": r["text"]} for r in rows]

    def item_open_listed(self, account_id: int, item_id: int, max_age_s: float) -> int:
        """Unidades anunciadas sem desfecho: anunciado − vendido − retornou, olhando só os últimos `max_age_s`."""
        with self._lock:
            rows = self._db.execute(
                "SELECT kind, SUM(qty) AS n FROM item_log WHERE account_id=? AND item_id=? AND ts>=? "
                "AND kind IN ('anunciado','vendido','retornou') GROUP BY kind",
                (account_id, item_id, time.time() - max_age_s)).fetchall()
        n = {r["kind"]: r["n"] or 0 for r in rows}
        return max(0, n.get("anunciado", 0) - n.get("vendido", 0) - n.get("retornou", 0))

    # ----------------------------------------------------------- migração do .env
    def import_env_once(self) -> int:
        """Na 1ª execução com banco vazio, importa ACC1..ACC4 e WS_URL/webhook/etc. do ambiente."""
        if self.get_setting("env_imported") == "1":
            return 0
        n = 0
        if self.count_accounts() == 0:
            for acc in config.load_env_accounts():
                self.add_account(acc, acc_id=acc["id"])  # preserva o id (acc1..acc4)
                n += 1
        for env_key, key in (("WS_URL", "ws_url"), ("DISCORD_WEBHOOK_URL", "discord_webhook"),
                             ("DAILY_REPORT_HOUR", "report_hour"), ("REPORT_TZ", "report_tz"),
                             ("PUBLIC_URL", "public_url")):
            val = os.getenv(env_key, "").strip()
            if val and not val.startswith("wss://CHANGE_ME"):
                self.set_setting(key, val.rstrip("/") if key == "public_url" else val)
        self.set_setting("env_imported", "1")
        if n:
            log.info("%d conta(s) importada(s) do .env para o banco", n)
        return n
