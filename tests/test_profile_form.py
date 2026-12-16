"""Perfis montados no editor (sem copiar de uma conta)."""
import json

import actions_api
from test_actions_api import H, env  # noqa: F401  (fixture: 1 conta online com FakeWS, sem rede)


def form(**changes):
    base = {
        "potion": {"use": True, "id": 202, "hp": 55, "buy": True, "min": 30, "max": 300},
        "revive": {"use": True, "protect": "revive", "buy": True, "min": 5, "max": 40},
        "ball": {"id": 4, "buy": True, "min": 50, "max": 500, "mode": "bot"},
        "keepPlaying": True,
        "hunt": {"mode": "gold", "species": "", "drop": "", "maxDeaths": 0.5, "bestiaryMin": 25_000, "bestiaryMax": 30_000,
                 "regions": ["kanto", "johto"]},
    }
    for k, v in changes.items():
        base[k] = {**base[k], **v} if isinstance(v, dict) else v
    return base


def create(c, f=None, name="Farm Ouro Outland"):
    return c.post("/api/profiles", json={"name": name, "form": f or form()}, headers=H)


def setting(store, key):
    return json.loads(store.get_setting(key) or "{}")


def test_a_profile_built_in_the_editor_reads_back_the_same(env):  # noqa: F811
    c, *_ = env
    pid = create(c).json()["profile"]["id"]
    got = c.get(f"/api/profiles/{pid}", headers=H).json()
    assert got["name"] == "Farm Ouro Outland" and got["form"] == form()


def test_the_summary_says_what_the_profile_does(env):  # noqa: F811
    c, *_ = env
    summary = create(c).json()["profile"]["summary"]
    for text in ("modo Ouro", "poção até 55% HP", "Revive"):
        assert text in summary, summary


def test_applying_it_configures_the_account(env):  # noqa: F811
    c, _, acc_id, store = env
    store.set_setting(f"capcaught:{acc_id}", '["dratini"]')
    pid = create(c).json()["profile"]["id"]
    assert c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H).json()["ok"]
    hunt = setting(store, f"huntmode:{acc_id}")
    assert hunt["mode"] == "gold" and hunt["maxDeaths"] == 0.5
    assert hunt["regions"] == ["kanto", "johto"]
    assert setting(store, f"capfilter:{acc_id}") == {"mode": "all", "species": []}     # captura tudo, sempre
    assert store.get_setting(f"capcaught:{acc_id}") == ""          # perfil novo começa a caça do zero
    assert store.get_setting(f"antiwipe_mode:{acc_id}") == "revive"
    assert store.get_flag(f"return_to_hunt:{acc_id}") is True
    opts = store.get_account(acc_id)["options"]
    assert opts["potion_id"] == 202 and opts["potion_restock_threshold"] == 30 and opts["potion_restock_max"] == 300
    assert opts["ball_id"] == 4 and opts["auto_revive_restock"] is True and opts["revive_restock_max"] == 40
    assert opts.get("auto_catch", True) is True                    # padrão: só grava o que muda


def test_the_bot_always_catches_and_old_capture_settings_are_ignored(env):  # noqa: F811
    c, _, acc_id, store = env
    old = form()
    old["capture"] = {"mode": "none", "species": [], "once": False}      # formulário de uma versão anterior
    pid = create(c, old).json()["profile"]["id"]
    data = profile_data(store, pid)
    assert data["options"]["auto_catch"] is True
    assert data["captureFilter"] == {"mode": "all", "species": []}
    assert data["automation"]["autoBallAteCapturar"] is False and data["automation"]["autoBallSemParar"] is False
    got = c.get(f"/api/profiles/{pid}", headers=H).json()["form"]
    assert "capture" not in got and got["ball"]["mode"] == "bot"


def test_buying_balls_is_its_own_switch_and_does_not_depend_on_capturing(env):  # noqa: F811
    c, _, acc_id, store = env
    off = create(c, form(ball={"buy": False}), name="Sem comprar").json()["profile"]["id"]
    assert profile_data(store, off)["options"]["auto_ball_restock"] is False
    assert profile_data(store, off)["options"]["auto_catch"] is True    # sem comprar, ainda joga as bolas que tem
    on = create(c, form(ball={"buy": True}), name="Comprando").json()["profile"]["id"]
    assert profile_data(store, on)["options"]["auto_ball_restock"] is True
    assert c.get(f"/api/profiles/{off}", headers=H).json()["form"]["ball"]["buy"] is False


