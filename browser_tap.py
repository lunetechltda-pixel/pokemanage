"""Acompanha a conta enquanto ela está aberta numa janela do navegador, e continua jogando por ela.

O jogo só aceita uma sessão por conta: com a janela aberta, o bot não tem conexão própria. A janela é um
Chrome/Brave/Edge com porta de controle local (a mesma que grava a sessão). Por ela o bot:
  * "escuta" os frames que o jogo manda à página (Network.webSocketFrameReceived), alimentando os mesmos
    contadores de XP, ouro e itens;
  * manda os seus comandos (jogar bola, comprar, trocar de hunt...) pelo WebSocket que a própria página abriu
    com o jogo (Runtime.callFunctionOn), como se fosse a página. Assim a automação não para ao abrir a janela
    e dá para vê-la jogando ao vivo.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from urllib.parse import urlparse

import websockets

import browser_session
import game_window

log = logging.getLogger("tap")


async def discover_page(port: int) -> str:
    """Endereço de controle da aba do jogo (o navegador pode demorar a listá-la)."""
    targets = await asyncio.to_thread(browser_session._get_json, port, "/json/list")
    host = urlparse(game_window.GAME_URL).netloc
    for target in targets:                      # a janela é um navegador comum: pode ter outras abas
        if (target.get("type") == "page" and target.get("webSocketDebuggerUrl")
                and urlparse(str(target.get("url") or "")).netloc == host):
            return target["webSocketDebuggerUrl"]
    raise OSError("a aba do jogo não está aberta")


SEND_TIMEOUT_S = 10
ECHO_WINDOW_S = 15      # o eco de um frame nosso chega logo; depois disso não casa mais

_FIND_SOCKET = """function(host) {
  const open = this.filter((w) => w.readyState === 1 && (!host || String(w.url).includes(host)));
  return open.length ? open[open.length - 1] : null;
}"""
_SEND_FRAME = "function(text) { if (this.readyState !== 1) return false; this.send(text); return true; }"


class CdpLink:
    """Porta de controle de uma aba: responde às perguntas do bot e entrega frames ao WebSocket da página.
    Tem `send(texto)`, como o WebSocket que os gerenciadores esperam."""

    def __init__(self, ws, host: str = "") -> None:
        self._ws = ws
        self._host = host
        self._next = 100
        self._pending: dict[int, asyncio.Future] = {}
        self._socket_id: str | None = None     # a página tem um soquete do jogo: achado uma vez, reaproveitado
        # Frames que o BOT mandou pela página: a janela também os "vê sair", e eles não podem contar como
        # cliques da pessoa (ex.: o "desistir" do anti-wipe não vira pausa manual).
        self._own: deque[tuple[float, str]] = deque(maxlen=200)

    def consume_own(self, text: str) -> bool:
        """True (uma vez por envio) se `text` é um frame que o próprio bot mandou."""
        cut = time.monotonic() - ECHO_WINDOW_S
        while self._own and self._own[0][0] < cut:
            self._own.popleft()
        for i, (_, sent) in enumerate(self._own):
            if sent == text:
                del self._own[i]
                return True
        return False

    def feed(self, event: dict) -> bool:
        """Resposta a uma pergunta nossa (traz `id`): entrega a quem espera. True se era uma resposta."""
        fut = self._pending.pop(event.get("id"), None)
        if fut is None:
            return False
        if not fut.done():
            fut.set_result(event)
        return True

    def close(self) -> None:
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(ConnectionError("a janela fechou"))
        self._pending.clear()

    async def call(self, method: str, params: dict) -> dict:
        self._next += 1
        fut = asyncio.get_running_loop().create_future()
        self._pending[self._next] = fut
        await self._ws.send(json.dumps({"id": self._next, "method": method, "params": params}))
        try:
            event = await asyncio.wait_for(fut, SEND_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise ConnectionError("a janela não respondeu") from None
        if event.get("error"):
            raise ConnectionError(str(event["error"].get("message") or "erro da janela"))
        return event.get("result") or {}

    async def _find_socket(self) -> str:
        proto = (await self.call("Runtime.evaluate", {"expression": "WebSocket.prototype"}))["result"]["objectId"]
        found = (await self.call("Runtime.queryObjects", {"prototypeObjectId": proto}))["objects"]["objectId"]
        res = (await self.call("Runtime.callFunctionOn", {
            "objectId": found, "functionDeclaration": _FIND_SOCKET, "arguments": [{"value": self._host}]}))["result"]
        if not res.get("objectId"):
            raise ConnectionError("a janela ainda não tem conexão aberta com o jogo")
        return res["objectId"]

    async def send(self, text: str) -> None:
        entry = (time.monotonic(), text)
        self._own.append(entry)             # antes de mandar: o eco pode chegar antes da resposta
        try:
            await self._send_to_page(text)
        except BaseException:
            if entry in self._own:
                self._own.remove(entry)
            raise

    async def _send_to_page(self, text: str) -> None:
        for _ in range(2):
            if self._socket_id is None:
                self._socket_id = await self._find_socket()
            try:
                res = await self.call("Runtime.callFunctionOn", {
                    "objectId": self._socket_id, "functionDeclaration": _SEND_FRAME,
                    "arguments": [{"value": text}], "returnByValue": True})
                if (res.get("result") or {}).get("value") is True:
                    return
            except ConnectionError:
                pass
            self._socket_id = None          # a página trocou de conexão (recarregou): acha de novo
        raise ConnectionError("a janela não tem conexão aberta com o jogo")


async def _listen(conn, ws_url: str) -> None:
    async with websockets.connect(ws_url, proxy=None, max_size=None) as ws:
        link = CdpLink(ws, urlparse(conn.settings.ws_url).hostname or "")
        await ws.send(json.dumps({"id": 1, "method": "Network.enable"}))
        await conn.attach_browser(link)

        async def read() -> None:
            async for raw in ws:
                try:
                    event = json.loads(raw)
                except ValueError:
                    continue
                if "id" in event:
                    link.feed(event)
                    continue
                method = event.get("method")
                if method not in ("Network.webSocketFrameReceived", "Network.webSocketFrameSent"):
                    continue
                data = ((event.get("params") or {}).get("response") or {}).get("payloadData")
                if not isinstance(data, str):
                    continue
                if method.endswith("Received"):
                    conn.tap_frame(data)
                elif not link.consume_own(data):
                    conn.tap_sent(data)

        reader = asyncio.create_task(read())
        released = asyncio.create_task(conn._released.wait())       # a janela fechou: não precisa esperar a porta cair
        try:
            await asyncio.wait({reader, released}, return_when=asyncio.FIRST_COMPLETED)
            if reader.done() and not reader.cancelled():
                reader.result()                                     # repassa o erro de leitura, se houve
        finally:
            for task in (reader, released):
                task.cancel()
            await asyncio.gather(reader, released, return_exceptions=True)
            link.close()
            await conn.detach_browser(link)


async def follow(conn, port: int, *, discover=discover_page, retry_s: float = 2.0) -> None:
    """Fica lendo a janela até a conta voltar para o bot. Se a aba ainda não está pronta ou a conexão de
    controle cai, tenta de novo."""
    while conn.on_browser:
        try:
            await _listen(conn, await discover(port))
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - a janela pode estar abrindo ou fechando
            log.debug("[%s] acompanhamento da janela: %s", conn.acc.name, e)
        if conn.on_browser:
            await asyncio.sleep(retry_s)
