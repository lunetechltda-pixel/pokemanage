"""Histórico de itens de cada conta (aba Inventário > Histórico).

Responde, com data e hora e o motivo, às perguntas que o contador da sessão não responde:
  - `drop`       caiu de um abate (a única coisa que conta como drop da sessão);
  - `anunciado`  foi anunciado no Market pelo bot;
  - `vendido`    o anúncio vendeu;
  - `retornou`   voltou da loja para o inventário (anúncio cancelado ou vencido: não vendeu);
  - `comprado`   entrou por compra no Market;
  - `outro`      entrou no inventário sem abate e sem anúncio nosso aberto (prêmio, compra ou troca fora do bot).

Só registra os itens que valem Gemas (Boss Token, fragmentos) e qualquer item que a conta anunciou ou vendeu: o
resto (poções, pokébolas) encheria o histórico sem dizer nada.
"""
from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from store import Store

log = logging.getLogger(__name__)

KINDS = ("drop", "anunciado", "vendido", "retornou", "comprado", "outro")
LABELS = {
    "drop": "Dropou de abate",
    "anunciado": "Anunciado no Market",
    "vendido": "Vendido",
    "retornou": "Voltou da loja (não vendeu)",
    "comprado": "Comprado no Market",
    "outro": "Entrou sem abate",
}
LISTING_DAYS = 3        # um anúncio aberto por mais que isto não conta mais como "esperando venda"


def sale_qty(row: dict) -> int:
    """Quantas unidades uma venda do extrato tinha: campo do jogo ou o "3×" do texto; 1 se não der para saber."""
    for key in ("qtd", "qty", "quantidade"):
        v = row.get(key)
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            return v
    m = re.search(r"(\d+)\s*[x×]", str(row.get("descricao") or ""), re.IGNORECASE)
    return int(m.group(1)) if m else 1


class ItemLog:
    """O histórico de UMA conta. `record` nunca levanta: o log não pode derrubar a conta."""

    def __init__(self, store: "Store", account_id: int) -> None:
        self.store = store
        self.account_id = account_id

    def record(self, kind: str, item_id: int | None, name: str, qty: int, text: str = "", ts: float | None = None) -> None:
        if kind not in KINDS or qty <= 0:
            return
        try:
            self.store.add_item_log(self.account_id, kind, item_id, name, qty, text or LABELS[kind], ts)
        except Exception:  # noqa: BLE001
            log.exception("não consegui gravar o histórico de itens")

    def open_listed(self, item_id: int | None) -> int:
        """Quantas unidades deste item estão anunciadas e ainda sem desfecho (anunciado − vendido − retornou)."""
        if item_id is None:
            return 0
        try:
            return self.store.item_open_listed(self.account_id, item_id, LISTING_DAYS * 86400)
        except Exception:  # noqa: BLE001
            return 0

    def returned_or_other(self, item_id: int | None, name: str, qty: int, bought_recently: bool = False) -> None:
        """Um aumento sem abate: devolução de anúncio, compra ou outra coisa. Decide pelo que a conta tinha aberto."""
        left = qty
        back = min(left, self.open_listed(item_id))
        if back:
            self.record("retornou", item_id, name, back, "voltou da loja: o anúncio acabou sem vender")
            left -= back
        if left:
            if bought_recently:
                self.record("comprado", item_id, name, left, "entrou por compra no Market")
            else:
                self.record("outro", item_id, name, left, "entrou sem abate e sem anúncio aberto (compra, prêmio ou troca)")
