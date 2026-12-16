// Regras do editor de captura e avisos. Rode na pasta web:  node --test test/captureeditor.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "cap-")), "cap.mjs");
await build({ entryPoints: ["src/lib/captureEditor.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { parseGrade, gradeText, addSpecies, removeSpecies, searchSpecies, alertSummary } = await import(pathToFileURL(out).href);

test("a nota aceita vírgula ou ponto e qualquer valor de 0 a 10", () => {
  assert.deepEqual(parseGrade("3,8"), { ok: true, value: 3.8 });
  assert.deepEqual(parseGrade("4.3"), { ok: true, value: 4.3 });
  assert.deepEqual(parseGrade(" 4,5 "), { ok: true, value: 4.5 });
  assert.deepEqual(parseGrade("0"), { ok: true, value: 0 });
  assert.deepEqual(parseGrade("10"), { ok: true, value: 10 });
  assert.deepEqual(parseGrade(""), { ok: true, value: null });
});

test("nota fora do padrão é recusada, sem virar número escondido", () => {
  for (const bad of ["abc", "11", "-1", "4,3,2", "1e9", "4,", ",5x", "Infinity"]) assert.equal(parseGrade(bad).ok, false, bad);
});

test("a nota volta para o campo com vírgula, como se escreve no Brasil", () => {
  assert.equal(gradeText(3.8), "3,8");
  assert.equal(gradeText(4), "4");
  assert.equal(gradeText(null), "");
});

test("a lista de espécies não repete (nem por maiúscula) e tira pelo nome", () => {
  assert.deepEqual(addSpecies(["Mew"], " dratini "), ["Mew", "dratini"]);
  assert.deepEqual(addSpecies(["Mew"], "MEW"), ["Mew"]);
  assert.deepEqual(addSpecies(["Mew"], "  "), ["Mew"]);
  assert.deepEqual(removeSpecies(["Mew", "Dratini"], "mew"), ["Dratini"]);
});

test("a busca acha pelo começo ou pelo meio do nome e esconde o que já está na lista", () => {
  const all = ["Pidgey", "Pidgeotto", "Dratini", "Dragonair", "Rattata"];
  assert.deepEqual(searchSpecies(all, "pid", [], 10), ["Pidgey", "Pidgeotto"]);
  assert.deepEqual(searchSpecies(all, "ra", [], 10), ["Rattata", "Dratini", "Dragonair"]);   // começo primeiro, depois o meio
  assert.deepEqual(searchSpecies(all, "dr", ["dratini"], 10), ["Dragonair"]);
  assert.deepEqual(searchSpecies(all, "", [], 10), []);
  assert.equal(searchSpecies(all, "i", [], 2).length, 2);
});

test("o resumo diz em palavras o que vai avisar", () => {
  const base = { on: true, species: [], p4: false, shiny: false, minGrade: null };
  assert.equal(alertSummary({ ...base, on: false, shiny: true }), "Aviso desligado.");
  assert.equal(alertSummary(base), "Ligado, mas sem nenhum critério marcado.");
  assert.equal(alertSummary({ ...base, shiny: true, p4: true, minGrade: 4.3, species: ["Mew", "Dratini"] }), "Avisa quando capturar: Shiny, P4+, nota 4,3 ou mais, 2 espécies da lista.");
  assert.equal(alertSummary({ ...base, species: ["Mew"] }), "Avisa quando capturar: 1 espécie da lista.");
});
