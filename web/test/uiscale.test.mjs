// Escala da interface: só valores previstos, e o texto cresce um pouco quando a tela encolhe.
// Rode na pasta web:  node --test test/uiscale.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "ui-")), "ui.mjs");
await build({
  entryPoints: ["src/lib/uiScale.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent",
  alias: { "@": path.resolve("src") },
});
const { UI_SCALES, parseScale, denseRem, isDense, fitFactor, DESIGN_W } = await import(pathToFileURL(out).href);

test("as escalas pedidas existem, com 100% e 50%", () => {
  assert.ok(UI_SCALES.includes(100) && UI_SCALES.includes(50));
  assert.deepEqual([...UI_SCALES], [...UI_SCALES].sort((a, b) => b - a));
});

test("valor estranho volta a 100%", () => {
  assert.equal(parseScale("50"), 50);
  assert.equal(parseScale(75), 75);
  for (const bad of [null, undefined, "", "abc", "33", 120, NaN]) assert.equal(parseScale(bad), 100);
});

test("o texto só cresce quando a escala diminui, e o modo denso liga abaixo de 80%", () => {
  assert.equal(denseRem(100), 1);
  assert.ok(denseRem(75) > denseRem(90) && denseRem(50) > denseRem(75));
  assert.equal(isDense(100), false);
  assert.equal(isDense(90), false);
  assert.equal(isDense(80), true);
  assert.equal(isDense(50), true);
});

test("na Automação a janela estreita encolhe o conjunto, sem esticar nem passar de um limite", () => {
  assert.equal(fitFactor(DESIGN_W), 1);
  assert.equal(fitFactor(1600), 1);
  assert.equal(fitFactor(DESIGN_W / 2 + 1), 1);                    // abaixo de 640 vale o layout de celular
  assert.equal(fitFactor(880), 0.8);
  assert.equal(fitFactor(700), 0.64);
  assert.equal(fitFactor(640), 0.6);                               // o piso
  assert.equal(fitFactor(0), 1);
  assert.equal(fitFactor(NaN), 1);
});
