"""O que o jogo responde a um anúncio: recusa vira o motivo do item parado; pausa maior com os espaços cheios."""
import asyncio

from market import MarketClient
from market_sell import COOLDOWN_S, CROWDED_COOLDOWN_S, MAX_LISTINGS
from test_market_sell import FakeMarket, make, run  # noqa: F401


class Ws:
    def __init__(self):
        self.sent = []

    async def send(self, raw):
        self.sent.append(raw)


def client():
    m = MarketClient("Ash", {})
    m._ws = Ws()
    got = []
    m.on_listing_reply = lambda iid, qty, text, refused: got.append((iid, qty, text, refused))
    return m, got


def send_listing(m):
    asyncio.run(m._send({"t": "market.criar", "tipo": "item", "itemId": 70000, "qtd": 65, "preco": 7, "moeda": "orb"}))


def test_a_market_refusal_right_after_a_listing_is_reported_with_the_item():
    m, got = client()
    send_listing(m)
    m.handle_frame({"t": "erro", "chave": "market.limiteAnuncios"})
    assert got == [(70000, 65, "market.limiteAnuncios", True)]


def test_an_aviso_is_only_logged_never_taken_as_a_refusal():
    m, got = client()
    send_listing(m)
    m.handle_frame({"t": "batalha", "ev": [{"k": "aviso", "msg": "market.anunciado"}]})
    assert got == [(70000, 65, "market.anunciado", False)]


def test_replies_unrelated_to_the_market_or_too_late_are_ignored():
    m, got = client()
    m.handle_frame({"t": "erro", "chave": "market.limite"})              # sem anúncio antes: nada a atribuir
    send_listing(m)
    m.handle_frame({"t": "erro", "chave": "prey.sem_ouro"})              # não é do Market
    m._listing = (m._listing[0] - 60, *m._listing[1:])                  # a janela de 6 s já passou
    m.handle_frame({"t": "erro", "chave": "market.limite"})
    assert got == []


def test_the_refusal_becomes_the_reason_the_item_is_not_on_sale():
    s, conn, m, clock = make({"209": 25})
    run(s)
    assert len(m.sent) == 1
    s.refused(209, "market.limiteAnuncios")
    clock["t"] += 60
    run(s)
    assert len(m.sent) == 1                                            # ainda na pausa
    assert "recusou" in s.reasons[209] and "market.limiteAnuncios" in s.reasons[209]
    clock["t"] += COOLDOWN_S + 60
    run(s)
    assert len(m.sent) == 2 and 209 not in s._refused                  # tenta de novo e espera a nova resposta


def test_with_half_the_slots_taken_the_pause_between_listings_grows():
    class Crowded(FakeMarket):
        async def meus(self):
            return {"linhas": [{"tipo": "item", "itemId": 70000, "qtd": 1}] * (MAX_LISTINGS // 2)}

    s, conn, m, clock = make({"209": 25}, market=Crowded())
    run(s)
    assert len(m.sent) == 1
    clock["t"] += COOLDOWN_S + 60                                       # passou a pausa normal, mas não a longa
    run(s)
    assert len(m.sent) == 1 and f"{CROWDED_COOLDOWN_S // 60}" in s.reasons[209]
    clock["t"] += CROWDED_COOLDOWN_S
    run(s)
    assert len(m.sent) == 2


def test_the_full_market_message_names_the_item_that_holds_the_most_slots():
    class Full(FakeMarket):
        async def meus(self):
            return {"linhas": [{"tipo": "item", "itemId": 70000, "qtd": 3}] * MAX_LISTINGS}

    s, conn, m, _ = make({"209": 25}, market=Full())
    run(s)
    assert not m.sent and "Boss Token" in s.reasons[209] and f"ocupa {MAX_LISTINGS}" in s.reasons[209]
