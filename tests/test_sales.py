"""Perfis de venda e o catálogo de itens da aba Venda Automática."""
import json

from market_sell import normalize_rule, price_for
from test_actions_api import H, env  # noqa: F401  (fixture: 1 conta online com FakeWS, sem rede)

STONE = {"itemId": 209, "strategy": "market_pct", "value": 99, "reserve": 3, "moeda": "gold"}


def create(c, rules=None, name="Venda Rápida 99%"):
    return c.post("/api/sales/profiles", json={"name": name, "rules": rules or [STONE]}, headers=H)


def sell_config(store, acc_id):
    return json.loads(store.get_setting(f"marketsell:{acc_id}") or "{}")


def apply(c, acc_id, pid):
    return c.post(f"/api/accounts/{acc_id}/sale-profile", json={"profileId": pid}, headers=H)


# ------------------------------------------------------------ preço "% do mercado"
def test_percent_of_market_prices_from_the_cheapest_listing():
    assert price_for(normalize_rule({**STONE, "value": 100}), lowest=1000, avg=5000) == 1000
    assert price_for(normalize_rule({**STONE, "value": 95}), lowest=1000, avg=5000) == 950


def test_percent_of_market_falls_back_to_the_average_when_nobody_is_selling():
    assert price_for(normalize_rule(STONE), lowest=None, avg=1000) == 990
    assert price_for(normalize_rule(STONE), lowest=None, avg=None) is None


def test_percent_of_market_respects_the_minimum_price():
    assert price_for(normalize_rule({**STONE, "minPrice": 995}), lowest=1000, avg=None) is None


# ------------------------------------------------------------ perfis de venda
def test_requires_login(env):  # noqa: F811
    c, *_ = env
    assert c.get("/api/sales/profiles").status_code == 401
    assert c.get("/api/sales/catalog").status_code == 401


def test_applying_a_sale_profile_turns_selling_on_with_its_rules(env):  # noqa: F811
    c, _, acc_id, store = env
    pid = create(c).json()["profile"]["id"]
    assert apply(c, acc_id, pid).json()["ok"]
    cfg = sell_config(store, acc_id)
    assert cfg["on"] is True and cfg["rules"][0]["itemId"] == 209 and cfg["rules"][0]["reserve"] == 3
    listed = c.get("/api/sales/profiles", headers=H).json()
    assert listed["active"] == {f"acc{acc_id}": pid}
    assert listed["profiles"][0]["rules"][0]["strategy"] == "market_pct"


def test_choosing_none_stops_selling(env):  # noqa: F811
    c, _, acc_id, store = env
    apply(c, acc_id, create(c).json()["profile"]["id"])
    assert apply(c, acc_id, 0).json()["ok"]
    assert sell_config(store, acc_id)["on"] is False
    assert c.get("/api/sales/profiles", headers=H).json()["active"] == {}


def test_editing_a_sale_profile_updates_the_accounts_that_use_it(env):  # noqa: F811
    c, _, acc_id, store = env
    pid = create(c).json()["profile"]["id"]
    apply(c, acc_id, pid)
    new = {**STONE, "strategy": "fixed", "value": 12345, "moeda": "orb"}
    assert c.put(f"/api/sales/profiles/{pid}", json={"name": "Tokens", "rules": [new]}, headers=H).json()["ok"]
    rule = sell_config(store, acc_id)["rules"][0]
    assert rule["value"] == 12345 and rule["moeda"] == "orb"


def test_deleting_a_sale_profile_stops_the_selling_it_started(env):  # noqa: F811
    c, _, acc_id, store = env
    pid = create(c).json()["profile"]["id"]
    apply(c, acc_id, pid)
    assert c.delete(f"/api/sales/profiles/{pid}", headers=H).json()["ok"]
    assert sell_config(store, acc_id)["on"] is False
    assert c.get("/api/sales/profiles", headers=H).json() ["profiles"] == []


def test_bad_sale_profiles_are_refused(env):  # noqa: F811
    c, _, acc_id, _ = env
    assert create(c, name="  ").status_code == 400
    assert create(c, [STONE, STONE]).status_code == 400
    assert create(c, [{**STONE, "value": 0}]).status_code == 400
    create(c)
    assert create(c).status_code == 409
    assert apply(c, acc_id, 999).status_code == 404
    assert apply(c, 999, 0).status_code == 404


def test_an_automation_profile_does_not_override_the_chosen_sale_profile(env):  # noqa: F811
    c, _, acc_id, store = env
    store.set_setting(f"marketsell:{acc_id}", json.dumps({"on": False, "rules": []}))
    auto = c.post("/api/profiles", json={"name": "Copiado", "fromAccount": acc_id}, headers=H).json()["profile"]["id"]
    apply(c, acc_id, create(c).json()["profile"]["id"])
    c.post(f"/api/accounts/{acc_id}/profile", json={"profileId": auto}, headers=H)
    assert sell_config(store, acc_id)["on"] is True


# ------------------------------------------------------------ catálogo
class Market:
    async def medias(self):
        return {"medias": {"209": {"gold": {"media": 1500.4}, "orb": {"media": 3}}}}


