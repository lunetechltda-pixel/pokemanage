import json

import pytest

from test_actions_api import H, env  # noqa: F401  (fixture: 1 conta online com FakeWS, sem rede)


def _auto_frames(conn):
    return [m for m in conn.hunt._ws.sent if m["t"] == "auto.set"]


def _create(c, acc_id, name="Perfil XP"):
    return c.post("/api/profiles", json={"name": name, "fromAccount": acc_id}, headers=H)


def test_requires_login(env):  # noqa: F811
    c, *_ = env
    assert c.get("/api/profiles").status_code == 401


def test_create_captures_current_account(env):  # noqa: F811
    c, conn, acc_id, store = env
    conn.estado["automation"].update(autoRevive=True, autoBallSemParar=True, reviveIds=[206])
    store.set_setting(f"antiwipe_mode:{acc_id}", "center")
    store.set_route(acc_id, [{"level": 100, "slug": "shellder"}])
    store.set_flag(f"route_enabled:{acc_id}", True)
    r = _create(c, acc_id).json()
    assert r["ok"] and r["profile"]["name"] == "Perfil XP"
    data = store.get_setting("profiles_json")
    p = json.loads(data)[0]["data"]
    assert p["hunt"] == "shellder"
    assert p["automation"]["autoRevive"] is True and p["automation"]["reviveIds"] == [206]
    assert p["automation"]["potionIds"] == [200] and p["automation"]["ballIds"] == [1]
    assert p["antiwipeMode"] == "center"
    assert p["route"] == {"enabled": True, "steps": [{"level": 100, "slug": "shellder"}]}
    assert p["options"]["potion_restock_threshold"] == 10


def test_list_shows_profiles_and_active(env):  # noqa: F811
    c, _, acc_id, _ = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    r = c.get("/api/profiles", headers=H).json()
    assert [p["name"] for p in r["profiles"]] == ["Perfil XP"]
    assert r["active"] == {f"acc{acc_id}": pid}


def test_apply_sends_game_settings_without_restart(env):  # noqa: F811
    c, conn, acc_id, _ = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    conn.estado["automation"].update(hpLimiar=0.9, autoRevive=False)   # a conta mudou depois
    r = c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H).json()
    assert r["ok"] and r["restart"] is False
    (frame,) = _auto_frames(conn)
    assert frame["hpLimiar"] == 0.4 and frame["potionIds"] == [200] and frame["lootTravado"] == [7]


def test_apply_sends_auto_sell_only_when_it_differs(env):  # noqa: F811
    c, conn, acc_id, _ = env
    conn.estado["automation"]["autoVendaDepot"] = True
    pid = _create(c, acc_id).json()["profile"]["id"]
    conn.estado["automation"]["autoVendaDepot"] = False
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert {"t": "shop.autoVendaDepot", "ativo": True} in conn.hunt._ws.sent


def test_apply_restores_route_and_antiwipe_mode_and_queues_hunt(env):  # noqa: F811
    c, conn, acc_id, store = env
    store.set_route(acc_id, [{"level": 100, "slug": "lapras"}])
    store.set_flag(f"route_enabled:{acc_id}", True)
    store.set_setting(f"antiwipe_mode:{acc_id}", "center")
    pid = _create(c, acc_id).json()["profile"]["id"]
    store.set_route(acc_id, [])
    store.set_flag(f"route_enabled:{acc_id}", False)
    store.set_setting(f"antiwipe_mode:{acc_id}", "off")
    conn.estado["huntSlug"] = "lapras"            # a conta está noutra hunt
    r = c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H).json()
    assert r["ok"]
    assert [(s["level"], s["slug"]) for s in store.list_route(acc_id)] == [(100, "lapras")]
    assert store.get_flag(f"route_enabled:{acc_id}") is True
    assert store.get_setting(f"antiwipe_mode:{acc_id}") == "center"
    assert conn.pending_hunt == "shellder"        # a hunt do perfil entra na fila


def test_apply_skips_unknown_hunt_and_route_slug_with_warning(env):  # noqa: F811
    c, conn, acc_id, store = env
    store.set_route(acc_id, [{"level": 100, "slug": "lapras"}])
    pid = _create(c, acc_id).json()["profile"]["id"]
    conn.hunts[:] = [h for h in conn.hunts if h["slug"] != "lapras"]
    r = c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H).json()
    assert r["ok"] and any("lapras" in w for w in r["warnings"])


