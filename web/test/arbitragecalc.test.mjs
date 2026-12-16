// Lucro líquido da arbitragem: a mesma conta do bot (arbitrage.py, net_profit). Rode na pasta web: node --test test/arbitragecalc.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "arb-")), "arb.mjs");
await build({ entryPoints: ["src/lib/arbitrageCalc.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { netProfit, profitText, minSellFor, PERIOD_OPTIONS } = await import(pathToFileURL(out).href);

test("lucro líquido: tira a taxa da loja da venda e depois o custo (igual ao bot)", () => {
  assert.deepEqual(netProfit(2500, 3000, 5), { fee: 150, net: 350, pct: 14, ok: true });
  assert.deepEqual(netProfit(3000, 3100, 5), { fee: 155, net: -55, pct: -1.8, ok: false });
  assert.deepEqual(netProfit(2850, 3000, 5), { fee: 150, net: 0, pct: 0, ok: false });        // zero não é lucro
  assert.equal(netProfit(1, 1, 0).ok, false);
  assert.equal(netProfit(0, 100, 5).pct, 0);                                                    // sem custo não divide por zero
});

test("o texto em destaque diz o lucro por unidade, em % e a taxa descontada", () => {
  assert.equal(profitText(netProfit(2500, 3000, 5), 5), "Lucro líquido: +350 Gold (+14%) já descontando a taxa de 5% da loja");
  assert.equal(profitText(netProfit(2500, 3200, 5), 5.5), "Lucro líquido: +540 Gold (+21,6%) já descontando a taxa de 5,5% da loja");
  assert.match(profitText(netProfit(3000, 3100, 5), 5), /^Prejuízo: −55 Gold \(−1,8%\)/);
  assert.match(profitText(netProfit(2850, 3000, 5), 5), /^Sem lucro/);
});

test("o menor preço de venda que ainda dá lucro depois da taxa", () => {
  for (const [buy, fee] of [[2500, 5], [4_000_000, 5], [1000, 0], [999, 12.5], [10, 50]]) {
    const s = minSellFor(buy, fee);
    assert.equal(netProfit(buy, s, fee).ok, true, `${buy}/${fee}: ${s} deveria dar lucro`);
    assert.equal(netProfit(buy, s - 1, fee).ok, false, `${buy}/${fee}: ${s - 1} não deveria`);
  }
});

test("os períodos são as três opções pedidas", () => {
  assert.deepEqual(PERIOD_OPTIONS.map((p) => p.id), ["24h", "3d", "7d"]);
});
