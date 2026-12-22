import asyncio
import json

import pytest

import connection
from config import AccountConfig, Settings
from connection import AccountBlocked, AccountConnection, NetworkFull

ACC = AccountConfig(index=1, nick="Ash", token="tok_" + "a" * 20, device_id="dev-12345678", proxy=None)
SET = Settings("wss://x.example", frozenset({4001}), [])


class FakeWS:
    def __init__(self, frames):
        self._frames = frames

    def __aiter__(self):
        async def gen():
            for f in self._frames:
                yield json.dumps(f)
        return gen()


@pytest.fixture
def conn():
    return AccountConnection(ACC, SET)


@pytest.mark.parametrize("chave,kind", [
    ("auth.sessaoInvalida", "invalid"), ("auth.precisaLogin", "invalid"),
    ("auth.contaBanida", "banned"), ("auth.ipBanido", "net_banned"),
    ("auth.provedorBanido", "net_banned"), ("auth.contaExcluida", "deleted"),
    ("login.precisaNick", "needs_nick"),
])
def test_blocking_error_frames(conn, chave, kind):
    with pytest.raises(AccountBlocked) as e:
        conn._check_erro({"t": "erro", "chave": chave})
    assert e.value.kind == kind


def test_ban_reason_is_included(conn):
    with pytest.raises(AccountBlocked) as e:
        conn._check_erro({"t": "erro", "chave": "auth.contaBanida", "motivoBan": "uso de bug"})
    assert "uso de bug" in e.value.detail


def test_network_full_and_ignored_frames(conn):
    with pytest.raises(NetworkFull):
        conn._check_erro({"t": "erro", "chave": "login.limiteOnlineIp"})
    conn._check_erro({"t": "erro", "chave": "chat.espera"})  # erro de chat não bloqueia
    conn._check_erro({"t": "welcome"})
    conn._check_erro({})


def test_token_renewal_is_saved_and_used_in_next_hello(conn):
    seen = []
    conn.on_token_renewed = lambda i, t: seen.append((i, t))
    new = "novo_" + "b" * 20
    asyncio.run(conn._recv_loop(FakeWS([{"t": "sessao.renovada", "token": new}])))
    assert conn.acc.token == new and seen == [(1, new)]
    assert json.loads(conn._hello())["token"] == new


def test_error_frame_after_welcome_blocks(conn):
    with pytest.raises(AccountBlocked):
        asyncio.run(conn._recv_loop(FakeWS([{"t": "erro", "chave": "auth.contaBanida"}])))


def test_hello_shape():
    h = json.loads(connection.build_hello(ACC))
    assert h == {"t": "hello", "nick": "Ash", "token": ACC.token, "delta": 1, "dispositivo": "dev-12345678"}


def test_server_rare_item_notifies_once_per_gain(conn):
    sent = []
    conn.notifier = type("N", (), {"send": lambda self, *a, **k: sent.append((a, k))})()
    conn.itens_nossos = {70091: {"name": "Mystery Egg P2", "rare": True, "category": "special", "icon": "/img/egg.png"},
                         70050: {"name": "Pedra comum", "rare": True, "category": "stone"}}
    conn.estado["items"] = {"70091": 5, "70050": 1, "70000": 3}      # 70000 = Boss Token (não avisa)
    conn._rare_last = conn._rare_counts()
    conn._check_server_rares()
    assert sent == []                                                  # sem aumento: nada
    conn.estado["items"] = {"70091": 6, "70050": 9, "70000": 4}
    conn._check_server_rares()
    assert len(sent) == 1 and "1× Mystery Egg P2" in sent[0][0][1]
    assert sent[0][1]["thumbnail"].endswith("/img/egg.png")
    conn._check_server_rares()                                         # mesmo estado: não repete
    assert len(sent) == 1
    conn.estado["items"]["70091"] = 3                                  # gastar não avisa
    conn._check_server_rares()
    assert len(sent) == 1


class ClosableWS:
    def __init__(self):
        self.closed = None

    async def close(self, code=1000, reason=""):
        self.closed = (code, reason)


def test_frame_watchdog_reconnects_silent_session(conn, monkeypatch):
    """Sessão 'zumbi' (ping ok, nenhum frame do jogo com hunt ativa) é fechada para o supervisor reconectar."""
    monkeypatch.setattr(connection.config, "FRAME_CHECK_S", 0.01)
    monkeypatch.setattr(connection.config, "FRAME_SILENCE_S", 0.05)
    conn.estado["huntSlug"] = "larvitar"
    ws = ClosableWS()
    asyncio.run(asyncio.wait_for(conn._frame_watchdog(ws), 2))
    assert ws.closed and ws.closed[0] == 4000


