import pytest

from balls import BallManager
from capture_filter import CaptureFilter
from test_actions_api import H, env  # noqa: F401


class MemStore:
    def __init__(self):
        self.d = {}

    def get_setting(self, k):
        return self.d.get(k, "")

    def set_setting(self, k, v):
        self.d[k] = v


def cf(mode="all", species=()):
    f = CaptureFilter(MemStore(), 1)
    f.configure(mode=mode, species=list(species))
    return f


def test_default_allows_everything():
    f = CaptureFilter(MemStore(), 1)
    assert f.config() == {"mode": "all", "species": []}
    assert f.allows("Pidgey") and f.allows(None)


def test_only_mode_allows_listed_species_ignoring_case_and_spaces():
    f = cf("only", ["Dratini", " pikachu "])
    assert f.allows("dratini") and f.allows("Pikachu ") and not f.allows("Pidgey")
    assert f.allows(None) is True        # sem nome no evento: não arrisca perder a captura


def test_except_mode_blocks_listed_species():
    f = cf("except", ["Rattata", "Pidgey"])
    assert not f.allows("rattata") and f.allows("Dratini")


def test_validation():
    f = CaptureFilter(MemStore(), 1)
    with pytest.raises(ValueError):
        f.configure(mode="nope", species=[])
    with pytest.raises(ValueError):
        f.configure(mode="only", species=[])            # "só estes" sem nenhum: não capturaria nada
    f.configure(mode="except", species=["A", "a", "  "])
    assert f.config()["species"] == ["A"]               # repetidos e vazios saem


def test_ball_manager_ignores_corpse_when_filtered():
    bm = BallManager("a", {"balls": {"1": 5}}, (1,), allow=cf("only", ["Dratini"]).allows)
    bm.handle_frame({"t": "batalha", "ev": [{"k": "morte", "quem": "selvagem", "slot": 1, "nome": "Pidgey"},
                                           {"k": "morte", "quem": "selvagem", "slot": 2, "nome": "Dratini"}]})
    assert list(bm._corpses) == [2]


def test_ball_manager_without_filter_keeps_old_behaviour():
    bm = BallManager("a", {"balls": {"1": 5}}, (1,))
    bm.handle_frame({"t": "batalha", "ev": [{"k": "morte", "quem": "selvagem", "slot": 1, "nome": "Pidgey"}]})
    assert list(bm._corpses) == [1]


def test_api_roundtrip(env):  # noqa: F811
    c, conn, acc_id, store = env
    conn.capfilter = CaptureFilter(store, conn.acc.index)
    url = f"/api/accounts/{acc_id}/capture-filter"
    assert c.get(url, headers=H).json()["mode"] == "all"
    r = c.put(url, json={"mode": "only", "species": ["Dratini"]}, headers=H).json()
    assert r["ok"] and r["species"] == ["Dratini"]
    assert c.put(url, json={"mode": "only", "species": []}, headers=H).status_code == 400
    assert c.get("/api/accounts/999/capture-filter", headers=H).status_code == 404


# ------------------------------------------------------------ parar depois de capturar
def test_once_mode_stops_throwing_after_the_species_is_caught():
    f = CaptureFilter(MemStore(), 1)
    f.configure(mode="only", species=["Dratini", "Larvitar"], once=True)
    assert f.allows("Dratini") and f.allows("Larvitar")
    f.caught("dratini")
    assert not f.allows("Dratini") and f.allows("Larvitar")


def test_saving_the_filter_again_forgets_what_was_caught():
    f = CaptureFilter(MemStore(), 1)
    f.configure(mode="only", species=["Dratini"], once=True)
    f.caught("Dratini")
    f.configure(mode="only", species=["Dratini"], once=True)
    assert f.allows("Dratini")


def test_without_once_a_caught_species_keeps_being_captured():
    f = cf("only", ["Dratini"])
    f.caught("Dratini")
    assert f.allows("Dratini")


def test_ball_manager_reports_the_name_of_what_was_caught():
    caught = []
    b = BallManager("a", {}, (1,))
    b.on_caught = caught.append
    b.handle_frame({"t": "batalha", "ev": [{"k": "morte", "quem": "selvagem", "slot": 3, "nome": "Dratini"}]})
    b.handle_frame({"t": "batalha", "ev": [{"k": "bola", "slot": 3, "sucesso": True, "ballId": 1}]})
    assert caught == ["Dratini"]
