import asyncio

from auto_evolve import AutoEvolve, candidates

SPECIES = {
    10: {"pokeId": 10, "name": "Caterpie", "type1": "BUG", "evolvesToId": 11, "evolveLevel": 7},
    11: {"pokeId": 11, "name": "Metapod", "type1": "BUG", "evolvesToId": 12, "evolveLevel": 10},
    12: {"pokeId": 12, "name": "Butterfree", "type1": "BUG", "evolvesToId": 0},
    16: {"pokeId": 16, "name": "Pidgey", "type1": "NORMAL", "evolvesToId": 17, "evolveLevel": 18},
    25: {"pokeId": 25, "name": "Pikachu", "type1": "ELECTRIC", "evolvesToId": 26, "evolveLevel": 80},
    26: {"pokeId": 26, "name": "Raichu", "type1": "ELECTRIC", "evolvesToId": 0},
    17: {"pokeId": 17, "name": "Pidgeotto", "type1": "NORMAL", "evolvesToId": 0},
}
COCOON, FEATHER, THUNDER = 23, 49, 133


def pk(id, species, level, **kw):
    return {"id": id, "speciesId": species, "level": level, "slot": None, "shiny": False, "potencia": 3, **kw}


def test_picks_pokemon_with_level_and_stone():
    r = candidates([pk(1, 10, 7)], {str(COCOON): 2}, SPECIES)
    assert [(c["pokemonId"], c["targetId"], c["stoneId"]) for c in r.ready] == [(1, 11, COCOON)]
    assert r.missing == {}


def test_skips_low_level_shiny_team_and_branching():
    mons = [pk(1, 10, 6), pk(2, 10, 9, shiny=True), pk(3, 10, 9, slot=0), pk(4, 25, 90)]
    r = candidates(mons, {str(COCOON): 5, str(THUNDER): 5}, SPECIES, branching={25})
    assert r.ready == []


def test_missing_stone_is_counted_not_sent():
    r = candidates([pk(1, 10, 9), pk(2, 10, 9)], {}, SPECIES)
    assert r.ready == [] and r.missing == {"Cocoon Stone": 2}


def test_stone_stock_limits_how_many_evolve():
    r = candidates([pk(1, 10, 9), pk(2, 10, 9), pk(3, 10, 9)], {str(COCOON): 2}, SPECIES)
    assert len(r.ready) == 2 and r.missing == {"Cocoon Stone": 1}


def test_forced_stone_type_by_species():
    r = candidates([pk(1, 16, 20)], {str(FEATHER): 1}, SPECIES)   # Pidgey usa Feather mesmo sendo NORMAL
    assert r.ready[0]["stoneId"] == FEATHER


def test_min_potency_and_include_team():
    mons = [pk(1, 10, 9, potencia=2), pk(2, 10, 9, potencia=5), pk(3, 10, 9, potencia=5, slot=1)]
    r = candidates(mons, {str(COCOON): 9}, SPECIES, min_potency=4)
    assert [c["pokemonId"] for c in r.ready] == [2]
    r = candidates(mons, {str(COCOON): 9}, SPECIES, min_potency=4, include_team=True)
    assert [c["pokemonId"] for c in r.ready] == [2, 3]


def test_species_without_data_is_ignored():
    assert candidates([pk(1, 999, 50)], {str(COCOON): 5}, SPECIES).ready == []


class FakeConn:
    def __init__(self, mons, items):
        self.estado = {"pokemons": mons, "items": items}
        self.sent = []
        self.can_send = True
        self.acc = type("A", (), {"index": 1})()

        async def send(raw):
            self.sent.append(raw)
        self.hunt = type("H", (), {"_ws": type("W", (), {"send": staticmethod(send)})()})()


class MemStore:
    def __init__(self):
        self.d = {}

    def get_setting(self, k):
        return self.d.get(k, "")

    def set_setting(self, k, v):
        self.d[k] = v


def test_run_once_sends_evolve_and_logs():
    conn = FakeConn([pk(1, 10, 9)], {str(COCOON): 1})
    ae = AutoEvolve(conn, MemStore(), species_loader=lambda: asyncio.sleep(0, SPECIES), pause_s=0)
    ae.configure(on=True, min_potency=0, include_team=False)
    asyncio.run(ae.run_once())
    assert '"pokemon.evoluir"' in conn.sent[0] and '"pokemonId": 1' in conn.sent[0] and '"alvoId": 11' in conn.sent[0]
    assert "Caterpie" in ae.events[-1]["text"]


