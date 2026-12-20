"""Acompanhar a conta aberta no navegador: o bot não tem a sessão, mas lê os frames pela porta de controle."""
import asyncio
import json

import pytest
from websockets.asyncio.server import serve

import browser_tap
import game_window
from config import AccountConfig, Settings
from connection import AccountConnection, State
from manager import AccountManager
from notify import DailyStats, Notifier

ACC = AccountConfig(index=3, nick="Misty", token="tok_" + "a" * 20, device_id="dev-12345678", proxy=None)
SET = Settings("wss://x.example", frozenset({4001}), [])


def frame_event(payload: str, request="1.1") -> str:
    return json.dumps({"method": "Network.webSocketFrameReceived",
                       "params": {"requestId": request, "response": {"opcode": 1, "payloadData": payload}}})


def test_frames_of_the_game_page_reach_the_connection():
    conn = AccountConnection(ACC, SET)
    conn.hold_for_browser()
    token = "novo_" + "d" * 20
    seen = []

    async def cdp(ws):
        first = json.loads(await ws.recv())
        seen.append(first["method"])
        await ws.send(json.dumps({"id": first["id"], "result": {}}))
        await ws.send(json.dumps({"method": "Page.loadEventFired", "params": {}}))       # outro evento: ignorado
        await ws.send(frame_event(json.dumps({"t": "sessao.renovada", "token": token})))
        await asyncio.sleep(0.2)

    async def go():
        async with serve(cdp, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]

            async def discover(_port):
                return f"ws://127.0.0.1:{port}/devtools/page/x"

            task = asyncio.create_task(browser_tap.follow(conn, port, discover=discover, retry_s=0.05))
            for _ in range(60):
                if conn.acc.token == token:
                    break
                await asyncio.sleep(0.05)
            conn.release_browser()                          # fechou a janela: o acompanhamento termina sozinho
            await asyncio.wait_for(task, 3)

    asyncio.run(go())
    assert seen[0] == "Network.enable" and conn.acc.token == token


def test_the_follower_tries_again_when_the_page_is_not_ready_yet():
    conn = AccountConnection(ACC, SET)
    conn.hold_for_browser()
    tries = []

    async def discover(_port):
        tries.append(1)
        if len(tries) < 3:
            raise OSError("ainda subindo")
        conn.release_browser()
        raise OSError("fechou")

    asyncio.run(asyncio.wait_for(browser_tap.follow(conn, 1, discover=discover, retry_s=0.01), 3))
    assert len(tries) == 3


@pytest.fixture
def manager(store, tmp_path):
    return AccountManager(store, Notifier(""), DailyStats(path=str(tmp_path / "d.json")))


def test_closing_the_window_with_the_x_gives_the_account_back_to_the_bot(manager, monkeypatch):
    conn = AccountConnection(ACC, SET)
    manager._conns[3] = conn
    conn.hold_for_browser()
    monkeypatch.setattr(game_window, "reap_ended", lambda: [3])
    manager.sweep_windows()
    assert not conn.on_browser                                # voltou sem esperar os minutos de pausa


def test_a_window_still_open_keeps_the_account_held(manager, monkeypatch):
    conn = AccountConnection(ACC, SET)
    manager._conns[3] = conn
    conn.hold_for_browser()
    monkeypatch.setattr(game_window, "reap_ended", lambda: [])
    manager.sweep_windows()
    assert conn.on_browser


def test_an_account_restarted_while_its_window_is_open_stays_with_the_window(manager, monkeypatch, store):
    acc_id = store.add_account({"nick": "Brock", "token": "t" * 24, "device_id": "d" * 12})
    monkeypatch.setattr(game_window, "is_open", lambda i: i == acc_id)

    async def go():
        manager._spawn(store.get_account(acc_id))
        conn = manager.get(acc_id)
        assert conn.on_browser
        await asyncio.sleep(0.05)
        await manager._stop(acc_id)

    asyncio.run(go())


def test_the_card_keeps_showing_the_account_as_online_while_the_window_is_open():
    import telemetry
    conn = AccountConnection(ACC, SET)
    conn.hold_for_browser()
    conn._set(State.BROWSER, "janela")
    snap = telemetry.account_snapshot(conn)
    assert snap["status"] == "online" and snap["reconnect"] is None


