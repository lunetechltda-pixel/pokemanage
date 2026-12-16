"""Proxy da conta também na janela do navegador (sem vazar o seu IP e sem misturar contas).

Por que um relé local: o Chromium não aceita usuário e senha de proxy na linha de comando e não fala SOCKS5 com
login. Já o bot fala com todos os formatos. Então cada janela sobe o SEU relé em 127.0.0.1, numa porta aleatória, e
o navegador usa só ele (`--proxy-server=http://127.0.0.1:porta`). O relé abre cada conexão pelo proxy da conta, com
o login dentro do processo: a senha não aparece na linha de comando nem em outra conta, e o relé morre com a janela.

Formatos aceitos (os mesmos do bot, via python-socks): `http` (túnel CONNECT, com ou sem login), `socks5` e `socks5h`
(com ou sem login; o nome é resolvido no proxy) e `socks4`. `https` não: o motor não fala TLS com o proxy.
O relé só atende CONNECT (o jogo é HTTPS e WebSocket seguro); qualquer outro pedido leva 405 e fica no log.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from urllib.parse import quote, unquote, urlsplit

from python_socks.async_.asyncio import Proxy

log = logging.getLogger("browser_proxy")

SUPPORTED = ("http", "socks4", "socks5", "socks5h")
CONNECT_TIMEOUT_S = 20
BUF = 64 * 1024


class ProxyFormatError(ValueError):
    """O proxy da conta não pode ser usado pela janela (a mensagem diz o porquê, sem credenciais)."""


def proxy_url(p: dict | object) -> str:
    """URL que o python-socks entende, a partir do dicionário da conta (ou de um ProxyConfig). Nunca logar."""
    get = (lambda k: p.get(k)) if isinstance(p, dict) else (lambda k: getattr(p, k, None))
    scheme = str(get("scheme") or "").strip().lower()
    if scheme == "https":
        raise ProxyFormatError("O proxy usa https://, que não é suportado. Use http://, socks5:// ou socks4://.")
    if scheme not in SUPPORTED:
        raise ProxyFormatError(f"Esquema de proxy inválido: {scheme or '(vazio)'}. Use http, socks5 ou socks4.")
    scheme = "socks5" if scheme == "socks5h" else scheme          # SOCKS5 do python-socks já resolve o nome no proxy
    user, pw = str(get("username") or ""), str(get("password") or "")
    auth = ""
    if user:
        auth = quote(user, safe="") + (":" + quote(pw, safe="") if pw else "") + "@"
    return f"{scheme}://{auth}{get('host')}:{get('port')}"


def label(url: str) -> str:
    """O proxy sem login, para o log."""
    u = urlsplit(url)
    return f"{u.scheme}://{u.hostname}:{u.port}"


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(BUF):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError, OSError):
        pass
    finally:
        try:
            writer.close()
        except Exception:  # noqa: BLE001
            pass


class LocalRelay:
    """Servidor local que repassa cada CONNECT do navegador pelo proxy da conta."""

    def __init__(self, upstream_url: str) -> None:
        self.upstream_url = upstream_url
        self.port = 0
        self.errors: list[str] = []          # o último motivo de falha ao abrir um túnel (sem credenciais)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._server: asyncio.AbstractServer | None = None
        self._ready = threading.Event()
        self._startup_error: BaseException | None = None

    # ------------------------------------------------------------ ciclo
    def start(self) -> int:
        self._thread = threading.Thread(target=self._run, name="browser-proxy", daemon=True)
        self._thread.start()
        if not self._ready.wait(10) or self._startup_error is not None:
            raise RuntimeError(f"não consegui subir o relé do proxy ({self._startup_error!r})")
        return self.port

    def stop(self) -> None:
        loop = self._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(3)

    def _run(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            self._server = loop.run_until_complete(asyncio.start_server(self._handle, "127.0.0.1", 0))
            self.port = self._server.sockets[0].getsockname()[1]
        except BaseException as e:  # noqa: BLE001
            self._startup_error = e
            self._ready.set()
            return
        self._ready.set()
        try:
            loop.run_forever()
        finally:
            self._server.close()
            for task in asyncio.all_tasks(loop):
                task.cancel()
            loop.run_until_complete(asyncio.sleep(0))
            loop.close()

    # ------------------------------------------------------------ um pedido do navegador
    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
            line = head.split(b"\r\n", 1)[0].decode("latin-1")
            parts = line.split()
            if len(parts) < 2 or parts[0].upper() != "CONNECT":
                log.warning("relé do proxy: pedido que não é CONNECT (%s) recusado", parts[0] if parts else "?")
                writer.write(b"HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
                return
            host, _, port = parts[1].rpartition(":")
            host = unquote(host.strip("[]"))
            try:
                sock = await Proxy.from_url(self.upstream_url).connect(dest_host=host, dest_port=int(port),
                                                                      timeout=CONNECT_TIMEOUT_S)
            except Exception as e:  # noqa: BLE001 - só o tipo no log: a mensagem pode trazer o proxy
                self.errors.append(type(e).__name__)
                log.warning("relé do proxy: o proxy não abriu o túnel para %s (%s)", host, type(e).__name__)
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
                return
            up_reader, up_writer = await asyncio.open_connection(sock=sock)
            writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            await writer.drain()
            await asyncio.gather(_pipe(reader, up_writer), _pipe(up_reader, writer))
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, asyncio.LimitOverrunError, ConnectionError, OSError):
            pass
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass


def chromium_args(port: int) -> tuple[str, ...]:
    """Só o relé local, e nada de vazar por outro caminho (WebRTC e DNS do sistema)."""
    return (f"--proxy-server=http://127.0.0.1:{port}",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp")
