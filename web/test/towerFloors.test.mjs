import { test } from "node:test";
import assert from "node:assert/strict";
import { defaultSide, floorGroups, setFloor, sideOf } from "../src/lib/towerFloors.ts";

test("há um grupo e um chefe a cada dez andares até o máximo", () => {
  assert.deepEqual(floorGroups(10).map((g) => g.boss), [10]);
  assert.deepEqual(floorGroups(30).map((g) => g.boss), [10, 20, 30]);
  assert.deepEqual(floorGroups(20)[1].floors, [11, 12, 13, 14, 15, 16, 17, 18, 19]);
});

test("o andar segue a estratégia até ter escolha própria", () => {
  assert.equal(sideOf(3, {}, "defesa"), "defesa");
  assert.deepEqual(setFloor({}, 3, "dano", "defesa"), { 3: "dano" });
  assert.deepEqual(setFloor({ 3: "dano" }, 3, "defesa", "defesa"), {});
});

test("quem ainda usa a marcação antiga vê o lado que ela escolhe", () => {
  assert.equal(defaultSide(null, ["dano"]), "dano");
  assert.equal(defaultSide(null, ["cura"]), "defesa");
  assert.equal(defaultSide("defesa", ["dano"]), "defesa");
});
