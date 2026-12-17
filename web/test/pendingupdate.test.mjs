// Atualização pendente: qual versão aparece quando mais de uma fonte tem novidade, e o aviso some quando nenhuma tem.
// Rode na pasta web:  node --test test/pendingupdate.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "pend-")), "p.mjs");
await build({ entryPoints: ["src/lib/pendingUpdate.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { pickPending } = await import(pathToFileURL(out).href);

test("sem nenhuma fonte com novidade, não há aviso", () => {
  assert.equal(pickPending(new Map()), null);
});

test("uma fonte só: a versão dela", () => {
  assert.equal(pickPending(new Map([["release", "6.11.0"]])), "6.11.0");
});

test("o app de Windows vale mais que a Release e a pasta, porque é quem instala", () => {
  const m = new Map([["folder", "6.9.0"], ["release", "6.11.0"], ["desktop", "6.10.9"]]);
  assert.equal(pickPending(m), "6.10.9");
  m.delete("desktop");
  assert.equal(pickPending(m), "6.11.0");
  m.delete("release");
  assert.equal(pickPending(m), "6.9.0");
});
