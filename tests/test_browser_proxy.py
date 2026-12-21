"""Proxy da conta na janela do navegador: relé local por janela, login dentro do processo, nada de vazar o IP."""
import asyncio
import base64
import json

import pytest

import admin_api
import browser_proxy
import game_window
from test_admin_api import GOOD_JSON, H, client, post  # noqa: F401  (fixture: painel com um banco de teste)


# ------------------------------------------------------------------ formato
def test_url_keeps_the_login_and_maps_socks5h():
    url = browser_proxy.proxy_url({"scheme": "socks5h", "host": "h.exemplo", "port": 1080, "username": "u@x", "password": "p:w"})
    assert url == "socks5://u%40x:p%3Aw@h.exemplo:1080"
    assert browser_proxy.proxy_url({"scheme": "http", "host": "h", "port": 8080, "username": "", "password": ""}) == "http://h:8080"
    assert browser_proxy.label(url) == "socks5://h.exemplo:1080"                 # o log nunca leva o login


@pytest.mark.parametrize("scheme, why", [("https", "https"), ("ftp", "inválido")])
def test_formats_the_browser_cannot_use_are_refused_with_the_reason(scheme, why):
    with pytest.raises(browser_proxy.ProxyFormatError, match=why):
        browser_proxy.proxy_url({"scheme": scheme, "host": "h", "port": 1, "username": "", "password": ""})


def test_chromium_only_gets_the_local_relay():
    args = browser_proxy.chromium_args(4321)
    assert args[0] == "--proxy-server=http://127.0.0.1:4321" and not any("senha" in a for a in args)


