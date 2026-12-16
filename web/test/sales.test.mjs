// Trava de prejuízo e controles de preço do Mercado & Vendas (a mesma regra do motor, em market_sell.py).
// Rode na pasta web:  node --test test/sales.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "sales-")), "sales.mjs");
await build({ entryPoints: ["src/lib/salesBulk.ts"], bundle: true, format: "esm", platform: "node", outfile: out, logLevel: "silent" });
const { referencePrice, lossOf, plannedPrice, periodAverage, PERIODS, percentParts, joinPercent, matchesFilter } = await import(pathToFileURL(out).href);

const item = { id: 209, name: "Fire Stone", category: "stones", stock: 3, gold: 1200, orb: 10, minGold: 1000, minOrb: 9, listed: 0 };
const rule = (patch = {}) => ({ itemId: 209, strategy: "market_pct", value: 100, reserve: 0, minPrice: 0, moeda: "gold", ...patch });

test("preço de mercado: despejo não baixa a referência e pedida absurda não vira preço", () => {
  assert.equal(referencePrice(1000, 1200), 1200);
  assert.equal(referencePrice(200, 1000), 1000);
  assert.equal(referencePrice(99999, 1000), 1000);
  assert.equal(referencePrice(1400, 1000), 1400);
  assert.equal(referencePrice(null, null), null);
});

test("abaixo de 70% do mercado pede confirmação, por preço fixo ou porcentagem", () => {
  assert.deepEqual(lossOf(rule({ strategy: "fixed", value: 500 }), item), { price: 500, ref: 1200 });
  assert.deepEqual(lossOf(rule({ value: 50 }), item), { price: 600, ref: 1200 });
  assert.equal(lossOf(rule({ strategy: "fixed", value: 840 }), item), null);
  assert.equal(lossOf(rule({ moeda: "orb", strategy: "fixed", value: 7 }), item), null);
  assert.deepEqual(lossOf(rule({ moeda: "orb", strategy: "fixed", value: 6 }), item), { price: 6, ref: 10 });
});

const withAvgs = { ...item, minGold: 2, avgs: { "24h": { gold: 1000, orb: 8 }, "3d": { gold: 920, orb: null }, "7d": { gold: 1100, orb: 9 } } };

test("o período escolhido manda: 24 horas, 3 dias ou 7 dias, e a opção é uma dessas três", () => {
  assert.deepEqual(PERIODS.map((p) => p.id), ["24h", "3d", "7d"]);
  assert.equal(periodAverage(withAvgs, "gold", "24h"), 1000);
  assert.equal(periodAverage(withAvgs, "gold", "3d"), 920);
  assert.equal(periodAverage(withAvgs, "orb", "7d"), 9);
});

test("sem vendas suficientes no período, vale a média de 7 dias do jogo", () => {
  assert.equal(periodAverage(withAvgs, "orb", "3d"), 10);
  assert.equal(periodAverage(item, "gold", "24h"), 1200);
  assert.equal(periodAverage({ ...item, gold: null }, "gold", "24h"), null);
});

test("o preço da porcentagem sai da média do período, nunca do menor anúncio (nem de um de 2 de ouro)", () => {
  assert.equal(plannedPrice(rule({ value: 90, period: "24h" }), withAvgs), 900);
  assert.equal(plannedPrice(rule({ value: 100, period: "3d" }), withAvgs), 920);
  assert.equal(plannedPrice(rule({ value: 100 }), withAvgs), 1100);                    // sem período: 7 dias
  assert.equal(plannedPrice(rule({ strategy: "avg_pct", value: 110, period: "24h" }), withAvgs), 1100);
  assert.equal(plannedPrice(rule({ strategy: "fixed", value: 777 }), withAvgs), 777);
});

test("a trava de 70% olha a média do período", () => {
  assert.equal(lossOf(rule({ value: 70, period: "24h" }), withAvgs), null);
  assert.deepEqual(lossOf(rule({ value: 50, period: "24h" }), withAvgs), { price: 500, ref: 1000 });
});

test("sem preço de mercado, só o preço fixo pede confirmação", () => {
  const unknown = { ...item, gold: null, minGold: null };
  assert.deepEqual(lossOf(rule({ strategy: "fixed", value: 5 }), unknown), { price: 5, ref: null });
  assert.equal(lossOf(rule(), unknown), null);
});

test("a confirmação vale para aquele preço, até o mercado subir", () => {
  const ok = rule({ strategy: "fixed", value: 500, confirmed: { price: 500, ref: 1200 } });
  assert.equal(lossOf(ok, item), null);
  assert.ok(lossOf(ok, { ...item, gold: 2000 }));
  assert.ok(lossOf({ ...ok, value: 100 }, item));
});

test("porcentagem: barra de 0 a 100 mais o campo +%", () => {
  assert.deepEqual(percentParts(115), { base: 100, extra: 15 });
  assert.deepEqual(percentParts(80), { base: 80, extra: 0 });
  assert.equal(joinPercent(100, 15), 115);
  assert.equal(joinPercent(0, 0), 1);
  assert.equal(joinPercent(100, 5000), 1000);
});

test("filtros da lista única", () => {
  const rules = { 209: rule() };
  assert.equal(matchesFilter(item, "all", rules), true);
  assert.equal(matchesFilter(item, "listed", rules), false);
  assert.equal(matchesFilter({ ...item, listed: 4 }, "listed", rules), true);
  assert.equal(matchesFilter(item, "on", rules), true);
  assert.equal(matchesFilter(item, "on", {}), false);
  assert.equal(matchesFilter(item, "owned", {}), true);
  assert.equal(matchesFilter(item, "all", {}), true);
});