def test_frame_watchdog_ignores_account_without_hunt(conn, monkeypatch):
    monkeypatch.setattr(connection.config, "FRAME_CHECK_S", 0.01)
    monkeypatch.setattr(connection.config, "FRAME_SILENCE_S", 0.05)
    ws = ClosableWS()
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(asyncio.wait_for(conn._frame_watchdog(ws), 0.3))
    assert ws.closed is None


def _alert_conn(monkeypatch, delay):
    monkeypatch.setattr(connection.config, "DOWN_ALERT_DELAY_S", delay)
    c = AccountConnection(ACC, SET)
    sent = []
    c.notifier = type("N", (), {"send": lambda self, *a, **k: sent.append(a[1])})()
    c._set(connection.State.ONLINE, "ok")
    return c, sent


def test_short_drop_does_not_alert(monkeypatch):
    """O jogo reinicia o servidor e a conta volta em segundos: sem 'Caiu'/'Voltou' no Discord."""
    async def go():
        c, sent = _alert_conn(monkeypatch, 0.2)
        c._set(connection.State.DISCONNECTED, "x", "erro")
        await asyncio.sleep(0.05)
        c._set(connection.State.ONLINE, "ok")
        await asyncio.sleep(0.3)
        return sent
    assert asyncio.run(go()) == []


def test_long_drop_alerts_down_and_back(monkeypatch):
    async def go():
        c, sent = _alert_conn(monkeypatch, 0.05)
        c._set(connection.State.DISCONNECTED, "x", "erro")
        await asyncio.sleep(0.2)
        c._set(connection.State.ONLINE, "ok")
        return sent
    assert asyncio.run(go()) == ["🔴 Caiu.", "🟢 Voltou ao ar."]


def test_block_alerts_immediately(monkeypatch):
    async def go():
        c, sent = _alert_conn(monkeypatch, 60)
        c._set(connection.State.BLOCKED, "x", "conta banida")
        return sent
    assert asyncio.run(go()) == ["🔴 Caiu."]


def test_reconnect_delay_is_immediate_only_after_a_working_session(conn, monkeypatch):
    """Caiu uma sessão que funcionava: volta na hora. Se a tentativa falha (manutenção), espera 10s entre as seguintes."""
    import time as _t
    conn._online_since = None                      # a tentativa nem chegou a ficar ONLINE
    assert conn._reconnect_delay() == connection.config.RECONNECT_DELAY == 10
    conn._online_since = _t.monotonic() - 60       # estava online há 1 min
    assert conn._reconnect_delay() == 0
    conn._online_since = _t.monotonic()            # caiu logo depois de conectar: não fica em laço apertado
    assert conn._reconnect_delay() == 10


def test_friendly_reasons_have_no_technical_codes():
    from websockets.frames import Close
    from websockets.exceptions import ConnectionClosedError
    restart = ConnectionClosedError(Close(1012, "reinicio"), Close(1012, "reinicio"), True)
    assert connection.friendly_reason(restart) == "O jogo reiniciou o servidor."
    cut = ConnectionClosedError(None, None, None)
    assert connection.friendly_reason(cut) == "A conexão com o jogo foi interrompida."
    assert "rede" in connection.friendly_reason(OSError("x"))
    for e in (restart, cut, OSError("x"), TimeoutError(), RuntimeError("x")):
        txt = connection.friendly_reason(e)
        assert "Error" not in txt and "1012" not in txt


def test_discord_payload_keeps_webhook_name():
    """O aviso não manda 'username': o Discord usa o nome e o avatar que o usuário configurou no webhook."""
    import notify
    n = notify.Notifier("https://discord.example/api/webhooks/1/x")
    n.send("Conta", "texto", notify.GREEN)
    payload = n._queue.get_nowait()
    assert "username" not in payload and payload["embeds"]


def test_external_login_wait_is_configurable():
    import config as cfg
    assert cfg.external_login_wait_s() == 300             # padrão: 5 min
    cfg.set_external_login_wait_min(12)
    assert cfg.external_login_wait_s() == 720
    cfg.set_external_login_wait_min("lixo")                # inválido volta ao padrão
    assert cfg.external_login_wait_s() == 300
    cfg.set_external_login_wait_min(0)                     # nunca menos de 1 min (evita martelar o login)
    assert cfg.external_login_wait_s() == 60
    cfg.set_external_login_wait_min(5)


# ---------------------------------------------------------------- navegador aberto, reconexão rápida e aviso
from connection import AuthRejected, State  # noqa: E402


def _fake_sessions(conn, monkeypatch, first=None):
    calls = []

    async def fake_session():
        calls.append(1)
        if len(calls) == 1 and first is not None:
            raise first
        raise asyncio.CancelledError

    monkeypatch.setattr(conn, "_session", fake_session)
    return calls