def test_catalog_lists_items_by_category_with_price_and_stock(env):  # noqa: F811
    c, conn, _, _ = env
    conn.market = Market()
    conn.estado["items"] = {"209": 7}
    j = c.get("/api/sales/catalog", headers=H).json()
    assert [k["id"] for k in j["categories"]] == ["stones", "tokens", "fragments", "rare", "other"]
    items = {i["id"]: i for i in j["items"]}
    assert 20 < len(items) < 200 and j["pricesOk"] is True          # só o que ainda existe no jogo
    stone = next(i for i in j["items"] if i["name"] == "Fire Stone")
    assert stone["category"] == "stones" and stone["icon"]
    assert next(i for i in j["items"] if i["name"] == "Bronze Boss Token")["category"] == "tokens"
    assert items[209]["gold"] == 1500 and items[209]["orb"] == 3 and items[209]["stock"] == 7


def test_catalog_still_lists_items_when_prices_are_unavailable(env):  # noqa: F811
    class Down:
        async def medias(self):
            raise TimeoutError

    c, conn, _, _ = env
    conn.market = Down()
    j = c.get("/api/sales/catalog", headers=H).json()
    assert j["pricesOk"] is False and {"Fire Stone", "Bronze Boss Token"} <= {i["name"] for i in j["items"]}


def test_accounts_selling_with_rules_outside_a_profile_are_reported(env):  # noqa: F811
    c, _, acc_id, store = env
    store.set_setting(f"marketsell:{acc_id}", json.dumps({"on": True, "rules": [STONE]}))
    assert c.get("/api/sales/profiles", headers=H).json()["custom"] == [f"acc{acc_id}"]
    apply(c, acc_id, create(c).json()["profile"]["id"])
    assert c.get("/api/sales/profiles", headers=H).json()["custom"] == []


def test_catalog_brings_live_prices_and_what_my_accounts_are_selling(env):  # noqa: F811
    class Live(Market):
        async def itens(self):
            return {"resumo": {"209": {"anuncios": 4, "minGold": 1400, "minOrb": 2}}}

        async def meus(self):
            return {"linhas": [{"tipo": "item", "itemId": 209, "qtd": 3}, {"tipo": "item", "itemId": 209, "qtd": 2},
                               {"tipo": "pokemon", "itemId": None, "pokemonId": 5, "qtd": 1}]}

    c, conn, _, _ = env
    conn.market = Live()
    items = {i["id"]: i for i in c.get("/api/sales/catalog", headers=H).json()["items"]}
    assert items[209]["minGold"] == 1400 and items[209]["minOrb"] == 2 and items[209]["listed"] == 5
    assert items[209]["gold"] == 1500


# ------------------------------------------------------------ chave geral do perfil
def switch(c, pid, on):
    return c.post(f"/api/sales/profiles/{pid}/enabled", json={"on": on}, headers=H)


def test_the_master_switch_stops_every_sale_of_the_profile_and_keeps_the_rules(env):  # noqa: F811
    c, _, acc_id, store = env
    pid = create(c).json()["profile"]["id"]
    apply(c, acc_id, pid)
    assert switch(c, pid, False).json()["ok"]
    cfg = sell_config(store, acc_id)
    assert cfg["on"] is False and cfg["rules"][0]["itemId"] == 209
    listed = c.get("/api/sales/profiles", headers=H).json()
    assert listed["profiles"][0]["enabled"] is False and listed["active"] == {f"acc{acc_id}": pid}
    # editar ou escolher de novo o perfil desligado não volta a vender sozinho
    c.put(f"/api/sales/profiles/{pid}", json={"name": "Tokens", "rules": [STONE]}, headers=H)
    apply(c, acc_id, pid)
    assert sell_config(store, acc_id)["on"] is False
    assert switch(c, pid, True).json()["ok"] and sell_config(store, acc_id)["on"] is True
    assert switch(c, 999, True).status_code == 404


def test_a_profile_saved_before_the_switch_existed_is_on(env):  # noqa: F811
    c, _, _, store = env
    store.set_setting("saleprofiles_json", json.dumps([{"id": 1, "name": "Antigo", "rules": [STONE]}]))
    assert c.get("/api/sales/profiles", headers=H).json()["profiles"][0]["enabled"] is True


# ------------------------------------------------------------ lista só com itens reais, em três abas
def catalog(c):
    return {i["id"]: i for i in c.get("/api/sales/catalog", headers=H).json()["items"]}


def test_the_list_has_the_three_groups_and_no_discontinued_loot(env):  # noqa: F811
    c, conn, _, _ = env
    conn.estado["items"] = {"6": 4}                       # "Bat Wing": loot antigo, mas a conta tem sobrando
    items = catalog(c)
    for main in (70000, 70011, 70012, 70014, 70015, 40530, 59194):
        assert items[main]["group"] == "main", main
    assert items[70014]["name"] == "Fragmento de Mega Stone"
    for stone in (53, 142, 133, 208, 209):
        assert items[stone]["group"] == "stones", stone
    assert items[6]["group"] == "other"
    assert 1 not in items and 4 not in items              # loot que o jogo não dropa mais e ninguém tem
    assert 5200 not in items or items[5200]["group"] == "other"


def test_old_loot_already_in_a_profile_stays_listed_so_it_can_be_turned_off(env):  # noqa: F811
    c, _, _, _ = env
    create(c, rules=[{**STONE, "itemId": 1}])
    assert catalog(c)[1]["group"] == "other"
