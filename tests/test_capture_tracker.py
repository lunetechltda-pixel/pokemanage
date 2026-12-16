"""Contadores de captura da sessão: todos, P4 (4 IVs 32) e nota acima de 4."""
from capture_tracker import CaptureTracker

PERFECT4 = {"hp": 32, "atk": 32, "def": 32, "spAtk": 32, "spDef": 10, "speed": 5}
WEAK = {"hp": 1, "atk": 2, "def": 3, "spAtk": 4, "spDef": 5, "speed": 6}


def mon(pid, ivs=WEAK, nota=None):
    return {"id": pid, "speciesId": 25, "ivs": ivs, "quality": 1.0, "potencia": 1, **({"nota": nota} if nota is not None else {})}


def make(estado, **kw):
    t = CaptureTracker(clock=lambda: kw.get("now", [0.0])[0], grade=kw.get("grade", lambda pk: pk.get("nota")))
    t.reset(estado)
    return t


def test_counts_each_capture_and_classifies_the_pokemon_that_arrives():
    estado = {"pokemons": [mon(1)]}
    t = make(estado)
    t.caught()
    estado["pokemons"] = [mon(1), mon(2, PERFECT4, nota=7.5)]
    assert t.update(estado) is True
    assert t.counts() == {"total": 1, "checked": 1, "p4": 1, "p5": 0, "good": 1, "top": 0, "alert": 0}


def test_the_pokemon_may_arrive_before_the_capture_event():
    estado = {"pokemons": []}
    t = make(estado)
    estado["pokemons"] = [mon(2, nota=3.9)]
    t.update(estado)
    assert t.counts()["total"] == 0
    t.caught()
    assert t.counts() == {"total": 1, "checked": 1, "p4": 0, "p5": 0, "good": 0, "top": 0, "alert": 0}


def test_pokemon_that_were_not_captured_do_not_count():
    now = [0.0]
    estado = {"pokemons": []}
    t = make(estado, now=now)
    estado["pokemons"] = [mon(9, PERFECT4, nota=9)]          # comprado no Market
    t.update(estado)
    now[0] = 60.0
    t.caught()                                               # uma captura bem depois não "adota" o comprado
    assert t.counts() == {"total": 1, "checked": 0, "p4": 0, "p5": 0, "good": 0, "top": 0, "alert": 0}


def test_a_new_welcome_is_not_a_wave_of_captures():
    estado = {"pokemons": []}
    t = make(estado)
    t.caught()
    estado["pokemons"] = [mon(1), mon(2)]
    t.reset(estado)
    t.update(estado)
    assert t.counts()["checked"] == 0 and t.counts()["total"] == 1


def test_grade_waits_for_the_species_catalog():
    ready = [False]
    estado = {"pokemons": []}
    t = make(estado, grade=lambda pk: 6.0 if ready[0] else None)
    t.caught()
    estado["pokemons"] = [mon(3)]
    t.update(estado)
    assert t.counts()["checked"] == 0
    ready[0] = True
    t.update(estado)
    assert t.counts() == {"total": 1, "checked": 1, "p4": 0, "p5": 0, "good": 1, "top": 0, "alert": 0}


def test_counters_survive_a_restart_and_clear_with_the_session():
    estado = {"pokemons": []}
    t = make(estado)
    t.caught()
    estado["pokemons"] = [mon(2, PERFECT4, nota=5)]
    t.update(estado)
    other = make(estado)
    other.load(t.dump())
    assert other.counts() == t.counts()
    other.clear()
    assert other.counts() == {"total": 0, "checked": 0, "p4": 0, "p5": 0, "good": 0, "top": 0, "alert": 0}


def test_counts_five_perfect_ivs_and_the_top_grade():
    perfect5 = {**PERFECT4, "spDef": 32}
    estado = {"pokemons": []}
    t = make(estado)
    for pid, ivs, nota in ((2, PERFECT4, 8.4), (3, perfect5, 8.5), (4, WEAK, 9.6)):
        t.caught()
        estado["pokemons"] = [*estado["pokemons"], mon(pid, ivs, nota)]
        t.update(estado)
    c = t.counts()
    assert (c["p4"], c["p5"], c["top"]) == (2, 1, 2)
    again = make({"pokemons": []})
    again.load(t.dump())
    assert again.counts() == c
    again.load({"total": 4, "checked": 4, "p4": 1, "good": 2})     # sessão salva por versão anterior
    assert again.counts()["total"] == 4
