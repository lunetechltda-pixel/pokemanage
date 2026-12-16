// Contador de capturas do cartão: qual número mostrar e a cor da pokébola, por conta.
// Rode na pasta web:  node --test test/captureview.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "cap-")), "cap.mjs");
await build({ entryPoints: ["src/lib/captureView.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { BALLS, RULES, captureCount, readChoice } = await import(pathToFileURL(out).href);

const captured = { session: 20, p4: 5, p5: 2, top: 1, good: 9, alert: 3, failed: 0, total: 30, shiny: 0 };

test("cada critério mostra o seu número", () => {
  assert.deepEqual(RULES.map((r) => r.id), ["alerts", "all", "p4", "p5", "top"]);
  assert.deepEqual(RULES.map((r) => captureCount(captured, r.id)), [3, 20, 5, 2, 1]);
  assert.equal(captureCount(undefined, "p4"), 0);
});

test("escolha inválida ou antiga volta ao padrão", () => {
  // O padrão é o que a pessoa marcou em Automação > Captura e avisos.
  assert.deepEqual(readChoice(undefined), { rule: "alerts", ball: "poke" });
  assert.deepEqual(readChoice({ rule: "good", ball: "rosa" }), { rule: "alerts", ball: "poke" });
  // O contador do cartão segue só Captura e avisos: o critério antigo salvo no aparelho ("todos", "P5+") é ignorado.
  assert.deepEqual(readChoice({ rule: "all", ball: "poke" }), { rule: "alerts", ball: "poke" });
  assert.deepEqual(readChoice({ rule: "p5", ball: "master" }), { rule: "alerts", ball: "master" });
});

test("há as cinco pokébolas pedidas", () => {
  assert.deepEqual(BALLS.map((b) => b.id), ["poke", "great", "ultra", "master", "shiny"]);
});
