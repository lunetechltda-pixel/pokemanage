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
import json
import logging
import ssl
import threading
import time
from urllib.parse import quote, unquote, urlsplit

from python_socks import ProxyConnectionError, ProxyError, ProxyTimeoutError
from python_socks.async_.asyncio import Proxy

log = logging.getLogger("browser_proxy")

SUPPORTED = ("http", "socks4", "socks5", "socks5h")
CONNECT_TIMEOUT_S = 20
BUF = 64 * 1024
# Quem diz o IP de saída pelo proxy: (host, porta, caminho, TLS). O primeiro também diz o provedor; o segundo é reserva.
CHECK_ENDPOINTS = (("ipinfo.io", 443, "/json", True), ("api.ipify.org", 443, "/?format=json", True))
CHECK_TIMEOUT_S = 15.0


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


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> bool:
    """Copia numa direção até o EOF e então só avisa o outro lado (meio-fechamento): a resposta que ainda vem na
    direção contrária não pode ser cortada. False se a conexão caiu (reset): aí o túnel inteiro é derrubado."""
    try:
        while data := await reader.read(BUF):
            writer.write(data)
            await writer.drain()                          # contrapressão: não enche a memória se o destino é lento
        if writer.can_write_eof() and not writer.transport.is_closing():
            writer.write_eof()
        return True
    except (ConnectionError, OSError):
        return False
    except asyncio.CancelledError:
        raise


def _quiet_loop_errors(loop: asyncio.AbstractEventLoop, context: dict) -> None:
    """Reset de conexão ao fechar é rotina num relé (o navegador abandona abas); só o resto vai para o log."""
    if isinstance(context.get("exception"), (ConnectionError, OSError)):
        return
    loop.default_exception_handler(context)


def failure_reason(e: BaseException) -> tuple[str, str]:
    """(código, frase) de uma falha ao abrir o túnel. Nunca repete a mensagem da biblioteca (pode trazer o proxy)."""
    if isinstance(e, (ProxyTimeoutError, asyncio.TimeoutError, TimeoutError)):
        return "tempo", "Tempo esgotado ao falar com o proxy."
    if isinstance(e, ProxyConnectionError):
        return "conexao", "Não foi possível conectar ao proxy (confira o host e a porta)."
    if isinstance(e, ProxyError):
        if getattr(e, "error_code", None) == 407 or "auth" in str(e).lower():
            return "credenciais", "O proxy rejeitou o usuário ou a senha."
        return "recusado", "O proxy recusou a conexão."
    return "io", "Falha de leitura ou escrita pelo proxy."


async def _ask_ip(sock, host: str, path: str, tls: bool) -> dict:
    """GET simples por dentro do túnel já aberto; devolve o JSON da resposta."""
    reader, writer = await asyncio.open_connection(sock=sock, ssl=ssl.create_default_context() if tls else None,
                                                   server_hostname=host if tls else None)
    try:
        writer.write(f"GET {path} HTTP/1.1\r\nHost: {host}\r\nAccept: application/json\r\n"
                     "User-Agent: proxy-check\r\nConnection: close\r\n\r\n".encode())
        await writer.drain()
        raw = b""
        while len(raw) < BUF and (chunk := await reader.read(BUF)):
            raw += chunk
    finally:
        writer.close()
    head, _, body = raw.partition(b"\r\n\r\n")
    if b" 200" not in head.split(b"\r\n", 1)[0]:
        raise OSError("resposta sem sucesso")
    return json.loads(body[body.index(b"{"):body.rindex(b"}") + 1])


async def check(upstream_url: str, timeout: float = CHECK_TIMEOUT_S, endpoints=CHECK_ENDPOINTS) -> dict:
    """Abre um túnel CONNECT pelo proxy e descobre o IP de saída, a latência e o provedor."""
    result = {"ok": False, "ip": None, "latencyMs": None, "provider": None, "verdict": "io", "error": ""}
    for host, port, path, tls in endpoints:
        started = time.monotonic()
        try:
            sock = await Proxy.from_url(upstream_url).connect(dest_host=host, dest_port=port, timeout=timeout)
        except Exception as e:  # noqa: BLE001 - o túnel não abriu: o outro endereço daria no mesmo
            result["verdict"], result["error"] = failure_reason(e)
            return result
        result["latencyMs"] = round((time.monotonic() - started) * 1000)
        try:
            data = await asyncio.wait_for(_ask_ip(sock, host, path, tls), timeout)
            ip = str(data["ip"])
        except asyncio.TimeoutError:
            result["verdict"], result["error"] = "tempo", "Tempo esgotado esperando a resposta pelo proxy."
            continue
        except Exception:  # noqa: BLE001 - serviço fora do ar ou resposta estranha: tenta o próximo
            sock.close()
            result["verdict"], result["error"] = "io", "O túnel abriu, mas não consegui ler o IP de saída."
            continue
        result.update(ok=True, ip=ip, provider=data.get("org") or None, verdict="ok", error="")
        return result
    return result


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
        loop.set_exception_handler(_quiet_loop_errors)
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
            except Exception as e:  # noqa: BLE001 - só o código no log: a mensagem da biblioteca pode trazer o proxy
                code, _ = failure_reason(e)
                self.errors.append(type(e).__name__)
                log.warning("relé do proxy: o túnel para %s:%s falhou (%s)", host, port, code)
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
                return
            up_reader, up_writer = await asyncio.open_connection(sock=sock)
            try:
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
                pending = {asyncio.ensure_future(_pipe(reader, up_writer)), asyncio.ensure_future(_pipe(up_reader, writer))}
                while pending:
                    finished, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    if not all(t.result() for t in finished):       # reset: derruba os dois lados e não deixa pendurado
                        log.info("relé do proxy: o túnel para %s:%s caiu no meio", host, port)
                        writer.close()
                        up_writer.close()
            finally:
                up_writer.close()
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, asyncio.LimitOverrunError, ConnectionError, OSError):
            pass
        finally:
            try:
                writer.close()
            except Exception:  # noqa: BLE001
                pass


def chromium_args(port: int) -> tuple[str, ...]:
    """Só o relé local, e nada de vazar por outro caminho (WebRTC e UDP). HTTP/2 fica ligado: um navegador que só fala
    HTTP/1.1 destoa de um Chrome de verdade e o Cloudflare Turnstile reprova ("Falha na verificação")."""
    return (f"--proxy-server=http://127.0.0.1:{port}", "--disable-quic",
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp")
