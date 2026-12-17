// A falha da hunt automática vira texto curto (cabe no cartão) e completo (dica), sem frase cortada.
// Rode na pasta web:  node --test test/hunterrors.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "huntErr-")), "h.mjs");
await build({ entryPoints: ["src/lib/huntErrors.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { describeHuntError } = await import(pathToFileURL(out).href);

class AuthError extends Error {
  name = "AuthError";
}

test("sessão caída vira aviso claro e pausa as tentativas", () => {
  const f = describeHuntError(new AuthError("A sessão do painel expirou. Entre de novo."));
  assert.equal(f.session, true);
  assert.match(f.short, /sessão do painel expirada/);
  assert.match(f.full, /Entre de novo no painel/);
});

test("a mensagem antiga de chave também é reconhecida", () => {
  assert.equal(describeHuntError(new Error("Chave do painel inválida")).session, true);
});

test("conta desligada e sem Pokémon equipado têm textos próprios", () => {
  assert.equal(describeHuntError(new Error("conta não encontrada ou desligada")).short, "conta desligada");
  assert.equal(describeHuntError(new Error("A conta não tem um Pokémon equipado com ficha completa.")).short, "sem Pokémon equipado");
});

test("servidor sem resposta não vira erro de sessão", () => {
  const f = describeHuntError(new Error("O servidor não respondeu a tempo."));
  assert.equal(f.session, false);
  assert.equal(f.short, "servidor sem resposta");
});

test("erro desconhecido: a parte curta nunca passa de 44 letras e a completa traz a frase inteira", () => {
  const msg = "o motor do Hub recusou a hunt porque a rota exige uma chave que a conta não tem ainda";
  const f = describeHuntError(new Error(msg));
  assert.ok(f.short.length <= 44);
  assert.ok(f.short.endsWith("…"));
  assert.ok(f.full.startsWith(msg));
  assert.equal(f.session, false);
});

test("sem mensagem nenhuma ainda diz algo", () => {
  assert.equal(describeHuntError(undefined).short, "falha no cálculo");
});
