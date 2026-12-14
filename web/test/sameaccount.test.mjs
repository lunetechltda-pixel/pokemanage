// B1: o painel descartava atualizações que só mudavam campos fora da lista manual de `sameAccount`.
// Rode na pasta web:  node --test test/sameaccount.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "sa-")), "sa.mjs");
await build({
  entryPoints: ["src/lib/telemetry.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent",
  define: { "import.meta.env": "{}" },
});
const { sameAccount } = await import(pathToFileURL(out).href);

const base = {
  id: "acc1", nick: "A", level: 10, status: "online", state: "online", xpPerHour: 1, goldPerHour: 2,
  huntRev: 1, huntMode: "xp", huntStatus: { text: "Caçando X", transition: false, mode: "xp", target: "x" },
  huntPending: null, tower: { target: 5 }, focus: null, route: null, restock: null, returnToHunt: null,
  blocked: null, lastReason: "", equipped: [1], automation: { ballIds: [4] }, combatLockMs: 0,
};

// Campos que o servidor manda e a tela mostra, mas que a lista manual esquecia.
const campos = {
  huntRev: 2,
  huntMode: "gold",
  huntStatus: { text: "Farmando X, ajustando para caçar Y", transition: true, mode: "gold", target: "y" },
  huntPending: "slug-y",
  tower: { target: 6 },
  focus: { on: true },
  route: { name: "r" },
  restock: { potion: 3 },
  returnToHunt: { on: true },
  blocked: "boss",
  lastReason: "outro motivo",
  equipped: [1, 2],
  automation: { ballIds: [5] },
  state: "browser",
  combatLockMs: 900,
};

for (const [campo, novo] of Object.entries(campos)) {
  test(`mudar só "${campo}" conta como mudança`, () => {
    assert.equal(sameAccount(base, { ...base, [campo]: novo }), false);
  });
}

test("snapshot idêntico continua contando como igual (sem re-render à toa)", () => {
  assert.equal(sameAccount(base, JSON.parse(JSON.stringify(base))), true);
});
