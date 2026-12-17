// Rótulos das vantagens do chefe da Torre (andar 10): nomes do modal do jogo e dicas.
// Rode na pasta web:  node --test test/towerextras.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "tower-")), "t.mjs");
await build({ entryPoints: ["src/components/TowerExtras.tsx"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent", jsx: "automatic", alias: { "@": path.resolve("src") } });
const { optionLabel, optionHint } = await import(pathToFileURL(out).href);

test("as vantagens do chefe levam o nome do modal do jogo", () => {
  assert.equal(optionLabel("cura"), "Curar a equipe");
  assert.equal(optionLabel("reviver"), "Reviver um Pokémon");
  assert.equal(optionLabel("aoe3x3"), "AoE 3×3");
  assert.equal(optionLabel("dano"), "Dano");
  assert.equal(optionLabel("forca"), "Forca");
});

test("a dica diz o efeito, e opção desconhecida fica sem dica", () => {
  assert.match(optionHint("cura"), /15% da vida máxima/);
  assert.match(optionHint("reviver"), /5% da vida/);
  assert.match(optionHint("aoe"), /8 quadrados/);
  assert.equal(optionHint("forca"), undefined);
});
