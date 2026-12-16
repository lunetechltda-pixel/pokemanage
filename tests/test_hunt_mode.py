import asyncio

import pytest

from hunt_mode import HuntMode


class MemStore:
    def __init__(self):
        self.d = {}

    def get_setting(self, k):
        return self.d.get(k, "")

    def set_setting(self, k, v):
        self.d[k] = v

    def get_flag(self, k):
        return self.d.get(k) == "1"

    def set_flag(self, k, v):
        self.d[k] = "1" if v else "0"


HUNTS = [
    {"slug": "rattata", "nome": "Rattata", "area": "kanto", "nivel": 1, "especies": [{"pokeId": 19, "pontos": 10}]},
    {"slug": "dragonite", "nome": "Dragonite", "area": "kanto", "nivel": 400, "especies": [{"pokeId": 149, "pontos": 10}]},
    {"slug": "mewtwo", "nome": "Mewtwo", "area": "kanto", "nivel": 900, "especies": [{"pokeId": 150, "pontos": 10}]},
    {"slug": "out-comum", "nome": "Brave A", "area": "outland", "nivel": 150, "especies": [{"pokeId": 2001, "pontos": 10}]},
    {"slug": "out-rara", "nome": "Brave B", "area": "outland", "nivel": 150, "especies": [{"pokeId": 2002, "pontos": 10}]},
]
SPECIES = {2001: {"loot": [{"name": "Pena", "chance": 50}]}, 2002: {"loot": [{"name": "Gema Velha", "chance": 50}]}}


class Market:
    async def medias(self):
        return {"medias": {"90001": {"gold": {"media": 10}}, "90002": {"gold": {"media": 5000}}}}


class Conn:
    def __init__(self, current="rattata", level=500):
        self.acc = type("A", (), {"index": 1, "name": "Ash"})()
        self.estado = {"level": level, "huntSlug": current}
        self.hunts = HUNTS
        self.can_send = True
        self.tower_busy = False
        self.pending_hunt = None
        self.queued = []
        self.market = Market()
        self.itens_nossos = {90001: {"name": "Pena"}, 90002: {"name": "Gema Velha"}}
        self.boss = type("B", (), {"busy": False, "active": staticmethod(lambda: False)})()
        self.antiwipe = type("W", (), {"state": "idle"})()
        self.hunt = type("H", (), {"session": type("S", (), {"slug": current})()})()

    def queue_hunt(self, slug):
        self.queued.append(slug)

    def arrive(self, slug):
        self.hunt.session.slug = slug
        self.estado["huntSlug"] = slug


def line(slug, xp, gold=100, kph=100, deaths=0.0, inviavel=False):
    return {"slug": slug, "xpPokemonH": xp, "ouroH": gold, "kph": kph, "mortesH": deaths, "inviavel": inviavel}


async def species():
    return SPECIES


def make(conn=None, mode="xp", **cfg):
    conn = conn or Conn()
    clock = {"t": 10_000.0}
    store = MemStore()
    hm = HuntMode(conn, store, clock=lambda: clock["t"], species_loader=species)
    if mode:
        hm.configure(mode=mode, **cfg)
    return hm, conn, clock, store


def consider(hm, lines):
    return asyncio.run(hm.consider(lines))


def test_off_by_default_and_never_moves():
    hm, conn, _, _ = make(mode=None)
    assert hm.config()["mode"] == "off"
    assert consider(hm, [line("dragonite", 9000)])["action"] == "off"
    assert conn.queued == []


def test_xp_mode_goes_to_the_highest_xp_hunt_the_account_can_do():
    hm, conn, _, _ = make()
    d = consider(hm, [line("rattata", 1000), line("dragonite", 5000), line("mewtwo", 90_000),   # trancada (nv 900)
                      line("out-comum", 8000, inviavel=True), line("out-rara", 7000, deaths=5.0),  # morre demais
                      line("fantasma", 99_000)])                                                 # não existe na conta
    assert d["action"] == "switch" and d["slug"] == "dragonite"
    assert conn.queued == ["dragonite"]
    assert "Dragonite" in hm.events[-1]["text"]


def test_stays_when_the_gain_is_small():
    hm, conn, _, _ = make()
    consider(hm, [line("rattata", 1000)])           # já está na melhor: a troca de modo recém-feita foi cumprida
    assert consider(hm, [line("rattata", 1000), line("dragonite", 1050)])["action"] == "stay"
    assert conn.queued == []


def test_waits_a_while_before_switching_again():
    hm, conn, clock, _ = make()
    consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    conn.arrive("dragonite")
    better = [line("dragonite", 5000), line("out-comum", 9000)]
    clock["t"] += 60
    assert consider(hm, better)["action"] == "stay"
    clock["t"] += 3600
    assert consider(hm, better)["slug"] == "out-comum"


