// Histórico de itens: filtro por tipo e busca, e a hora no formato dia/mês hora:min:seg.
// Rode na pasta web:  node --test test/itemlog.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "il-")), "il.mjs");
await build({ entryPoints: ["src/lib/itemLog.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent", alias: { "@": path.resolve("src") } });
const { filterEntries, stamp, KIND_STYLE } = await import(pathToFileURL(out).href);

const E = (id, kind, name) => ({ id, ts: 0, accountId: 1, nick: "A", kind, itemId: 1, name, qty: 1, text: "" });
const rows = [E(1, "drop", "Bronze Boss Token"), E(2, "retornou", "Bronze Boss Token"), E(3, "vendido", "Fragmento de Chave")];

test("filtra por tipo e por nome sem diferenciar maiúsculas", () => {
  assert.equal(filterEntries(rows, "all", "").length, 3);
  assert.deepEqual(filterEntries(rows, "retornou", "").map((r) => r.id), [2]);
  assert.deepEqual(filterEntries(rows, "all", "  CHAVE ").map((r) => r.id), [3]);
  assert.deepEqual(filterEntries(rows, "drop", "chave"), []);
});

test("a hora sai como dia/mês hora:min:seg com dois dígitos", () => {
  assert.match(stamp(1766000000), /^\d{2}\/\d{2} \d{2}:\d{2}:\d{2}$/);
});

test("todo tipo de movimento tem título e cor", () => {
  for (const k of ["drop", "anunciado", "vendido", "retornou", "comprado", "outro"]) assert.ok(KIND_STYLE[k].short && KIND_STYLE[k].tone);
  assert.match(KIND_STYLE.retornou.tone, /red/);       // voltar sem vender é o desfecho que chama atenção
});
