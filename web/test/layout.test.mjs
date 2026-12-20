import { test } from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const out = join(mkdtempSync(join(tmpdir(), "layout-")), "layout.mjs");
await build({ entryPoints: ["src/lib/layout.ts"], bundle: true, format: "esm", platform: "neutral", outfile: out, logLevel: "silent" });
const { effectiveOrder, swapCards, toggleBreak, cleanLayout } = await import(pathToFileURL(out).href);
const ids = ["acc1", "acc2", "acc3", "acc4"];

test("a ordem salva vale; conta nova entra no fim e conta removida some", () => {
  assert.deepEqual(effectiveOrder(["acc3", "acc9", "acc1"], ids), ["acc3", "acc1", "acc2", "acc4"]);
});

test("trocar dois cards mantém o desenho das linhas", () => {
  const next = swapCards({ order: ids, breaks: ["acc4"] }, ids, "acc1", "acc4");
  assert.deepEqual(next, { order: ["acc4", "acc2", "acc3", "acc1"], breaks: ["acc1"] });
  assert.equal(swapCards({ order: ids, breaks: [] }, ids, "acc1", "acc1"), null);
});

test("quebrar linha liga e desliga", () => {
  const on = toggleBreak({ order: ids, breaks: [] }, "acc3");
  assert.deepEqual(on.breaks, ["acc3"]);
  assert.deepEqual(toggleBreak(on, "acc3").breaks, []);
});

test("o que vem do servidor é conferido", () => {
  assert.deepEqual(cleanLayout({ order: ["acc1", 7, "acc1"], breaks: "x" }), { order: ["acc1"], breaks: [] });
  assert.deepEqual(cleanLayout(null), { order: [], breaks: [] });
});
