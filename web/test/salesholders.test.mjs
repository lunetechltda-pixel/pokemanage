// "Guardar na mochila" vale por conta: quanto cada uma anuncia, e quando o perfil em tela difere do salvo.
// Rode na pasta web:  node --test test/salesholders.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "holders-")), "h.mjs");
await build({ entryPoints: ["src/lib/salesHolders.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent", alias: { "@": path.resolve("src") } });
const { sellable, draftChanged } = await import(pathToFileURL(out).href);

const acc = (id, stock, listed = 0) => ({ id, nick: `Conta${id}`, stock, listed });

test("a reserva vale por conta: 10 na soma com 6 guardados não quer dizer 4 para anunciar", () => {
  // quatro contas com 3, 3, 2 e 2 tokens: nenhuma passa de 6, então nada sai, embora a soma seja 10
  const r = sellable([acc(1, 3), acc(2, 3), acc(3, 2), acc(4, 2)], 6);
  assert.equal(r.total, 0);
  assert.ok(r.rows.every((x) => x.sell === 0));
});

test("cada conta anuncia só o que passa da reserva dela", () => {
  const r = sellable([acc(1, 9, 5), acc(2, 3), acc(3, 6)], 6);
  assert.deepEqual(r.rows.map((x) => x.sell), [3, 0, 0]);
  assert.equal(r.total, 3);
  assert.equal(sellable([acc(1, 4)], 0).total, 4);
  assert.equal(sellable([acc(1, 4)], -3).total, 4);          // reserva negativa não vira bônus
  assert.equal(sellable(undefined, 2).total, 0);
});

const rule = (o = {}) => ({ itemId: 70000, strategy: "market_pct", value: 100, period: "7d", reserve: 2, minPrice: 0, moeda: "orb", ...o });

test("avisa quando a reserva digitada ainda não foi salva", () => {
  const saved = { name: "Venda", rules: [rule()] };
  assert.equal(draftChanged(saved, { name: "Venda", rules: { 70000: rule() } }), false);
  assert.equal(draftChanged(saved, { name: "Venda", rules: { 70000: rule({ reserve: 6 }) } }), true);
  assert.equal(draftChanged(saved, { name: "Outro", rules: { 70000: rule() } }), true);
  assert.equal(draftChanged(saved, { name: "Venda", rules: {} }), true);                       // tirou o item
  assert.equal(draftChanged(saved, { name: "Venda", rules: { 70000: rule({ confirmed: { price: 5, ref: 7 } }) } }), false);
  assert.equal(draftChanged(undefined, { name: "", rules: {} }), false);                        // perfil novo, vazio
  assert.equal(draftChanged(undefined, { name: "", rules: { 70000: rule() } }), true);
});
