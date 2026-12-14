// "Vender Depot" avisa dos shinies parados no Depot: o jogo só poupa o que está trancado.
// Rode na pasta web:  node --test test/depotguard.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "dg-")), "dg.mjs");
await build({ entryPoints: ["src/lib/depotGuard.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { depotRisk } = await import(pathToFileURL(out).href);

const mon = (account, o = {}) => ({ id: 1, account, shiny: false, slot: null, ...o });

test("só conta o que está parado no Depot: equipado (slot) nunca entra", () => {
  const rows = [mon("acc1", { shiny: true }), mon("acc1", { shiny: true, slot: 2 }), mon("acc1")];
  assert.deepEqual(depotRisk(rows, "all"), { shinies: 1, accounts: ["acc1"] });
});

test("a seleção de uma conta ignora as outras", () => {
  const rows = [mon("acc1", { shiny: true }), mon("acc2", { shiny: true }), mon("acc2", { shiny: true })];
  assert.deepEqual(depotRisk(rows, "acc2"), { shinies: 2, accounts: ["acc2"] });
  assert.deepEqual(depotRisk(rows, "all"), { shinies: 3, accounts: ["acc1", "acc2"] });
});

test("sem shiny no Depot, nada a confirmar", () => {
  assert.deepEqual(depotRisk([mon("acc1")], "all"), { shinies: 0, accounts: [] });
  assert.deepEqual(depotRisk(undefined, "all"), { shinies: 0, accounts: [] });
});
