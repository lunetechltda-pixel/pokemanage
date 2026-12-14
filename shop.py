"""Compras na loja (shop.buy), baseado exclusivamente em spec do protocolo.

Regras da spec aplicadas:
    - `shop.buy` não confirma sucesso por si só; a confirmação autoritativa
      é `batalha.ev[].k == "compra"`.
    - Não calcular gasto pela diferença de `estado.gold` (a conta pode
      receber gold simultaneamente por kills/drops/venda automática);
      usar `compra.gasto`.
    - A automação deve aguardar `k:"compra"` antes de considerar a compra
      anterior concluída (aqui, antes de disparar a próxima).

IDs de Potion confirmados/mapeados pela doc (nível de confiança como na
spec: 200 é ✅ confirmado por frame; os demais são 🟡 mapeamento por ordem
da loja, ainda sem captura individual de compra):
    200 Small Potion    (✅)      201 Great Potion   (🟡)
    202 Ultra Potion    (🟡)      203 Hyper Potion   (🟡)
    204 Ultimate Potion (🟡)      70070 Golden Potion (🟡)

"Poção equipada" NÃO é um conceito definido em spec do protocolo ou spec do protocolo — foi
confirmado pelo usuário por observação direta (conta com Golden Potion
equipada em jogo tinha `heldItemId == 70070`), não por captura do
protocolo. Por isso o comportamento padrão é usar `heldItemId` do
Pokémon ativo (campo documentado em spec do protocolo) para
decidir qual Potion repor — assim o bot acompanha automaticamente se a
Potion equipada for trocada no jogo. `ACCn_POTION_ID` no `.env` existe
para fixar manualmente uma Potion específica quando preferir não depender
de `heldItemId` (ex.: conta sem Potion equipada ainda).
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque

import config

log = logging.getLogger("shop")

# spec do protocolo §15.7 — nível de confirmação indicado nos comentários acima.
KNOWN_POTION_IDS = {200, 201, 202, 203, 204, 70070}
# spec do protocolo §15.4: a Beast Ball (5) não é vendida na loja NPC.
BUYABLE_BALL_IDS = {1, 2, 3, 4}
BUY_CONFIRM_TIMEOUT_S = 8   # sem k:"compra" depois disso, o jogo recusou (a confirmação chega no mesmo segundo)
MIN_GAP_S = 2.0             # respiro entre duas compras confirmadas do mesmo item
WARN_AGAIN_S = 600          # o mesmo aviso só volta ao log da conta depois disso

# (tipo, id) -> (nome, preço por unidade em ouro). Preços vistos nas compras confirmadas pelo jogo. Um preço
# abaixo do real faz o bot pedir mais do que o ouro paga, e o jogo ignora o pedido em silêncio. Onde falta o
# preço, o bot aprende na primeira compra confirmada.
NPC_ITEMS: dict[tuple[str, int], tuple[str, int | None]] = {
    ("ball", 1): ("Poké Ball", 5), ("ball", 2): ("Great Ball", 20), ("ball", 3): ("Super Ball", None),
    ("ball", 4): ("Ultra Ball", 130),
    ("item", 200): ("Small Potion", 50), ("item", 201): ("Great Potion", 150),
    ("item", 202): ("Ultra Potion", 400), ("item", 203): ("Hyper Potion", 800),
    ("item", 204): ("Ultimate Potion", None), ("item", 70070): ("Golden Potion", None),
    ("item", 205): ("Revive", 600), ("item", 206): ("Max Revive", 5000),
}
SELL_CONFIRM_TIMEOUT_S = 20  # sem k:"venda" depois disso, desiste de esperar


class ShopManager:
    def __init__(self, account_name: str, estado: dict):
        self.account_name = account_name
        self.estado = estado
        self._ws = None
        self._awaiting: tuple[str, int] | None = None  # (kind, id) aguardando k="compra"
        self._awaiting_since = 0.0
        self._pending_sell: asyncio.Future | None = None  # shop.sellAllPokemons aguardando k="venda"
        self.events: deque[dict] = deque(maxlen=50)    # aparece no log da conta (logs_api)
        self._awaiting_qty = 0
        self._prices: dict[tuple[str, int], int] = {}          # aprendidos das confirmações
        self._rejected: dict[tuple[str, int], int] = {}        # quantidade pedida que o jogo não confirmou
        self._confirmed_at: dict[tuple[str, int], float] = {}
        self._warnings: dict[tuple[str, int], list] = {}       # item -> [texto, quando foi ao log]

    def bind(self, ws) -> None:
        self._ws = ws
        self._awaiting = None
        self._rejected.clear()
        if self._pending_sell is not None and not self._pending_sell.done():
            self._pending_sell.set_exception(RuntimeError("conexão reiniciada antes da confirmação"))
        self._pending_sell = None

    # ------------------------------------------------------------ frames
    def handle_frame(self, msg: dict) -> None:
        if msg.get("t") != "batalha":
            return
        for ev in msg.get("ev", []):
            if ev.get("k") == "compra":
                log.info("[%s] compra confirmada: %s x%s (gasto=%s gold)",
                         self.account_name, ev.get("nome"), ev.get("qtd"), ev.get("gasto"))
                if self._awaiting is not None:
                    qty, spent = ev.get("qtd"), ev.get("gasto")
                    if isinstance(qty, int) and qty > 0 and isinstance(spent, (int, float)) and spent > 0:
                        self._prices[self._awaiting] = int(spent // qty)
                    self._confirmed_at[self._awaiting] = time.monotonic()
                self._awaiting = None
            elif ev.get("k") == "venda":
                log.info("[%s] venda confirmada: %s (qtd=%s ganho=%s gold)",
                         self.account_name, ev.get("nome"), ev.get("qtd"), ev.get("ganho"))
                if self._pending_sell is not None and not self._pending_sell.done():
                    self._pending_sell.set_result({
                        "label": ev.get("nome"), "qty": ev.get("qtd"), "gained": ev.get("ganho"),
                    })

    # ----------------------------------------------------------- comando
    async def sell_all_pokemons(self) -> dict:
        """Cliente → Servidor: shop.sellAllPokemons (spec do protocolo §17). Vende
        todo o Depot (Pokémon não trancados/protegidos ficam preservados).

        AÇÃO IRREVERSÍVEL no jogo — a confirmação com o usuário é responsabilidade
        de quem chama (o dashboard mostra o aviso antes de enviar a requisição).
        Confirmação autoritativa: batalha.ev[].k == "venda"."""
        if self._ws is None:
            raise RuntimeError("conta offline")
        if self._pending_sell is not None and not self._pending_sell.done():
            raise RuntimeError("já há uma venda em andamento para esta conta")
        fut: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending_sell = fut
        await self._ws.send(json.dumps({"t": "shop.sellAllPokemons"}))
        log.info("[%s] shop.sellAllPokemons enviado", self.account_name)
        try:
            return await asyncio.wait_for(asyncio.shield(fut), timeout=SELL_CONFIRM_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise RuntimeError("sem confirmação do servidor (timeout)") from None
        finally:
            if self._pending_sell is fut:
                self._pending_sell = None

    # ------------------------------------------------------------ preços e avisos
    def name_of(self, kind: str, item_id: int) -> str:
        return NPC_ITEMS.get((kind, item_id), (f"item {item_id}", None))[0]

    def price(self, kind: str, item_id: int) -> int | None:
        return self._prices.get((kind, item_id)) or NPC_ITEMS.get((kind, item_id), ("", None))[1]

    def warn(self, key: tuple[str, int], text: str) -> None:
        """Guarda o motivo para o card e o log da conta, sem repetir a cada segundo."""
        now = time.monotonic()
        old = self._warnings.get(key)
        if old is None or now - old[1] >= WARN_AGAIN_S:
            self._warnings[key] = [text, now]
            self.events.append({"ts": time.time(), "text": text})
            log.warning("[%s] %s", self.account_name, text)
        else:
            old[0] = text

    def clear_warning(self, key: tuple[str, int]) -> None:
        self._warnings.pop(key, None)

    @property
    def alert(self) -> str | None:
        """O problema de reposição em aberto mais antigo (None = tudo certo)."""
        return next((w[0] for w in self._warnings.values()), None)

    def take_rejected(self, kind: str, item_id: int) -> int | None:
        """Quantidade da última compra deste item que o jogo não confirmou (lida uma vez só)."""
        return self._rejected.pop((kind, item_id), None)

    def confirmed_since(self, kind: str, item_id: int, when: float) -> bool:
        return self._confirmed_at.get((kind, item_id), -1e9) >= when

    # ----------------------------------------------------------- compra
    async def buy(self, kind: str, item_id: int, qty: int) -> int:
        """Cliente → Servidor: shop.buy. Não dispara se já há uma compra em
        voo aguardando k:"compra" (spec: aguardar confirmação antes de
        considerar concluído).

        O jogo ignora em silêncio um pedido maior do que o ouro paga; por isso a quantidade é limitada
        ao que a conta consegue pagar. Devolve quantas unidades foram pedidas (0 = nada enviado)."""
        if self._ws is None:
            raise RuntimeError("ShopManager.bind(ws) não foi chamado")
        if self.awaiting_confirmation:
            return 0
        key, price, gold = (kind, item_id), self.price(kind, item_id), self.estado.get("gold")
        if price and isinstance(gold, (int, float)):
            affordable, name = int(gold // price), self.name_of(kind, item_id)
            if affordable < 1:
                self.warn(key, f"Sem ouro para comprar {name}: cada unidade custa {_gold(price)} "
                               f"e a conta tem {_gold(gold)}.")
                return 0
            if affordable < qty:
                self.warn(key, f"Ouro curto: comprando só {affordable} de {qty} {name} "
                               f"({_gold(price)} cada).")
                qty = affordable
            else:
                self.clear_warning(key)
        self._awaiting = key
        self._awaiting_qty = qty
        self._awaiting_since = time.monotonic()
        await self._ws.send(json.dumps({"t": "shop.buy", "kind": kind, "id": item_id, "qty": qty}))
        log.info("[%s] shop.buy kind=%s id=%s qty=%s enviado",
                 self.account_name, kind, item_id, qty)
        return qty

    @property
    def awaiting_confirmation(self) -> bool:
        if self._awaiting is not None and time.monotonic() - self._awaiting_since > BUY_CONFIRM_TIMEOUT_S:
            log.warning("[%s] sem confirmação de compra de %s em %ss; liberando",
                        self.account_name, self._awaiting, BUY_CONFIRM_TIMEOUT_S)
            self._rejected[self._awaiting] = self._awaiting_qty
            self._awaiting = None
        return self._awaiting is not None


class AutoRestock:
    """Repõe automaticamente um item (Potion ou Ball) quando o estoque cai
    ABAIXO de `threshold`, completando até `max_qty` (ou comprando `qty`).
    Sem ouro para o lote, compra o que der; recusado pelo jogo, tenta a metade.

    Quais IDs repor ("equipados"), em ordem de prioridade:
      Potion: 1) `ACCn_POTION_ID`; 2) `heldItemId` do Pokémon ativo (se for uma
              Potion conhecida; confirmado pela usuária); 3) `estado.automation.potionIds`.
      Ball:   1) `ACCn_BALL_ID`; 2) `estado.automation.ballIds` (Balls compráveis);
              3) primeira da prioridade de captura configurada.
    """

    RETRY_S = 30  # compra sem resposta nem com 1 unidade: espera isto antes de tentar de novo

    def __init__(self, account_name: str, estado: dict, shop: ShopManager, *, kind: str,
                 get_ids, threshold: int, qty: int, max_qty=0):
        self.account_name = account_name
        self.estado = estado
        self.shop = shop
        self.kind = kind            # "item" (Potion) | "ball"
        self._get_ids = get_ids     # callable -> list[int]
        self.threshold = threshold
        self.qty = qty
        self.max_qty = max_qty      # estoque máximo (alvo); 0 = sem alvo, compra sempre `qty`
        self.short_of_gold = False  # na última conferência faltou ouro até para 1 unidade
        self._last_try: dict[int, float] = {}
        self._cap: dict[int, int] = {}       # lote reduzido depois de uma recusa

    def _stock(self, item_id: int) -> int:
        bucket = "balls" if self.kind == "ball" else "items"
        return int((self.estado.get(bucket) or {}).get(str(item_id), 0) or 0)

    async def check_and_restock(self) -> bool:
        """Faz no máximo uma compra (aguarda k:"compra"). Devolve True se mandou o pedido."""
        self.short_of_gold = False
        if self.shop.awaiting_confirmation:
            return False
        now = time.monotonic()
        for item_id in self._get_ids():
            key, stock = (self.kind, item_id), self._stock(item_id)
            if stock >= self.threshold:
                self._cap.pop(item_id, None)
                self.shop.clear_warning(key)
                continue
            rejected = self.shop.take_rejected(self.kind, item_id)
            if rejected is not None:
                if rejected > 1:
                    self._cap[item_id] = rejected // 2
                    self._last_try.pop(item_id, None)
                else:
                    self._cap.pop(item_id, None)
                    self._last_try[item_id] = now
                    self.shop.warn(key, f"O jogo recusou a compra de {self.shop.name_of(*key)}, "
                                        f"mesmo de 1 unidade. Nova tentativa em {self.RETRY_S}s.")
            tried = self._last_try.get(item_id)
            if tried is not None:
                wait = MIN_GAP_S if self.shop.confirmed_since(self.kind, item_id, tried) else self.RETRY_S
                if now - tried < wait:
                    continue
            mx = _live(self.max_qty) or 0
            qty = max(1, int(mx) - stock) if mx and mx > stock else self.qty
            qty = min(qty, self._cap.get(item_id, qty))
            price, gold = self.shop.price(self.kind, item_id), self.estado.get("gold")
            self.short_of_gold = bool(price and isinstance(gold, (int, float)) and gold < price)
            if await self.shop.buy(self.kind, item_id, qty):
                self._last_try[item_id] = now
                log.info("[%s] estoque de %s id=%s baixo (%s < %s); reabastecendo",
                         self.account_name, self.kind, item_id, stock, self.threshold)
                return True
            if not self.short_of_gold:
                return False
        return False


async def restock_cycle(account_name: str, restockers) -> bool:
    """Uma rodada de reposição, na ordem de importância: cura e Revive antes das bolas. Todas são conferidas
    em todo ciclo: faltar ouro para a cura não deixa a conta sem bolas (cada uma compra o que o ouro der).
    Um erro numa conferência não impede as outras."""
    for r in sorted(restockers, key=lambda r: r.kind == "ball"):
        try:
            if await r.check_and_restock():
                return True
        except Exception:  # noqa: BLE001 - a reposição não pode parar por um erro isolado
            log.exception("[%s] falha ao conferir o estoque", account_name)
    return False


def _gold(value) -> str:
    return f"{int(value):,}".replace(",", ".")


def _live(value):
    """Aceita um valor fixo ou uma função que o devolve na hora (para trocar a escolha sem reconectar)."""
    return value() if callable(value) else value


def potion_ids_resolver(estado: dict, get_active_pokemon, potion_id):
    def resolve() -> list[int]:
        pid = _live(potion_id)
        if pid is not None:
            return [pid]
        pk = get_active_pokemon()
        held = pk.get("heldItemId") if pk else None
        if held in KNOWN_POTION_IDS:
            return [held]
        return [i for i in (estado.get("automation") or {}).get("potionIds", []) if i in KNOWN_POTION_IDS]
    return resolve


REVIVE_IDS = (205, 206)   # Revive e Max Revive


def revive_ids_resolver(estado: dict):
    """Revives a repor: a escolha do jogo (`automation.reviveIds`) ou, sem escolha, o Revive comum."""
    def resolve() -> list[int]:
        ids = [i for i in (estado.get("automation") or {}).get("reviveIds", []) if i in REVIVE_IDS]
        return ids or [REVIVE_IDS[0]]
    return resolve


def ball_ids_resolver(estado: dict, ball_priority, ball_id):
    def resolve() -> list[int]:
        bid = _live(ball_id)
        if bid is not None:
            return [bid]
        ids = [i for i in (estado.get("automation") or {}).get("ballIds", []) if i in BUYABLE_BALL_IDS]
        if ids:
            return ids
        return [i for i in ball_priority if i in BUYABLE_BALL_IDS][:1]
    return resolve