def test_does_not_resend_the_same_switch_right_away():
    hm, conn, clock, _ = make()
    lines = [line("rattata", 1000), line("dragonite", 5000)]
    consider(hm, lines)
    clock["t"] += 30                              # o jogo ainda não confirmou: a conta segue na hunt antiga
    consider(hm, lines)
    assert conn.queued == ["dragonite"]


@pytest.mark.parametrize("busy", ["tower", "queue", "antiwipe", "boss", "offline", "route"])
def test_does_not_move_while_something_else_owns_the_account(busy):
    hm, conn, _, store = make()
    if busy == "tower":
        conn.tower_busy = True
    elif busy == "queue":
        conn.pending_hunt = "rattata"
    elif busy == "antiwipe":
        conn.antiwipe.state = "healing"
    elif busy == "boss":
        conn.boss.active = lambda: True
    elif busy == "offline":
        conn.can_send = False
    else:
        store.set_flag("route_enabled:1", True)
    d = consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    assert d["action"] == "blocked" and d["reason"]
    assert conn.queued == []


def test_turning_a_mode_on_turns_the_level_route_off():
    _, _, _, store = make(mode=None)
    conn = Conn()
    store.set_flag("route_enabled:1", True)
    hm = HuntMode(conn, store, species_loader=species)
    hm.configure(mode="xp")
    assert store.get_flag("route_enabled:1") is False


def test_outland_mode_leaves_other_regions_immediately_even_if_they_give_more_xp():
    hm, conn, _, _ = make(mode="outland")
    d = consider(hm, [line("dragonite", 50_000), line("rattata", 40_000), line("out-comum", 1000)])
    assert d["slug"] == "out-comum"


def test_outland_mode_weighs_valuable_drops():
    hm, conn, _, _ = make(mode="outland")
    d = consider(hm, [line("out-comum", 1000, gold=100), line("out-rara", 1000, gold=100)])
    assert d["slug"] == "out-rara"                # mesmo XP e ouro: ganha quem solta o item caro


def test_outland_mode_combines_xp_gold_and_drops():
    hm, conn, _, _ = make(mode="outland")
    d = consider(hm, [line("out-comum", 10_000, gold=10_000), line("out-rara", 1000, gold=100)])
    assert d["slug"] == "out-comum"               # muito mais XP e ouro vence um drop melhor


def test_no_hunt_available_is_reported():
    hm, conn, _, _ = make(Conn(level=100), mode="outland")
    d = consider(hm, [line("out-comum", 1000)])
    assert d["action"] == "stay" and conn.queued == []
    assert any("Nenhuma hunt" in e["text"] for e in hm.events)


def test_config_validation_and_card():
    hm, *_ = make()
    for bad in ({"mode": "x"}, {"mode": "xp", "max_deaths": -1}, {"mode": "xp", "max_deaths": 500}):
        with pytest.raises(ValueError):
            hm.configure(**bad)
    hm.configure(mode="outland", max_deaths=3)
    card = hm.card()
    assert card["mode"] == "outland" and card["maxDeaths"] == 3 and card["log"]


def test_leaves_the_center_even_when_the_best_hunt_is_the_last_one():
    hm, conn, _, _ = make(Conn(current="dragonite"))
    conn.estado["noCentro"] = True
    conn.hunt.session = None
    d = consider(hm, [line("rattata", 1000), line("dragonite", 5000)])
    assert d["action"] == "switch" and conn.queued == ["dragonite"]


# ------------------------------------------------------------ ouro, espécie e drop
def test_gold_mode_goes_to_the_hunt_that_pays_the_most():
    hm, conn, _, _ = make(mode="gold")
    consider(hm, [line("rattata", 9000, gold=100), line("dragonite", 1000, gold=5000)])
    assert conn.queued == ["dragonite"]


def test_species_mode_goes_where_that_pokemon_shows_up_most_per_hour():
    hunts = [
        {"slug": "mista", "nome": "Mista", "area": "kanto", "nivel": 1,
         "especies": [{"pokeId": 149, "nome": "Dragonite", "pontos": 1}, {"pokeId": 19, "nome": "Rattata", "pontos": 9}]},
        {"slug": "ninho", "nome": "Ninho", "area": "kanto", "nivel": 1,
         "especies": [{"pokeId": 149, "nome": "Dragonite", "pontos": 10}]},
        {"slug": "rattata", "nome": "Rattata", "area": "kanto", "nivel": 1,
         "especies": [{"pokeId": 19, "nome": "Rattata", "pontos": 10}]},
    ]
    conn = Conn()
    conn.hunts = hunts
    hm, conn, _, _ = make(conn, mode="species", species="dragonite")
    consider(hm, [line("mista", 9000, kph=300), line("ninho", 100, kph=100), line("rattata", 99999, kph=900)])
    assert conn.queued == ["ninho"]          # 100 Dragonite/h contra 30/h na mista