def test_run_once_does_nothing_when_off_or_offline():
    conn = FakeConn([pk(1, 10, 9)], {str(COCOON): 1})
    ae = AutoEvolve(conn, MemStore(), species_loader=lambda: asyncio.sleep(0, SPECIES), pause_s=0)
    asyncio.run(ae.run_once())
    ae.configure(on=True, min_potency=0, include_team=False)
    conn.can_send = False
    asyncio.run(ae.run_once())
    assert conn.sent == []


def test_config_persists_and_validates():
    st = MemStore()
    ae = AutoEvolve(FakeConn([], {}), st, species_loader=lambda: asyncio.sleep(0, {}))
    ae.configure(on=True, min_potency=4, include_team=True)
    again = AutoEvolve(FakeConn([], {}), st, species_loader=lambda: asyncio.sleep(0, {}))
    assert again.config() == {"on": True, "minPotency": 4, "includeTeam": True, "buyStones": False,
                              "maxStonePrice": 0}
    import pytest
    with pytest.raises(ValueError):
        ae.configure(on=True, min_potency=9, include_team=False)


# ------------------------------------------------------------ compra da pedra que falta
class StoneMarket:
    def __init__(self, conn, price=500, deliver=True):
        self.conn, self.price, self.deliver, self.bought = conn, price, deliver, []

    async def item(self, item_id, moeda):
        assert moeda == "gold"
        return {"linhas": [{"id": 7, "preco": self.price, "qtd": 10, "vendedor": "Outro", "estado": "aberto"},
                           {"id": 8, "preco": self.price + 100, "qtd": 10, "vendedor": "Outro", "estado": "aberto"}]}

    async def comprar(self, listing_id, qtd, preco, moeda):
        self.bought.append((listing_id, qtd, preco, moeda))
        if self.deliver:
            items = self.conn.estado["items"]
            items[str(COCOON)] = items.get(str(COCOON), 0) + qtd
        return {"status": "comprado"}


def buyer(mons, *, price=500, deliver=True, **cfg):
    conn = FakeConn(mons, {})
    conn.estado["gold"] = 100_000
    conn.market = StoneMarket(conn, price=price, deliver=deliver)
    clock = {"t": 1000.0}
    ae = AutoEvolve(conn, MemStore(), species_loader=lambda: asyncio.sleep(0, SPECIES), pause_s=0,
                    clock=lambda: clock["t"])
    ae.configure(on=True, min_potency=0, include_team=False, **cfg)
    return ae, conn, clock


def test_buys_the_missing_stones_and_evolves_on_the_next_cycle():
    ae, conn, clock = buyer([pk(1, 10, 9), pk(2, 10, 9)], buy_stones=True, max_stone_price=800)
    asyncio.run(ae.run_once())
    assert conn.market.bought == [(7, 2, 500, "gold")] and conn.sent == []
    clock["t"] += 60
    asyncio.run(ae.run_once())
    assert len(conn.sent) == 2 and len(conn.market.bought) == 1


def test_does_not_buy_stones_unless_asked():
    ae, conn, _ = buyer([pk(1, 10, 9)])
    asyncio.run(ae.run_once())
    assert conn.market.bought == []


def test_does_not_buy_stones_above_the_price_cap():
    ae, conn, _ = buyer([pk(1, 10, 9)], price=900, buy_stones=True, max_stone_price=800)
    asyncio.run(ae.run_once())
    assert conn.market.bought == []


def test_does_not_buy_again_while_the_stone_has_not_arrived():
    ae, conn, clock = buyer([pk(1, 10, 9)], deliver=False, buy_stones=True, max_stone_price=800)
    asyncio.run(ae.run_once())
    clock["t"] += 700                              # passou o intervalo entre compras, a pedra ainda não chegou
    asyncio.run(ae.run_once())
    assert len(conn.market.bought) == 1


def test_buying_stones_needs_a_price_cap():
    import pytest
    ae, *_ = buyer([])
    with pytest.raises(ValueError):
        ae.configure(on=True, min_potency=0, include_team=False, buy_stones=True, max_stone_price=0)
