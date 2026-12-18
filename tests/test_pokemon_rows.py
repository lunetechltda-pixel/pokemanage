"""Lista de Pokémons do Inventário: o Pokémon principal (o que lidera a equipe) vem marcado."""
from telemetry import pokemon_rows


class Inv:
    def __init__(self, mons):
        self._m = mons

    def pokemons(self):
        return self._m


class Conn:
    def __init__(self, active):
        self.acc = type("A", (), {"index": 3})()
        self.estado = {"activeId": active}
        self.inventory = Inv([{"id": 1, "nome": "Pikachu", "level": 10}, {"id": 2, "nome": "Mew", "level": 50}])


def test_only_the_leading_pokemon_is_flagged_active():
    rows = pokemon_rows(Conn(2))
    assert [(r["id"], r["active"]) for r in rows] == [(1, False), (2, True)]


def test_no_leader_flags_nobody():
    assert [r["active"] for r in pokemon_rows(Conn(None))] == [False, False]