def test_drop_mode_goes_where_the_item_drops_most_per_hour():
    hm, conn, _, _ = make(mode="drop", drop="gema velha")
    consider(hm, [line("out-comum", 9000, kph=900), line("out-rara", 100, kph=10), line("rattata", 99999, kph=900)])
    assert conn.queued == ["out-rara"]


def test_a_target_that_no_open_hunt_has_keeps_the_account_where_it_is():
    hm, conn, _, _ = make(mode="species", species="Mew")
    result = consider(hm, [line("rattata", 9000), line("dragonite", 1000)])
    assert result["action"] == "stay" and "Mew" in result["reason"]
    assert conn.queued == []


def test_species_and_drop_modes_require_a_target():
    hm, _, _, _ = make(mode=None)
    with pytest.raises(ValueError):
        hm.configure(mode="species")
    with pytest.raises(ValueError):
        hm.configure(mode="drop", drop="  ")


# ---------------------------------------------------------------- territórios considerados
def test_only_the_chosen_territories_are_considered_for_xp():
    hm, conn, clock, store = make(mode="xp", regions=["kanto"])
    # a melhor hunt do jogo é em Outland, mas Outland não está marcada
    lines = [line("rattata", 10), line("dragonite", 100), line("out-comum", 900)]
    asyncio.run(hm.consider(lines))
    assert conn.queued == ["dragonite"]


def test_without_a_territory_list_every_territory_counts():
    hm, conn, clock, store = make(mode="xp")
    asyncio.run(hm.consider([line("rattata", 10), line("dragonite", 100), line("out-comum", 900)]))
    assert conn.queued == ["out-comum"]


def test_the_territory_filter_also_applies_to_gold_and_drop():
    hm, conn, clock, store = make(mode="gold", regions=["outland"])
    asyncio.run(hm.consider([line("dragonite", 100, gold=9_000), line("out-comum", 10, gold=50)]))
    assert conn.queued == ["out-comum"]
    hm2, conn2, _, _ = make(mode="drop", drop="Gema Velha", regions=["kanto"])
    asyncio.run(hm2.consider([line("out-rara", 100), line("rattata", 100)]))
    assert conn2.queued == []                                          # o drop só existe numa hunt de Outland


def test_the_regions_are_saved_cleaned_and_validated():
    hm, conn, clock, store = make(mode="xp", regions=["kanto", "kanto", "outland"])
    assert hm.config()["regions"] == ["kanto", "outland"]
    with pytest.raises(ValueError):
        hm.configure(mode="xp", regions=["atlantida"])
    hm.configure(mode="xp", regions=[])
    assert hm.config()["regions"] == []
    hm.configure(mode="gold")                                          # não mexer nas regiões ao trocar só o modo
    assert hm.config()["regions"] == []


# ------------------------------------------------------------ mais abates por minuto
def test_kills_mode_goes_to_the_hunt_with_the_most_kills_per_minute_whatever_the_xp_and_gold():
    hm, conn, _, _ = make(Conn(current="dragonite"), mode="kills")
    consider(hm, [line("dragonite", 90_000, gold=9_000, kph=300), line("rattata", 10, gold=10, kph=1_200)])
    assert conn.queued == ["rattata"]


def test_kills_mode_in_outland_skips_other_territories_and_hunts_that_kill_the_team():
    hm, conn, _, _ = make(mode="kills", regions=["outland"], max_deaths=1)
    consider(hm, [line("rattata", 10, kph=5_000), line("out-comum", 10, kph=900, deaths=6), line("out-rara", 10, kph=400)])
    assert conn.queued == ["out-rara"]                 # a mais rápida de Outland arrisca demais; Kanto nem entra


def test_kills_mode_waits_for_a_real_gain_before_leaving_the_current_hunt():
    hm, conn, _, _ = make(mode="kills")
    hm.pending_switch = False
    consider(hm, [line("rattata", 10, kph=1_000), line("dragonite", 10, kph=1_050)])
    assert conn.queued == []                           # 5% a mais não paga a troca


def test_kills_mode_status_tells_the_kills_per_minute():
    hm, conn, _, _ = make(mode="kills")
    hm.pending_switch = False
    consider(hm, [line("rattata", 10, kph=1_200)])
    status = hm.status()
    assert "Mais abates por minuto" in status["text"] and "20 abates/min" in status["text"]
    consider(hm, [line("rattata", 10, kph=450)])
    assert "7,5 abates/min" in hm.status()["text"]


def test_kills_mode_has_a_name_and_a_profile_summary():
    from hunt_mode import MODE_NAMES
    from profiles import summary

    assert MODE_NAMES["kills"] == "Mais abates por minuto"
    assert "abates" in summary({"huntMode": {"mode": "kills"}})