def test_the_territories_to_consider_are_checked_and_saved(env):  # noqa: F811
    c, *_ = env
    r = create(c, form(hunt={"regions": ["kanto", "atlantida"]}))
    assert r.status_code == 400 and "territ" in r.json()["error"].lower()
    ok = create(c, form(hunt={"regions": ["kanto", "kanto", "outland"]}), name="Territorios").json()["profile"]["id"]
    assert c.get(f"/api/profiles/{ok}", headers=H).json()["form"]["hunt"]["regions"] == ["kanto", "outland"]
    every = create(c, form(hunt={"regions": []}), name="Todos").json()["profile"]["id"]
    assert c.get(f"/api/profiles/{every}", headers=H).json()["form"]["hunt"]["regions"] == []


def test_the_editor_gets_the_list_of_territories(env):  # noqa: F811
    c, *_ = env
    j = c.get("/api/profiles/options", headers=H).json()
    ids = [r["id"] for r in j["regions"]]
    assert ids[:2] == ["kanto", "outland"] and "johto" in ids and all(r["label"] for r in j["regions"])


def test_protection_picks_the_team_leader_when_the_account_has_no_main_pokemon(env):  # noqa: F811
    c, conn, acc_id, store = env
    conn.estado["pokemons"] = [{"id": 9, "nome": "Rattata", "slot": 1}, {"id": 7, "nome": "Charizard", "slot": 0}]
    pid = create(c).json()["profile"]["id"]
    r = c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H).json()
    assert store.get_setting(f"focus_id:{acc_id}") == "7"
    assert any("Charizard" in w for w in r["warnings"])


def test_protection_picks_the_pokemon_in_use_not_the_first_slot(env):  # noqa: F811
    """O bug do Typhlosion/Tyranitar: o primeiro slot virava Foco mesmo com outro em campo. E o Foco padrão
    nunca vira o principal da guarda do líder."""
    c, conn, acc_id, store = env
    conn.estado["pokemons"] = [{"id": 1, "nome": "Tyranitar", "slot": 0}, {"id": 2, "nome": "Typhlosion", "slot": 1}]
    conn.estado["activeId"] = 2
    pid = create(c).json()["profile"]["id"]
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert store.get_setting(f"focus_id:{acc_id}") == "2"
    assert store.get_setting(f"lead_id:{acc_id}").strip() == ""


def test_a_chosen_main_pokemon_is_kept(env):  # noqa: F811
    c, conn, acc_id, store = env
    conn.estado["pokemons"] = [{"id": 7, "nome": "Charizard", "slot": 0}]
    store.set_setting(f"focus_id:{acc_id}", "99")
    pid = create(c).json()["profile"]["id"]
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert store.get_setting(f"focus_id:{acc_id}") == "99"


def test_a_hunt_mode_turns_the_level_route_off(env):  # noqa: F811
    c, _, acc_id, store = env
    store.set_route(acc_id, [{"level": 100, "slug": "lapras"}])
    store.set_flag(f"route_enabled:{acc_id}", True)
    pid = create(c).json()["profile"]["id"]
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert store.get_flag(f"route_enabled:{acc_id}") is False


def test_bad_values_are_refused_with_a_reason(env):  # noqa: F811
    c, *_ = env
    for bad in (form(hunt={"mode": "species", "species": ""}),
                form(hunt={"mode": "drop", "drop": ""}),
                form(hunt={"regions": "kanto"}),
                form(ball={"min": 100, "max": 50}),
                form(potion={"hp": 99})):
        r = create(c, bad)
        assert r.status_code == 400 and r.json()["error"], bad


def test_editing_changes_the_profile_and_keeps_what_the_editor_does_not_show(env):  # noqa: F811
    c, _, acc_id, store = env
    store.set_setting(f"towerraid:{acc_id}", json.dumps({"tower": True, "target": 30, "hour": 8, "minute": 0}))
    pid = c.post("/api/profiles", json={"name": "Copiado", "fromAccount": acc_id}, headers=H).json()["profile"]["id"]
    r = c.put(f"/api/profiles/{pid}", json={"name": "Editado", "form": form()}, headers=H)
    assert r.status_code == 200
    saved = json.loads(store.get_setting("profiles_json"))[0]
    assert saved["name"] == "Editado" and saved["data"]["towerRaid"]["target"] == 30
    assert saved["data"]["huntMode"]["mode"] == "gold" and "hunt" not in saved["data"]