# ------------------------------------------------------------------ o relé de verdade
async def _fake_http_proxy(seen: list):
    """Um proxy HTTP que exige login (como o do provedor) e liga o CONNECT a um servidor de eco."""
    want = "Basic " + base64.b64encode(b"user:secret").decode()

    async def handle(reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1")
        lines = head.split("\r\n")
        auth = next((l.split(": ", 1)[1] for l in lines if l.lower().startswith("proxy-authorization")), "")
        seen.append((lines[0], auth == want))
        if auth != want:
            writer.write(b"HTTP/1.1 407 Proxy Authentication Required\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        host, port = lines[0].split()[1].rsplit(":", 1)
        ur, uw = await asyncio.open_connection(host, int(port))
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await writer.drain()

        async def pipe(r, w):
            try:
                while data := await r.read(65536):
                    w.write(data)
                    await w.drain()
                if w.can_write_eof():
                    w.write_eof()                             # meio-fechamento: a outra direção segue aberta
            except Exception:  # noqa: BLE001
                pass

        await asyncio.gather(pipe(reader, uw), pipe(ur, writer))
        uw.close()
        writer.close()

    return await asyncio.start_server(handle, "127.0.0.1", 0)


async def _echo():
    async def handle(reader, writer):
        while data := await reader.read(4096):
            writer.write(data.upper())
            await writer.drain()
        writer.close()

    return await asyncio.start_server(handle, "127.0.0.1", 0)


def _through_relay(relay_port: int, target_port: int) -> bytes:
    async def go():
        r, w = await asyncio.open_connection("127.0.0.1", relay_port)
        w.write(f"CONNECT 127.0.0.1:{target_port} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        await w.drain()
        status = await r.readuntil(b"\r\n\r\n")
        assert status.startswith(b"HTTP/1.1 200")
        w.write(b"ola jogo")
        await w.drain()
        data = await asyncio.wait_for(r.read(100), 5)
        w.close()
        return data

    return asyncio.run(go())


def test_the_relay_carries_traffic_through_the_account_proxy_with_its_login():
    seen: list = []

    async def run():
        echo, proxy = await _echo(), await _fake_http_proxy(seen)
        eport, pport = echo.sockets[0].getsockname()[1], proxy.sockets[0].getsockname()[1]
        relay = browser_proxy.LocalRelay(f"http://user:secret@127.0.0.1:{pport}")
        rport = await asyncio.to_thread(relay.start)
        try:
            return await asyncio.to_thread(_through_relay, rport, eport)
        finally:
            await asyncio.to_thread(relay.stop)
            echo.close()
            proxy.close()

    assert asyncio.run(run()) == b"OLA JOGO"
    assert seen and seen[0][1] is True                       # o proxy recebeu o login certo; o navegador nunca o viu


def test_chromium_keeps_http2_so_cloudflare_sees_a_normal_browser():
    args = browser_proxy.chromium_args(4321)
    assert "--disable-http2" not in args                  # só HTTP/1.1 destoa de um Chrome de verdade (Turnstile reprova)
    assert "--disable-quic" in args and any(a.startswith("--force-webrtc-ip-handling-policy") for a in args)


def test_the_browser_does_not_announce_itself_as_automated():
    import browser_session
    args = browser_session.launch_args("brave.exe", "C:/perfil")
    assert "--disable-blink-features=AutomationControlled" in args   # a porta de controle põe navigator.webdriver=true


async def _serve_after_eof():
    """Servidor que só responde depois que o cliente terminou de enviar (como muitos servidores HTTP/1.0)."""
    async def handle(reader, writer):
        body = await reader.read()                           # até o EOF do cliente
        writer.write(b"FIM:" + body)
        await writer.drain()
        writer.close()

    return await asyncio.start_server(handle, "127.0.0.1", 0)


def test_the_relay_keeps_the_answer_after_the_client_half_closes():
    async def run():
        server = await _serve_after_eof()
        port = server.sockets[0].getsockname()[1]
        proxy = await _fake_http_proxy([])
        relay = browser_proxy.LocalRelay(f"http://user:secret@127.0.0.1:{proxy.sockets[0].getsockname()[1]}")
        rport = await asyncio.to_thread(relay.start)

        async def client():
            r, w = await asyncio.open_connection("127.0.0.1", rport)
            w.write(f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\n\r\n".encode())
            await r.readuntil(b"\r\n\r\n")
            w.write(b"abc")
            w.write_eof()                                     # terminei de enviar, mas ainda espero a resposta
            data = await asyncio.wait_for(r.read(), 5)
            w.close()
            return data

        try:
            return await client()
        finally:
            await asyncio.to_thread(relay.stop)
            server.close()
            proxy.close()

    assert asyncio.run(run()) == b"FIM:abc"


def test_the_relay_handles_many_tunnels_at_once_without_losing_bytes():
    payload = bytes(range(256)) * 4096                       # 1 MiB por túnel, nos dois sentidos

    async def echo_plain():
        async def handle(reader, writer):
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
            writer.close()

        return await asyncio.start_server(handle, "127.0.0.1", 0)

    async def run():
        echo, proxy = await echo_plain(), await _fake_http_proxy([])
        eport = echo.sockets[0].getsockname()[1]
        relay = browser_proxy.LocalRelay(f"http://user:secret@127.0.0.1:{proxy.sockets[0].getsockname()[1]}")
        rport = await asyncio.to_thread(relay.start)

        async def one():
            r, w = await asyncio.open_connection("127.0.0.1", rport)
            w.write(f"CONNECT 127.0.0.1:{eport} HTTP/1.1\r\n\r\n".encode())
            await r.readuntil(b"\r\n\r\n")

            async def send():
                w.write(payload)
                await w.drain()

            got, _ = await asyncio.gather(r.readexactly(len(payload)), send())
            w.close()
            return got == payload

        try:
            return await asyncio.wait_for(asyncio.gather(*(one() for _ in range(12))), 30)
        finally:
            await asyncio.to_thread(relay.stop)
            echo.close()
            proxy.close()

    assert all(asyncio.run(run()))


def test_a_failed_tunnel_is_logged_with_host_and_short_reason(caplog):
    relay = browser_proxy.LocalRelay("http://127.0.0.1:1")
    port = relay.start()
    try:
        async def ask():
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(b"CONNECT challenges.cloudflare.com:443 HTTP/1.1\r\n\r\n")
            await w.drain()
            await asyncio.wait_for(r.read(200), 25)
            w.close()

        with caplog.at_level("WARNING", logger="browser_proxy"):
            asyncio.run(ask())
        text = " ".join(m for m in caplog.messages)
        assert "challenges.cloudflare.com:443" in text and "conexao" in text and "127.0.0.1:1" not in text
    finally:
        relay.stop()


def test_the_relay_refuses_anything_but_connect_and_reports_a_dead_proxy():
    relay = browser_proxy.LocalRelay("http://127.0.0.1:1")     # nada escutando: o proxy "caiu"
    port = relay.start()
    try:
        async def ask(request: bytes) -> bytes:
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(request)
            await w.drain()
            data = await asyncio.wait_for(r.read(200), 25)
            w.close()
            return data

        assert (asyncio.run(ask(b"GET http://x/ HTTP/1.1\r\n\r\n"))).startswith(b"HTTP/1.1 405")
        assert (asyncio.run(ask(b"CONNECT 127.0.0.1:9 HTTP/1.1\r\n\r\n"))).startswith(b"HTTP/1.1 502")
        assert relay.errors                                     # o motivo fica guardado (só o tipo do erro)
    finally:
        relay.stop()


# ------------------------------------------------------------------ abrir a janela
def _local(client, monkeypatch, launched):
    monkeypatch.setattr(game_window, "launch", lambda *a, **k: launched.append((a, k)) or None)
    monkeypatch.setattr(admin_api, "LOOPBACK_CLIENTS", ("testclient",))


def test_a_window_for_an_account_with_proxy_gets_the_proxy_after_it_answers(client, monkeypatch):
    launched, probed = [], []

    async def fake_probe(cfg):
        probed.append(cfg.host)
        return "203.0.113.9"

    monkeypatch.setattr(admin_api, "probe_exit_ip", fake_probe)
    monkeypatch.setattr(admin_api.browser_choice, "executable", lambda store: "C:/b/brave.exe")
    _local(client, monkeypatch, launched)
    i = post(client, {"text": GOOD_JSON, "proxy": {"scheme": "socks5", "host": "px", "port": 1080,
                                                  "username": "u", "password": "p"}}).json()["account"]["numericId"]
    assert client.post(f"/api/accounts/{i}/open-game", headers=H).status_code == 200
    assert probed == ["px"] and launched[0][1] == {"proxy": "socks5://u:p@px:1080"}


def test_a_dead_proxy_keeps_the_window_closed_instead_of_using_your_ip(client, monkeypatch):
    launched = []

    async def dead(cfg):
        raise ConnectionError("recusou")

    monkeypatch.setattr(admin_api, "probe_exit_ip", dead)
    monkeypatch.setattr(admin_api.browser_choice, "executable", lambda store: "C:/b/brave.exe")
    _local(client, monkeypatch, launched)
    i = post(client, {"text": GOOD_JSON, "proxy": {"scheme": "http", "host": "px", "port": 8080,
                                                  "username": "u", "password": "SEGREDO"}}).json()["account"]["numericId"]
    r = client.post(f"/api/accounts/{i}/open-game", headers=H)
    assert r.status_code == 502 and "não respondeu" in r.json()["error"] and "SEGREDO" not in r.text
    assert launched == []


def test_with_proxy_the_app_window_is_not_an_option(client, monkeypatch):
    launched = []

    async def ok(cfg):
        return "1.2.3.4"

    monkeypatch.setattr(admin_api, "probe_exit_ip", ok)
    monkeypatch.setattr(admin_api.browser_choice, "executable", lambda store: None)
    _local(client, monkeypatch, launched)
    i = post(client, {"text": GOOD_JSON, "proxy": {"scheme": "http", "host": "px", "port": 8080}}).json()["account"]["numericId"]
    r = client.post(f"/api/accounts/{i}/open-game", headers=H)
    assert r.status_code == 400 and "navegador" in r.json()["error"] and launched == []


def test_https_proxy_is_refused_when_saving_with_a_clear_reason(client):
    r = post(client, {"text": GOOD_JSON, "proxy": {"scheme": "https", "host": "px", "port": 8080}})
    assert r.status_code == 400 and "https" in r.json()["error"] and "http" in r.json()["error"]


def test_the_payload_file_carries_the_proxy_only_when_there_is_one(monkeypatch, tmp_path):
    seen = {}

    class P:
        def __init__(self, cmd, **kw):
            seen["path"] = cmd[cmd.index("--in") + 1]

    monkeypatch.setattr(game_window.subprocess, "Popen", P)
    game_window.launch("Ash", "tok", "dev", "brave.exe", proxy="http://u:p@h:1")
    assert json.loads(open(seen["path"], encoding="utf-8").read())["proxy"] == "http://u:p@h:1"
    game_window.launch("Ash", "tok", "dev", "brave.exe")
    assert "proxy" not in json.loads(open(seen["path"], encoding="utf-8").read())
