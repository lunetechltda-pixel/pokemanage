// Total real de Boss Tokens: texto "6 anunciados (2 guardados)" e a escolha da conta.
// Rode na pasta web:  node --test test/holdings.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "hd-")), "hd.mjs");
await build({ entryPoints: ["src/lib/holdings.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent", alias: { "@": path.resolve("src") } });
const { listedText, pickHolding } = await import(pathToFileURL(out).href);

test("mostra os anunciados e, entre parênteses, os guardados", () => {
  assert.equal(listedText(6, 2), "6 anunciados (2 guardados)");
  assert.equal(listedText(1, 1), "1 anunciado (1 guardado)");
  assert.equal(listedText(4, 0), "4 anunciados");
  assert.equal(listedText(0, 0, false), "anunciados ainda não consultados");
});

const data = {
  item: { id: 70000, name: "Bronze Boss Token" },
  accounts: [
    { id: 1, nick: "A", online: true, inventory: 2, listed: 6, listedKnown: true, total: 8, guarded: 2, saleReserve: 2, activityKeep: 0 },
    { id: 2, nick: "B", online: true, inventory: 1, listed: 0, listedKnown: false, total: 1, guarded: 0, saleReserve: 0, activityKeep: 0 },
  ],
  totals: { inventory: 3, listed: 6, total: 9, guarded: 2 },
};

test("escolhe a conta ou o total de todas", () => {
  assert.deepEqual(pickHolding(data, "1"), { inventory: 2, listed: 6, total: 8, guarded: 2, known: true });
  assert.deepEqual(pickHolding(data, "all"), { inventory: 3, listed: 6, total: 9, guarded: 2, known: false });
  assert.equal(pickHolding(data, "99").total, 0);
});
