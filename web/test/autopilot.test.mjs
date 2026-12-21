import { test } from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const out = join(mkdtempSync(join(tmpdir(), "autopilot-")), "autopilot.mjs");
await build({ entryPoints: ["src/lib/autopilot.ts"], bundle: true, format: "esm", platform: "neutral", outfile: out, logLevel: "silent" });
const { createAutopilot } = await import(pathToFileURL(out).href);

const acc = (id, extra = {}) => ({ id, status: "online", huntMode: "xp", level: 10, huntRev: 1, pokemon: { name: "Pidgey", level: 5 }, ...extra });

function rig(accounts, fail) {
  const sent = [];
  const computed = [];
  let clock = 1_000_000;
  let lost = 0;
  const tick = createAutopilot({
    accounts: () => accounts,
    compute: async (id) => {
      computed.push(id);
      if (fail) throw new Error("x");
      return [{ slug: "a", liberada: true }, { slug: "b", liberada: false }];
    },
    send: async (id, lines) => sent.push([id, lines.map((l) => l.slug)]),
    describe: () => ({ session: true, message: "sessão" }),
    onSessionLost: () => lost++,
    now: () => clock,
  });
  return { tick, sent, computed, pass: (ms) => (clock += ms), lost: () => lost };
}

test("só as contas online com modo automático, e só as hunts liberadas vão para o servidor", async () => {
  const r = rig([acc("acc1"), acc("acc2", { huntMode: "off" }), acc("acc3", { status: "offline" })]);
  await r.tick();
  assert.deepEqual(r.sent, [["acc1", ["a"]]]);
});

test("respeita o intervalo, mas a troca de modo recalcula na hora", async () => {
  const accounts = [acc("acc1")];
  const r = rig(accounts);
  await r.tick();
  r.pass(30_000);
  await r.tick();
  assert.equal(r.computed.length, 1);
  accounts[0] = acc("acc1", { huntRev: 2 });
  await r.tick();
  assert.equal(r.computed.length, 2);
  r.pass(5 * 60_000);
  await r.tick();
  assert.equal(r.computed.length, 3);
});

test("com a sessão do painel caída, pausa em vez de repetir o erro", async () => {
  const r = rig([acc("acc1"), acc("acc2")], true);
  await r.tick();
  r.pass(60_000);
  await r.tick();
  assert.deepEqual(r.computed, ["acc1"]);
  assert.equal(r.lost(), 1);
});
