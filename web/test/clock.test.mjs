// Relógio único de 1 s: vários componentes assinam o mesmo temporizador, e ele pára com a janela oculta.
// Rode na pasta web:  node --test test/clock.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

// document e temporizadores falsos, para contar o que o relógio cria e dirigir o tempo à mão.
const handlers = new Set();
const doc = { hidden: false, addEventListener: (_t, h) => handlers.add(h), removeEventListener: (_t, h) => handlers.delete(h) };
globalThis.document = doc;
const timers = new Map();
let nextId = 1;
globalThis.setInterval = (fn, ms) => { const id = nextId++; timers.set(id, { fn, ms }); return id; };
globalThis.clearInterval = (id) => { timers.delete(id); };
const advance = (n = 1) => { for (let i = 0; i < n; i++) [...timers.values()].forEach((t) => t.fn()); };
const setHidden = (hidden) => { doc.hidden = hidden; handlers.forEach((h) => h()); };

const out = path.join(mkdtempSync(path.join(tmpdir(), "clk-")), "clock.mjs");
await build({ entryPoints: ["src/lib/clock.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { subscribeClock, clockTick } = await import(pathToFileURL(out).href);

test("vários assinantes usam um único temporizador de 1 s", () => {
  const calls = [0, 0, 0, 0, 0];
  const unsub = calls.map((_, i) => subscribeClock(() => calls[i]++));
  assert.equal(timers.size, 1);
  assert.equal([...timers.values()][0].ms, 1000);
  advance(3);
  assert.deepEqual(calls, [3, 3, 3, 3, 3]);
  unsub.forEach((u) => u());
  assert.equal(timers.size, 0, "sem assinantes, o temporizador some");
});

test("com a janela oculta o temporizador pára, e ao voltar avisa na hora", () => {
  let n = 0;
  const unsub = subscribeClock(() => n++);
  assert.equal(timers.size, 1);
  setHidden(true);
  assert.equal(timers.size, 0, "oculta: nenhum temporizador rodando");
  advance(5);
  assert.equal(n, 0);
  const before = clockTick();
  setHidden(false);
  assert.equal(timers.size, 1, "visível de novo: o temporizador volta");
  assert.equal(n, 1, "e quem assina é avisado já, sem esperar 1 s");
  assert.ok(clockTick() > before);
  unsub();
  assert.equal(timers.size, 0);
});

test("assinar com a janela oculta não cria temporizador", () => {
  setHidden(true);
  const unsub = subscribeClock(() => {});
  assert.equal(timers.size, 0);
  unsub();
  setHidden(false);
});