def test_the_card_carries_the_reconnect_notice_after_an_unexpected_drop():
    import telemetry
    conn = AccountConnection(ACC, SET)
    conn._set(State.ONLINE)
    conn._set(State.DISCONNECTED, "caiu", "O jogo encerrou a conexão.")
    snap = telemetry.account_snapshot(conn)
    assert snap["status"] == "offline" and "Misty" in snap["reconnect"]["text"]


# ------------------------------------------------- o bot continua jogando pela janela aberta
class FakeWs:
    def __init__(self):
        self.sent = []

    async def send(self, text):
        self.sent.append(json.loads(text))


def test_the_bot_keeps_driving_the_account_through_the_open_window():
    """Com a janela aberta a sessão é do navegador, mas os gerenciadores (bola, loja, hunt...) continuam ligados:
    eles mandam pela janela e podem ser vistos jogando ao vivo."""
    async def go():
        conn = AccountConnection(ACC, SET)
        conn.estado.update({"level": 30})
        conn.hold_for_browser()
        conn._set(State.BROWSER, "janela")
        assert conn.can_send is False                            # ainda sem ligação com a janela
        ws = FakeWs()
        await conn.attach_browser(ws)
        assert conn.can_send is True
        assert conn.hunt._ws is ws and conn.balls._ws is ws and conn.shop._ws is ws
        await conn.send_frame({"t": "centro.ir"})
        assert ws.sent == [{"t": "centro.ir"}]
        await conn.detach_browser(ws)
        assert conn.can_send is False
        assert conn.hunt._ws is None and conn.balls._ws is None and conn.shop._ws is None
        assert conn.state == State.BROWSER                        # o painel segue mostrando "aberta no navegador"

    asyncio.run(go())


def test_without_the_account_state_the_bot_does_not_drive_the_window():
    """Reiniciado com a janela já aberta, o bot não conhece a conta: não manda nada às cegas."""
    async def go():
        conn = AccountConnection(ACC, SET)
        conn.hold_for_browser()
        ws = FakeWs()
        await conn.attach_browser(ws)
        assert conn.can_send is False
        with pytest.raises(RuntimeError):
            await conn.send_frame({"t": "centro.ir"})
        await conn.detach_browser(ws)

    asyncio.run(go())


def test_the_automations_run_while_the_window_is_open_and_stop_when_it_closes():
    async def go():
        conn = AccountConnection(ACC, SET)
        conn.estado.update({"level": 30})
        conn.hold_for_browser()
        conn._set(State.BROWSER, "janela")
        await conn.attach_browser(FakeWs())
        assert conn._browser_tasks and all(not t.done() for t in conn._browser_tasks)
        tasks = list(conn._browser_tasks)
        conn.release_browser()
        await conn._wait_release()                                # a janela fechou: o bot volta e larga a janela
        assert conn.can_send is False and not conn._browser_tasks
        assert all(t.done() for t in tasks)

    asyncio.run(go())


def test_the_welcome_of_a_reloaded_window_refreshes_the_account_state():
    conn = AccountConnection(ACC, SET)
    conn.hold_for_browser()
    conn.tap_frame(json.dumps({"t": "welcome", "estado": {"level": 77, "gold": 5}, "hunts": [{"slug": "rattata"}],
                               "itensNossos": [{"id": 9, "name": "Pena"}]}))
    assert conn.estado["level"] == 77 and conn.hunts == [{"slug": "rattata"}] and 9 in conn.itens_nossos


def _cdp_game_page(port_box, calls, *, game_open=True):
    """Aba falsa: responde ao que o bot pergunta sobre o WebSocket do jogo e anota o que ele manda por ela."""
    async def cdp(ws):
        async for raw in ws:
            msg = json.loads(raw)
            m, i = msg["method"], msg["id"]
            calls.append(msg)
            if m == "Runtime.evaluate":
                res = {"result": {"objectId": "proto-1"}}
            elif m == "Runtime.queryObjects":
                res = {"objects": {"objectId": "list-1"}}
            elif m == "Runtime.callFunctionOn" and msg["params"]["objectId"] == "list-1":
                res = {"result": {"objectId": "sock-1"} if game_open else {"subtype": "null", "value": None}}
            elif m == "Runtime.callFunctionOn":
                res = {"result": {"type": "boolean", "value": True}}
            else:
                res = {}
            await ws.send(json.dumps({"id": i, "result": res}))
    return cdp


