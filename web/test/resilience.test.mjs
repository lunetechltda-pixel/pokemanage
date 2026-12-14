// B6: uma chamada ao servidor que nunca responde não pode travar quem espera.
// B8: o intervalo do atlas é criado uma vez só, mesmo que a primeira carga falhe e o painel monte de novo.
// Rode na pasta web:  node --test test/resilience.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

globalThis.location = { origin: "http://127.0.0.1:1", href: "http://127.0.0.1:1/", search: "", hash: "" };
globalThis.window = globalThis;
const store = new Map();
globalThis.localStorage = { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) };
globalThis.sessionStorage = globalThis.localStorage;

const dir = mkdtempSync(path.join(tmpdir(), "rs-"));
const bundle = async (entry, name) => {
  const out = path.join(dir, name);
  await build({ entryPoints: [entry], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent", define: { "import.meta.env": "{}" } });
  return import(pathToFileURL(out).href);
};
const { call } = await bundle("src/lib/admin.ts", "admin.mjs");
const { loadAtlas } = await bundle("src/lib/api.ts", "api.mjs");

const guard = (p, ms = 1500) => Promise.race([p.then(() => "resolveu", (e) => e), new Promise((r) => setTimeout(() => r("TRAVADO"), ms))]);

test("call() desiste e avisa quando o servidor não responde a tempo", async () => {
  globalThis.fetch = (_url, init) =>
    new Promise((_res, rej) => init?.signal?.addEventListener("abort", () => rej(Object.assign(new Error("abortado"), { name: "AbortError" }))));
  const r = await guard(call("GET", "/api/x", undefined, 50));
  assert.notEqual(r, "TRAVADO");
  assert.match(String(r.message), /não respondeu/);
});

test("call() sem limite (0) não derruba uma resposta lenta", async () => {
  globalThis.fetch = () => new Promise((res) => setTimeout(() => res({ ok: true, status: 200, json: async () => ({ ok: 1 }) }), 120));
  assert.deepEqual(await call("GET", "/api/y", undefined, 0), { ok: 1 });
});

test("o atlas registra um intervalo só, mesmo com a carga falhando e montando de novo", async () => {
  let intervals = 0;
  const realSet = globalThis.setInterval;
  globalThis.setInterval = (...a) => { intervals++; const t = realSet(...a); t.unref?.(); return t; };   // unref: o intervalo não segura o processo do teste
  globalThis.fetch = () => Promise.reject(new Error("fora do ar"));
  try {
    for (let i = 0; i < 3; i++) {
      loadAtlas();
      await new Promise((r) => setTimeout(r, 20));      // a falha zera atlasPromise
    }
  } finally {
    globalThis.setInterval = realSet;
  }
  assert.equal(intervals, 1);
});