def test_apply_with_option_changes_restarts_and_saves_options(env):  # noqa: F811
    c, conn, acc_id, store = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    store.update_account(acc_id, {"options": {"ball_restock_max": 500, "ball_restock_threshold": 7}})
    r = c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H).json()
    assert r["ok"] and r["restart"] is True
    opts = store.get_account(acc_id)["options"]
    assert opts["ball_restock_max"] == 0 and opts["ball_restock_threshold"] == 10


def test_apply_offline_409_and_unknown_profile_404(env):  # noqa: F811
    from connection import State

    c, conn, acc_id, _ = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    assert c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": 999}, headers=H).status_code == 404
    conn.state = State.DISCONNECTED
    assert c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H).status_code == 409


def test_name_rules_rename_and_delete(env):  # noqa: F811
    c, _, acc_id, _ = env
    assert _create(c, acc_id, "  ").status_code == 400
    pid = _create(c, acc_id, "A").json()["profile"]["id"]
    assert _create(c, acc_id, "a").status_code == 409                       # nome repetido (sem diferenciar maiúsculas)
    assert c.patch(f"/api/profiles/{pid}", json={"name": "Farm Gemas"}, headers=H).json()["ok"]
    assert c.get("/api/profiles", headers=H).json()["profiles"][0]["name"] == "Farm Gemas"
    assert c.delete(f"/api/profiles/{pid}", headers=H).json()["ok"]
    assert c.get("/api/profiles", headers=H).json()["profiles"] == []
    assert c.delete(f"/api/profiles/{pid}", headers=H).status_code == 404


def test_profile_limit(env):  # noqa: F811
    c, _, acc_id, _ = env
    for i in range(20):
        assert _create(c, acc_id, f"P{i}").status_code == 200
    assert _create(c, acc_id, "P20").status_code == 409


def test_deleting_profile_clears_active_marker(env):  # noqa: F811
    c, _, acc_id, _ = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    c.delete(f"/api/profiles/{pid}", headers=H)
    assert c.get("/api/profiles", headers=H).json()["active"] == {}


# ------------------------------------------------------------ Torre, Raid, venda no Market e modo de hunt
def _setup_all(store, acc_id):
    store.set_setting(f"towerraid:{acc_id}", json.dumps({"raid": True, "tower": True, "target": 30, "hour": 23, "minute": 33}))
    store.set_setting(f"marketsell:{acc_id}", json.dumps({"on": True, "rules": [{"itemId": 209, "strategy": "fixed", "value": 5}]}))
    store.set_setting(f"huntmode:{acc_id}", json.dumps({"mode": "xp", "maxDeaths": 2}))
    store.set_setting(f"autoevo:{acc_id}", json.dumps({"on": True, "minPotency": 3}))
    store.set_setting(f"capfilter:{acc_id}", json.dumps({"mode": "only", "species": ["Dratini"]}))


# O filtro de captura não entra: a captura é sempre de tudo (ver test_applying_always_catches_everything).
KEYS = ("towerraid", "marketsell", "huntmode", "autoevo")


def _read(store, acc_id):
    return {k: json.loads(store.get_setting(f"{k}:{acc_id}") or "{}") for k in KEYS}


def test_profile_carries_tower_raid_market_rules_hunt_mode_evolve_and_filter(env):  # noqa: F811
    c, _, acc_id, store = env
    _setup_all(store, acc_id)
    saved = _read(store, acc_id)
    r = _create(c, acc_id).json()
    for text in ("modo XP", "Torre 30 às 23:33", "Raid", "Market (1)"):
        assert text in r["profile"]["summary"], r["profile"]["summary"]
    for k in KEYS:
        store.set_setting(f"{k}:{acc_id}", "{}")
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": r["profile"]["id"]}, headers=H)
    # a venda não vem mais do perfil de Hunt (fica nos perfis de venda): ele não a restaura nem a apaga
    assert _read(store, acc_id) == {**saved, "marketsell": {}}


