// Edição em massa do Mercado & Vendas. Rode na pasta web:  node --test test/salesbulk.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "sb-")), "sb.mjs");
await build({ entryPoints: ["src/lib/salesBulk.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { applyBulk, toggleAll, joinPercent, TABS, inTab } = await import(pathToFileURL(out).href);

const item = (id, category, o = {}) => ({ id, name: `item${id}`, icon: null, stock: 0, category, gold: 1000, orb: 5, ...o });
const ITEMS = [item(1, "stones"), item(2, "tokens"), item(3, "fragments"), item(4, "rare"), item(5, "other")];

test("marcar/desmarcar todos vale só para o que está na lista", () => {
  assert.deepEqual([...toggleAll(new Set(), [1, 2, 3])].sort(), [1, 2, 3]);
  assert.deepEqual([...toggleAll(new Set([1, 2, 3]), [1, 2, 3])], []);
  assert.deepEqual([...toggleAll(new Set([1, 9]), [1, 2])].sort(), [1, 2, 9]);   // parcial: completa
  assert.deepEqual([...toggleAll(new Set([1, 2, 9]), [1, 2])], [9]);              // todos marcados: só tira os da lista
});

test("aplicar em massa: moeda, 100% do mercado e guardar, e liga os itens marcados", () => {
  const rules = { 2: { itemId: 2, strategy: "market_pct", value: 90, reserve: 3, minPrice: 7, moeda: "orb" } };
  const r = applyBulk(rules, ITEMS, new Set([1, 2]), { moeda: "gold", kind: "percent", value: 100, reserve: 4 });
  assert.deepEqual(r[1], { itemId: 1, strategy: "market_pct", value: 100, reserve: 4, minPrice: 0, moeda: "gold", period: "7d" });
  assert.equal(r[2].moeda, "gold");
  assert.equal(r[2].value, 100);
  assert.equal(r[2].minPrice, 7);                   // o que não é da edição em massa fica como está
  assert.equal(r[3], undefined);                    // não marcado: não muda
  assert.ok(rules[2].moeda === "orb");              // não altera o original
});

test("em massa, o período da média vai para todos os marcados (e o preço fixo não leva período)", () => {
  const r = applyBulk({}, ITEMS, new Set([1, 2]), { moeda: "gold", kind: "percent", value: 95, reserve: 0, period: "24h" });
  assert.deepEqual([r[1].period, r[2].period], ["24h", "24h"]);
  const fixed = applyBulk({}, ITEMS, new Set([1]), { moeda: "gold", kind: "fixed", value: 2500, reserve: 0, period: "24h" });
  assert.equal("period" in fixed[1], false);
});

test("% customizada usa o número dado", () => {
  const r = applyBulk({}, ITEMS, new Set([1]), { moeda: "orb", kind: "percent", value: 99, reserve: 0 });
  assert.deepEqual([r[1].strategy, r[1].value, r[1].moeda], ["market_pct", 99, "orb"]);
});

test("preço fixo: o número dado, ou a média de cada item na moeda escolhida", () => {
  const r1 = applyBulk({}, ITEMS, new Set([1]), { moeda: "gold", kind: "fixed", value: 2500, reserve: 0 });
  assert.deepEqual([r1[1].strategy, r1[1].value], ["fixed", 2500]);
  const items = [item(1, "stones", { gold: 800, orb: 4 }), item(2, "tokens", { gold: null, orb: null })];
  const r2 = applyBulk({}, items, new Set([1, 2]), { moeda: "orb", kind: "fixed", value: 0, reserve: 0 });
  assert.equal(r2[1].value, 4);
  assert.equal(r2[2].value, 1);                     // sem média: nunca zero
});

test("o número do campo Guardar manda, mesmo para Boss Token", () => {
  const r = applyBulk({}, ITEMS, new Set([2]), { moeda: "gold", kind: "percent", value: 100, reserve: 0 });
  assert.equal(r[2].reserve, 0);                    // o número do campo manda
});

test("em massa, a porcentagem passa de 100 com o +% e nunca do limite", () => {
  const r = applyBulk({}, ITEMS, new Set([1]), { moeda: "gold", kind: "percent", value: joinPercent(100, 15), reserve: 0 });
  assert.deepEqual([r[1].strategy, r[1].value], ["market_pct", 115]);
  assert.equal(joinPercent(0, 0), 1);
});

test("as abas seguem o mercado do jogo, nesta ordem", () => {
  assert.deepEqual(TABS.map((t) => t.id), ["dashboard", "market", "stones", "fragments", "tokens", "other"]);
  assert.deepEqual(TABS.slice(0, 5).map((t) => t.label), ["Itens do Dashboard", "Itens no Mercado", "Pedras de Evolução", "Fragmentos", "Boss Token"]);
});

test("o item aparece em toda aba da sua lista e só nela", () => {
  const token = { groups: ["dashboard", "tokens", "market"] };
  assert.equal(inTab(token, "dashboard"), true);
  assert.equal(inTab(token, "tokens"), true);
  assert.equal(inTab(token, "stones"), false);
  assert.equal(inTab({ groups: ["other"] }, "dashboard"), false);
});