def test_with_the_browser_open_the_bot_does_not_take_the_account_back(conn, monkeypatch):
    calls = _fake_sessions(conn, monkeypatch)

    async def scenario():
        conn.hold_for_browser()
        task = asyncio.create_task(conn.run_forever())
        await asyncio.sleep(0.05)
        assert calls == [] and conn.state == State.BROWSER           # não reconecta: derrubaria a janela
        conn.release_browser()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert calls == [1]                                           # voltou na hora, sem esperar minutos

    asyncio.run(scenario())


def test_kicked_by_the_browser_the_bot_waits_for_it_instead_of_the_5_minute_pause(conn, monkeypatch):
    calls = _fake_sessions(conn, monkeypatch, first=AuthRejected("close code 4001 (login externo)"))

    async def scenario():
        task = asyncio.create_task(conn.run_forever())
        await asyncio.sleep(0.05)
        conn.hold_for_browser()                                       # o navegador abriu e tomou a conta
        await asyncio.sleep(0.05)
        assert calls == [1] and conn.state == State.BROWSER
        conn.release_browser()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert calls == [1, 1]

    asyncio.run(scenario())


def test_unexpected_external_login_is_retried_quickly_a_few_times_then_backs_off(conn, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(connection.time, "monotonic", lambda: now[0])
    waits = [conn._pause_wait(externo=True) for _ in range(connection.QUICK_RETRIES + 1)]
    assert waits[:-1] == [connection.QUICK_RETRY_S] * connection.QUICK_RETRIES
    assert waits[-1] == connection.config.external_login_wait_s()    # passou do limite: volta à espera configurada
    now[0] += connection.QUICK_WINDOW_S + 1
    assert conn._pause_wait(externo=True) == connection.QUICK_RETRY_S  # a janela passou: pode tentar rápido de novo


def test_other_pauses_keep_the_normal_wait(conn):
    assert conn._pause_wait(externo=False) == connection.config.COOLDOWN_SECONDS


def test_an_unexpected_drop_raises_a_30_second_notice(conn, monkeypatch):
    clock = [5000.0]
    monkeypatch.setattr(connection.time, "time", lambda: clock[0])
    conn._set(State.ONLINE)
    assert conn.reconnect_notice() is None
    conn._set(State.DISCONNECTED, "caiu", "O jogo encerrou a conexão.")
    notice = conn.reconnect_notice()
    assert notice and ACC.nick in notice["text"] and "auto-refresh" in notice["text"]
    assert notice["until"] == 5030 * 1000
    clock[0] += 29
    assert conn.reconnect_notice() is not None
    clock[0] += 2
    assert conn.reconnect_notice() is None                           # passaram os 30 s


def test_no_notice_when_the_browser_took_the_account(conn):
    conn._set(State.ONLINE)
    conn.hold_for_browser()
    conn._set(State.PAUSED_COOLDOWN, "x", "login externo")
    assert conn.reconnect_notice() is None


def test_no_notice_for_a_first_connection_that_never_worked(conn):
    conn._set(State.DISCONNECTED, "falhou", "sem rede")
    assert conn.reconnect_notice() is None


def test_frames_read_through_the_browser_feed_the_same_handlers(conn):
    conn.hold_for_browser()
    new = "novo_" + "c" * 20
    conn.tap_frame(json.dumps({"t": "sessao.renovada", "token": new}))
    assert conn.acc.token == new                                       # o token renovado no navegador não se perde
    conn.tap_frame("isto não é json")                                  # lixo é ignorado
    conn.tap_frame(json.dumps({"t": "erro", "chave": "auth.contaBanida"}))   # nem derruba nada: só a sessão própria bloqueia


def test_reconnect_backs_off_while_the_game_stays_down(conn, monkeypatch):
    """Jogo fora do ar por minutos: as contas param de bater a cada 10 s, com teto de 1 min, e voltam ao normal."""
    import time as _t
    monkeypatch.setattr(connection.random, "uniform", lambda a, b: 0.0)
    conn._online_since = None
    waits = [conn._reconnect_delay() for _ in range(8)]
    assert waits == [10, 10, 10, 20, 40, 60, 60, 60]
    conn._online_since = _t.monotonic() - 60       # voltou a ficar online e caiu de novo
    assert conn._reconnect_delay() == 0
    conn._online_since = None
    assert conn._reconnect_delay() == 10


def test_state_files_reach_the_disk_before_replacing_the_old_one(tmp_path, monkeypatch):
    """Sem isso, uma queda de energia deixa o arquivo vazio e o app "começa do zero"."""
    import os
    import notify
    import session_stats
    calls = []
    real = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (calls.append(fd), real(fd)))
    session_stats.SessionStore(str(tmp_path / "s.json")).save("acc1", 1.0, {})
    notify.DailyStats(str(tmp_path / "d.json")).save()
    assert len(calls) == 2
