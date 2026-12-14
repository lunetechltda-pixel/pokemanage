"""O jogo manda o estado em "deltas" (shared/estado-delta.mjs do cliente): o bot precisa aplicar todos os campos."""
from hunt import HuntManager


def make():
    estado = {"pokemons": [{"id": 1, "nome": "Pikachu", "hp": 10, "level": 5}, {"id": 2, "nome": "Onix", "hp": 30}],
              "pokedex": {"25": 1, "95": 1}, "gold": 10}
    return HuntManager("ACC1:x", estado, []), estado


def test_partial_pokemon_updates_change_only_the_fields_sent():
    hm, estado = make()
    hm.handle_frame({"t": "estado", "estado": {"pkParcial": [{"id": 1, "hp": 3}, {"id": 99, "hp": 1}]}})
    assert estado["pokemons"][0] == {"id": 1, "nome": "Pikachu", "hp": 3, "level": 5}
    assert len(estado["pokemons"]) == 2 and "pkParcial" not in estado


def test_pokedex_changes_are_merged():
    hm, estado = make()
    hm.handle_frame({"t": "estado", "estado": {"dexMud": {"1": 1}, "dexFora": ["95"]}})
    assert estado["pokedex"] == {"25": 1, "1": 1}
    assert "dexMud" not in estado and "dexFora" not in estado


def test_a_full_state_replaces_everything():
    hm, estado = make()
    hm.handle_frame({"t": "estado", "estado": {"cheio": True, "gold": 5, "pokemons": [{"id": 7}]}})
    assert estado == {"gold": 5, "pokemons": [{"id": 7}]}