def test_profile_saved_without_a_feature_turns_it_off_when_applied(env):  # noqa: F811
    c, _, acc_id, store = env
    pid = _create(c, acc_id).json()["profile"]["id"]      # conta sem nada disso ligado
    _setup_all(store, acc_id)
    sale = _read(store, acc_id)["marketsell"]
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    # tudo desliga, menos a venda: as regras (e a reserva) da conta não são apagadas por um perfil de Hunt
    assert _read(store, acc_id) == {**{k: {} for k in KEYS}, "marketsell": sale}
    assert sale["rules"], "o teste precisa partir de uma conta que vende"


def test_a_hunt_profile_never_rewrites_the_account_sale_rules(env):  # noqa: F811
    """Perfil de Hunt antigo ainda trazia `marketSell`: aplicá-lo apagava a reserva que a pessoa pôs na conta."""
    c, _, acc_id, store = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    mine = {"on": True, "rules": [{"itemId": 70000, "strategy": "undercut", "value": 1, "reserve": 6}]}
    store.set_setting(f"marketsell:{acc_id}", json.dumps(mine))
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert json.loads(store.get_setting(f"marketsell:{acc_id}")) == mine


def test_old_profile_without_these_sections_leaves_them_alone(env):  # noqa: F811
    c, _, acc_id, store = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    profiles = json.loads(store.get_setting("profiles_json"))
    for k in ("towerRaid", "marketSell", "huntMode", "autoEvolve", "captureFilter"):
        profiles[0]["data"].pop(k)
    store.set_setting("profiles_json", json.dumps(profiles))
    _setup_all(store, acc_id)
    before = _read(store, acc_id)
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert _read(store, acc_id) == before


def test_applying_always_catches_everything(env):  # noqa: F811
    c, _, acc_id, store = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    store.set_setting(f"capfilter:{acc_id}", json.dumps({"mode": "only", "species": ["Dratini"]}))   # sobra de antes
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert json.loads(store.get_setting(f"capfilter:{acc_id}")) == {"mode": "all", "species": []}


def test_profile_with_hunt_mode_leaves_the_hunt_to_the_mode_and_turns_the_route_off(env):  # noqa: F811
    c, conn, acc_id, store = env
    store.set_setting(f"huntmode:{acc_id}", json.dumps({"mode": "outland"}))
    store.set_route(acc_id, [{"level": 100, "slug": "lapras"}])
    store.set_flag(f"route_enabled:{acc_id}", True)
    pid = _create(c, acc_id).json()["profile"]["id"]
    conn.estado["huntSlug"] = "lapras"
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert conn.pending_hunt is None                      # não força a hunt fixa do perfil
    assert store.get_flag(f"route_enabled:{acc_id}") is False


def test_profile_none_stops_hunting_and_buying_at_once(env):  # noqa: F811
    c, conn, acc_id, store = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    store.set_setting(f"huntmode:{acc_id}", json.dumps({"mode": "xp", "species": "", "drop": "", "regions": []}))
    store.set_flag(f"route_enabled:{acc_id}", True)
    store.set_flag(f"return_to_hunt:{acc_id}", True)
    conn.pending_hunt = "shellder"

    r = c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": 0}, headers=H)

    assert r.status_code == 200 and r.json()["ok"]
    assert conn.control.off is True and conn.may_hunt() is False
    assert conn.pending_hunt is None and conn.pending_center is True
    assert json.loads(store.get_setting(f"huntmode:{acc_id}"))["mode"] == "off"
    assert not store.get_flag(f"route_enabled:{acc_id}") and not store.get_flag(f"return_to_hunt:{acc_id}")
    listed = c.get("/api/profiles", headers=H).json()
    assert listed["off"] == [f"acc{acc_id}"] and listed["active"] == {}


def test_choosing_a_profile_again_lets_the_account_hunt(env):  # noqa: F811
    c, conn, acc_id, _ = env
    pid = _create(c, acc_id).json()["profile"]["id"]
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": 0}, headers=H)
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": pid}, headers=H)
    assert conn.control.off is False and conn.pending_center is False
    assert c.get("/api/profiles", headers=H).json()["off"] == []


def test_an_offline_account_can_still_be_set_to_none(env):  # noqa: F811
    c, _, acc_id, store = env
    store.set_flag(f"hunt_off:{acc_id}", False)
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": 0}, headers=H)
    assert store.get_flag(f"hunt_off:{acc_id}")