def test_editing_a_missing_profile_is_404(env):  # noqa: F811
    c, *_ = env
    assert c.put("/api/profiles/999", json={"name": "x", "form": form()}, headers=H).status_code == 404
    assert c.get("/api/profiles/999", headers=H).status_code == 404


def test_the_editor_gets_the_lists_it_offers(env, monkeypatch):  # noqa: F811
    async def catalog():
        return {"full": {1: {"loot": [{"name": "Gema Velha"}, {"name": "Pena"}]}, 2: {"loot": [{"name": "Pena"}]}}}

    monkeypatch.setattr(actions_api, "load_catalog", catalog)
    c, *_ = env
    j = c.get("/api/profiles/options", headers=H).json()
    assert j["drops"] == ["Gema Velha", "Pena"]
    assert "Dratini" in j["species"]
    assert {b["id"] for b in j["balls"]} == {1, 2, 3, 4}
    assert 200 in {p["id"] for p in j["potions"]}
    assert j["defaults"]["hunt"]["mode"] == "xp"


# ---------------------------------------------------------------- modos de bola do jogo (VIP) e conta sem VIP
def profile_data(store, pid):
    import profiles as pf
    return pf.find(store, pid)["data"]


def test_the_three_ways_to_throw_the_ball(env):  # noqa: F811
    c, _, acc_id, store = env
    for mode, until, nonstop, bot in (("bot", False, False, True), ("until", True, False, False),
                                      ("nonstop", False, True, False)):
        pid = create(c, form(ball={"mode": mode}), name=f"Bola {mode}").json()["profile"]["id"]
        data = profile_data(store, pid)
        assert data["automation"]["autoBallAteCapturar"] is until
        assert data["automation"]["autoBallSemParar"] is nonstop
        assert data["options"]["auto_catch"] is bot          # no modo do jogo, quem joga é o jogo: o bot não repete
        assert data["captureFilter"] == {"mode": "all", "species": []}
        assert c.get(f"/api/profiles/{pid}", headers=H).json()["form"]["ball"]["mode"] == mode
    r = create(c, form(ball={"mode": "voando"}), name="Inválido")
    assert r.status_code == 400 and "bola" in r.json()["error"].lower()


def test_a_vip_account_keeps_the_game_ball_mode_and_a_free_one_falls_back_to_the_bot(env):  # noqa: F811
    c, conn, acc_id, store = env
    import profiles as pf
    stored = {"automation": {"autoBallSemParar": True, "autoPotion": True}, "options": {"auto_catch": False},
              "captureFilter": {"mode": "only", "species": ["Dratini"]}}
    conn.estado["servidorAgora"] = 1_000
    conn.estado["loja"] = {"vipAte": 9_999_999}
    warnings = []
    vip = pf._for_account(conn, stored, warnings)
    assert vip["automation"]["autoBallSemParar"] is True and vip["options"]["auto_catch"] is False
    assert vip["captureFilter"] == {"mode": "all", "species": []} and not warnings
    conn.estado["loja"] = {"vipAte": 0}
    free = pf._for_account(conn, stored, warnings)
    assert free["automation"]["autoBallSemParar"] is False and free["automation"]["autoPotion"] is True
    assert free["options"]["auto_catch"] is True              # a conta nunca fica sem jogar bola
    assert len(warnings) == 1 and "VIP" in warnings[0]
    plain = pf._for_account(conn, {"automation": {"autoPotion": True}}, [])
    assert plain["options"]["auto_catch"] is True


def test_the_editor_options_carry_real_item_icons(env):  # noqa: F811
    c, *_ = env
    j = c.get("/api/profiles/options", headers=H).json()
    assert all(b["icon"] for b in j["balls"])
    assert 200 in {p["id"] for p in j["potions"]} and all("icon" in p for p in j["potions"])
    assert {r["id"] for r in j["revives"]} == {205, 206} and all(r["name"] for r in j["revives"])
