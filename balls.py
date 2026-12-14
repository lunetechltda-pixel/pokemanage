"""Captura automática (ball.throw), baseada exclusivamente em
spec do protocolo.

Regras da spec aplicadas aqui:
    - Após `batalha.ev[].k == "morte"` com `quem == "selvagem"`, o cadáver
      fica capturável por ~30s (CORPSE_WINDOW_S).
    - Cada `slot` permite só UMA tentativa de `ball.throw`; o resultado
      `k == "bola"` (sucesso ou falha) encerra a oportunidade daquele slot.
    - Cooldown mínimo confirmado entre lançamentos: 1200ms (aplicamos
      margem extra, BALL_THROW_COOLDOWN_S, pra não colidir com a validação
      do servidor).
    - Vários cadáveres válidos: prioridade FIFO (mais antigo primeiro).
    - `k == "fugiu"` é só informativo (não é obrigatório após toda falha).

A escolha de QUAL ballId usar quando há mais de um tipo em estoque não é
definida pela spec — é preferência local, configurável via
`ACCn_BALL_PRIORITY` (ex.: "4,1"). O padrão usa a ordem configurada em
`config.DEFAULT_BALL_PRIORITY`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time

import config

log = logging.getLogger("balls")

IDLE_S = 5.0   # rede de segurança: mesmo sem aviso, o laço confere de vez em quando (ex.: bola cuja resposta se perdeu)


class BallManager:
    def __init__(self, account_name: str, estado: dict, ball_priority: tuple[int, ...], allow=None):
        self.allow = allow                      # filtro por espécie (CaptureFilter.allows); None = captura tudo
        self.on_caught = None                   # avisado com o nome da espécie quando a bola dá certo
        self._names: dict[int, str] = {}        # slot -> espécie do cadáver
        self.account_name = account_name
        self.estado = estado
        self.ball_priority = ball_priority
        self._ws = None
        self._corpses: dict[int, float] = {}   # slot -> deadline (time.monotonic())
        self._pending: set[int] = set()         # slots com ball.throw em voo
        self._last_throw_at = 0.0
        self._wake = asyncio.Event()            # acorda o laço: cadáver novo ou resultado de bola (sem conferir de 0,2 em 0,2 s)
        self.caught = 0
        self.failed = 0

    def bind(self, ws) -> None:
        """Associa a conexão WebSocket ativa (chamar a cada reconexão)."""
        self._ws = ws
        self._corpses.clear()
        self._pending.clear()
        self._names.clear()
        self._wake.set()

    # ------------------------------------------------------------ frames
    def handle_frame(self, msg: dict) -> None:
        if msg.get("t") != "batalha":
            return
        for ev in msg.get("ev", []):
            k = ev.get("k")
            if k == "morte" and ev.get("quem") == "selvagem":
                slot = ev.get("slot")
                if slot is not None and (self.allow is None or self.allow(ev.get("nome"))):
                    self._corpses[slot] = time.monotonic() + config.CORPSE_WINDOW_S
                    self._names[slot] = ev.get("nome")
                    self._wake.set()
            elif k == "bola":
                self._on_bola_result(ev)
            elif k == "fugiu":
                log.debug("[%s] %s fugiu (lvl %s)", self.account_name,
                         ev.get("nome"), ev.get("level"))

    def _on_bola_result(self, ev: dict) -> None:
        slot = ev.get("slot")
        self._pending.discard(slot)
        self._corpses.pop(slot, None)  # resultado (sucesso ou falha) encerra a oportunidade
        self._wake.set()
        name = self._names.pop(slot, None) or ev.get("nome")
        if ev.get("sucesso"):
            self.caught += 1
            if self.on_caught is not None:
                self.on_caught(name)
            log.info("[%s] CAPTURADO slot=%s ballId=%s shiny=%s chance=%.1f%%",
                     self.account_name, slot, ev.get("ballId"), ev.get("shiny"),
                     (ev.get("chance") or 0) * 100)
        else:
            self.failed += 1
            log.debug("[%s] falhou slot=%s ballId=%s chance=%.1f%%",
                     self.account_name, slot, ev.get("ballId"),
                     (ev.get("chance") or 0) * 100)

    # ----------------------------------------------------------- escolha
    def _pick_ball(self) -> int | None:
        """A bola que o jogo reporta como equipada (`estado.automation.ballIds`
        — mesmo campo usado pela reposição automática em shop.py e exibido no
        dashboard como "Bola equipada"), desde que haja estoque; cai para a
        prioridade local configurada (ACCn_BALL_PRIORITY) só se nenhuma bola
        da automação tiver estoque (ex.: welcome ainda não chegou).

        Antes disso, jogava sempre a primeira bola de ball_priority com
        estoque > 0 (Poké Ball por padrão), ignorando o que o jogo marca como
        equipado — por isso contas com estoque grande de Poké Ball nunca
        avançavam para a bola realmente equipada, e a reposição automática
        (que só vigia a bola da automação) parecia "não funcionar"."""
        balls = self.estado.get("balls", {})
        auto_ids = (self.estado.get("automation") or {}).get("ballIds") or []
        for bid in auto_ids:
            if balls.get(str(bid), 0) > 0:
                return bid
        for bid in self.ball_priority:
            if balls.get(str(bid), 0) > 0:
                return bid
        return None

    # ------------------------------------------------------------- loop
    async def run_forever(self) -> None:
        """Roda enquanto a conta estiver ONLINE; lança bolas respeitando
        cooldown global e janela de captura, com prioridade FIFO.
        Dorme até haver o que fazer: um cadáver novo ou um resultado acorda o laço; esperando o cooldown, dorme
        exatamente até ele acabar. Só confere de 0,2 em 0,2 s quando falta bola em estoque (o estoque muda sem aviso)."""
        while True:
            self._wake.clear()                  # antes do ciclo: um aviso que chegar durante ele não se perde
            try:
                delay = await self._tick()
            except ConnectionError as e:        # a janela do navegador não respondeu: tenta de novo daqui a pouco
                log.debug("[%s] bola não enviada: %s", self.account_name, e)
                delay = 1.0
            except Exception:  # noqa: BLE001 - um erro inesperado não pode parar a captura em silêncio
                log.exception("[%s] erro no laço das bolas; seguindo", self.account_name)
                delay = 1.0
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=IDLE_S if delay is None else delay)
            except asyncio.TimeoutError:
                pass

    async def _tick(self) -> float | None:
        """Um ciclo. Devolve quantos segundos esperar até o próximo, ou None para dormir até um aviso."""
        now = time.monotonic()
        for slot in [s for s, deadline in self._corpses.items() if now > deadline]:
            del self._corpses[slot] # janela de 30s expirou sem tentativa

        if not self._corpses:
            return None
        remaining = config.BALL_THROW_COOLDOWN_S - (now - self._last_throw_at)
        if remaining > 0:
            return remaining + 0.005

        # FIFO: cadáver com deadline mais próxima é o mais antigo.
        for slot, _ in sorted(self._corpses.items(), key=lambda kv: kv[1]):
            if slot in self._pending:
                continue
            ball_id = self._pick_ball()
            if ball_id is None:
                return 0.2 # sem bolas em estoque; o estoque muda sem aviso, então confere de novo daqui a pouco
            await self._throw(slot, ball_id)
            return 0.0
        return None # só há cadáveres com bola em voo: o resultado acorda o laço

    async def _throw(self, slot: int, ball_id: int) -> None:
        self._pending.add(slot)
        self._last_throw_at = time.monotonic()
        try:
            await self._ws.send(json.dumps({"t": "ball.throw", "ballId": ball_id, "slot": slot}))
        except Exception:
            self._pending.discard(slot)         # não saiu: o slot continua esperando a bola
            raise
        log.debug("[%s] ball.throw ballId=%s slot=%s", self.account_name, ball_id, slot)