def test_frames_are_sent_through_the_websocket_of_the_game_page():
    conn = AccountConnection(ACC, SET)
    conn.estado.update({"level": 30})
    conn.hold_for_browser()
    conn._set(State.BROWSER, "janela")
    calls = []

    async def go():
        async with serve(_cdp_game_page(None, calls), "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]

            async def discover(_p):
                return f"ws://127.0.0.1:{port}/devtools/page/x"

            task = asyncio.create_task(browser_tap.follow(conn, port, discover=discover, retry_s=0.05))
            for _ in range(80):
                if conn.can_send:
                    break
                await asyncio.sleep(0.05)
            assert conn.can_send
            await conn.send_frame({"t": "ball.throw", "ballId": 4, "slot": 1})
            await conn.send_frame({"t": "ball.throw", "ballId": 4, "slot": 2})
            conn.release_browser()
            await asyncio.wait_for(task, 3)

    asyncio.run(go())
    sends = [c for c in calls if c["method"] == "Runtime.callFunctionOn" and c["params"]["objectId"] == "sock-1"]
    assert [json.loads(c["params"]["arguments"][0]["value"])["slot"] for c in sends] == [1, 2]
    # o soquete da página é achado uma vez só (varrer a memória a cada bola seria pesado)
    assert sum(1 for c in calls if c["method"] == "Runtime.queryObjects") == 1
    assert conn.can_send is False


def test_a_window_without_a_game_connection_refuses_to_send():
    conn = AccountConnection(ACC, SET)
    conn.estado.update({"level": 30})
    conn.hold_for_browser()
    conn._set(State.BROWSER, "janela")
    calls = []
    errors = []

    async def go():
        async with serve(_cdp_game_page(None, calls, game_open=False), "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]

            async def discover(_p):
                return f"ws://127.0.0.1:{port}/devtools/page/x"

            task = asyncio.create_task(browser_tap.follow(conn, port, discover=discover, retry_s=0.05))
            for _ in range(80):
                if conn.can_send:
                    break
                await asyncio.sleep(0.05)
            try:
                await conn.send_frame({"t": "centro.ir"})
            except Exception as e:  # noqa: BLE001
                errors.append(e)
            conn.release_browser()
            await asyncio.wait_for(task, 3)

    asyncio.run(go())
    assert errors and isinstance(errors[0], (ConnectionError, RuntimeError))


# ------------------------------------------ aprender os comandos que a própria janela manda ao jogo
def sent_event(payload: str) -> str:
    return json.dumps({"method": "Network.webSocketFrameSent",
                       "params": {"requestId": "1.1", "response": {"opcode": 1, "payloadData": payload}}})


def test_the_commands_the_window_sends_are_logged_once_per_type(caplog):
    import logging
    conn = AccountConnection(ACC, SET)
    conn.hold_for_browser()
    with caplog.at_level(logging.INFO, logger="conn"):
        conn.tap_sent(json.dumps({"t": "team.colocar", "pokemonId": 5, "slot": 3}))
        conn.tap_sent(json.dumps({"t": "team.colocar", "pokemonId": 6, "slot": 2}))
        conn.tap_sent(json.dumps({"t": "mochila.abrir", "semLadder": 1}))
        conn.tap_sent(json.dumps({"t": "ball.throw", "ballId": 4, "slot": 1}))          # do próprio bot: não registra
    lines = [r.getMessage() for r in caplog.records if "comando da janela" in r.getMessage()]
    assert len(lines) == 2                                         # uma linha por tipo de comando
    assert "team.colocar" in lines[0] and "pokemonId" in lines[0] and "slot" in lines[0]
    assert '"slot": 3' in lines[0]                                # comando de equipe: mostra o frame inteiro (sem segredos)
    assert "semLadder" in lines[1] and '"semLadder": 1' not in lines[1]                  # os outros: só os nomes dos campos


def test_the_login_frame_of_the_window_is_never_logged(caplog):
    import logging
    conn = AccountConnection(ACC, SET)
    with caplog.at_level(logging.DEBUG):
        conn.tap_sent(json.dumps({"t": "hello", "token": "segredo-do-token", "deviceId": "dev-1"}))
        conn.tap_sent("não é json")
    assert "segredo-do-token" not in caplog.text and "comando da janela" not in caplog.text


def test_the_follower_hands_sent_frames_to_the_connection():
    conn = AccountConnection(ACC, SET)
    conn.hold_for_browser()
    seen = []
    conn.tap_sent = lambda raw: seen.append(json.loads(raw))

    async def cdp(ws):
        first = json.loads(await ws.recv())
        await ws.send(json.dumps({"id": first["id"], "result": {}}))
        await ws.send(sent_event(json.dumps({"t": "team.colocar", "pokemonId": 5})))
        await asyncio.sleep(0.3)

    async def go():
        async with serve(cdp, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]

            async def discover(_p):
                return f"ws://127.0.0.1:{port}/devtools/page/x"

            task = asyncio.create_task(browser_tap.follow(conn, port, discover=discover, retry_s=0.05))
            for _ in range(60):
                if seen:
                    break
                await asyncio.sleep(0.05)
            conn.release_browser()
            await asyncio.wait_for(task, 3)

    asyncio.run(go())
    assert seen == [{"t": "team.colocar", "pokemonId": 5}]


def sent_event(payload: str) -> str:
    return json.dumps({"method": "Network.webSocketFrameSent", "params": {"requestId": "1.1", "response": {"opcode": 1, "payloadData": payload}}})


def test_only_the_users_surrender_counts_not_the_bots_own(store):
    """O anti-wipe também manda `centro.desistir` pela janela: esse não pode virar "pausa manual"."""
    from hunt_control import HuntControl
    conn = AccountConnection(ACC, SET)
    conn.control = HuntControl(conn, store)
    conn.hold_for_browser()
    surrender = json.dumps({"t": "centro.desistir"})
    paused = []

    async def cdp(ws):
        first = json.loads(await ws.recv())
        await ws.send(json.dumps({"id": first["id"], "result": {}}))
        # o bot pergunta pelo soquete do jogo e manda o frame dele
        for result in ({"result": {"objectId": "proto"}}, {"objects": {"objectId": "list"}},
                       {"result": {"objectId": "sock"}}, {"result": {"value": True}}):
            ask = json.loads(await ws.recv())
            await ws.send(json.dumps({"id": ask["id"], "result": result}))
        await ws.send(sent_event(surrender))                 # o eco do frame do bot
        await asyncio.sleep(0.2)
        paused.append(conn.control.paused)
        await ws.send(sent_event(surrender))                 # agora é a pessoa clicando em "Desistir"
        await asyncio.sleep(0.2)
        paused.append(conn.control.paused)

    async def go():
        async with serve(cdp, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]

            async def discover(_port):
                return f"ws://127.0.0.1:{port}/devtools/page/x"

            task = asyncio.create_task(browser_tap.follow(conn, port, discover=discover, retry_s=0.05))
            for _ in range(60):
                if conn._browser_ws is not None:
                    break
                await asyncio.sleep(0.05)
            await conn._browser_ws.send(surrender)
            for _ in range(60):
                if len(paused) == 2:
                    break
                await asyncio.sleep(0.05)
            conn.release_browser()
            await asyncio.wait_for(task, 3)

    asyncio.run(go())
    assert paused == [False, True]


def test_the_bot_follows_the_game_tab_even_with_other_tabs_open(monkeypatch):
    pages = [{"type": "page", "url": "https://api.ipify.org/?x=pokeidle.io", "webSocketDebuggerUrl": "ws://ip"},
             {"type": "page", "url": "https://pokeidle.io/app", "webSocketDebuggerUrl": "ws://jogo"}]
    monkeypatch.setattr(browser_tap.browser_session, "_get_json", lambda port, path: pages)
    assert asyncio.run(browser_tap.discover_page(1)) == "ws://jogo"
    monkeypatch.setattr(browser_tap.browser_session, "_get_json", lambda port, path: pages[:1])
    with pytest.raises(OSError):
        asyncio.run(browser_tap.discover_page(1))
