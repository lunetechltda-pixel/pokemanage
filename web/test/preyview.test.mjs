// Regras do painel da Prey: status de cada slot, barra do dia e opções do reroll individual.
// Rode na pasta web:  node --test test/preyview.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "prey-")), "prey.mjs");
await build({ entryPoints: ["src/lib/preyView.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { dayLeft, rerollChoices, slotStatus, REROLLS } = await import(pathToFileURL(out).href);

const hunt = (allowed = true) => ({ slug: "route-1", name: "Rota 1", level: 20, allowed });
const card = (o = {}) => ({ pk: 19, name: "Rattata", bonus: "captura", stars: 4, value: 8, options: [], rollCost: { pokemon: 1_000_000, bonus: 2_000_000, estrelas: 4_000_000 }, hunt: hunt(), ...o });
const data = (o = {}) => ({ day: "2026-12-15", resetsAt: 0, unlocked: 2, gold: 5_000_000, cards: [], hunting: { on: false, card: 0, back: true }, holding: null, ...o });

test("a barra do dia mostra quanto falta para as cartelas trocarem, de 0 a 1", () => {
  const day = 86_400_000;
  assert.equal(dayLeft(day, 0), 1);
  assert.equal(dayLeft(day / 2, 0), 0.5);
  assert.equal(dayLeft(0, 10), 0);                 // já passou: vazia, nunca negativa
  assert.equal(dayLeft(day * 3, 0), 1);            // nunca passa de cheia
});

test("o status de cada slot diz o que falta para ele estar pronto", () => {
  assert.equal(slotStatus(null, data(), 0).label, "Não rolada hoje");
  assert.equal(slotStatus(null, data({ unlocked: 1 }), 1).label, "Bloqueada");
  assert.equal(slotStatus(card({ pk: null, name: null }), data(), 0).label, "Escolha o Pokémon");
  assert.equal(slotStatus(card(), data(), 0).label, "Pronta para caçar");
  assert.equal(slotStatus(card(), data({ hunting: { on: true, card: 0, back: true } }), 0).label, "Caçando agora");
  assert.equal(slotStatus(card(), data({ hunting: { on: true, card: 1, back: true } }), 0).label, "Pronta para caçar");   // caçando é o outro slot
  assert.equal(slotStatus(card({ hunt: hunt(false) }), data(), 0).label, "Hunt pede nível 20");
  assert.equal(slotStatus(card({ hunt: null }), data(), 0).label, "Sem hunt nesta conta");
});

test("cada slot tem o seu reroll, com o custo daquele slot e se o ouro dá", () => {
  const c = rerollChoices(card(), 2_500_000);
  assert.deepEqual(c.map((r) => r.id), ["pokemon", "bonus", "estrelas"]);
  assert.deepEqual(c.map((r) => r.cost), [1_000_000, 2_000_000, 4_000_000]);
  assert.deepEqual(c.map((r) => r.affordable), [true, true, false]);
  const other = rerollChoices(card({ rollCost: { pokemon: 8_000_000, bonus: 1, estrelas: 1 } }), 2_500_000);
  assert.deepEqual(other.map((r) => r.affordable), [false, true, true]);          // o custo de um slot não vale para o outro
  assert.equal(REROLLS.length, 3);
});

test("os quatro quadrados de bônus mostram o valor nas estrelas da cartela e marcam o sorteado", async () => {
  const mod = await import(pathToFileURL(out).href);
  const sq = mod.bonusSquares(undefined, 3, "captura");
  assert.deepEqual(sq.map((s) => s.value), ["+30%", "−30%", "+6%", "+3"]);
  assert.deepEqual(sq.map((s) => s.name), ["Dano", "Defensivo", "Capture Boost", "Spawn"]);
  assert.deepEqual(sq.map((s) => s.selected), [false, false, true, false]);
  // sem rolagem: mostra a 1 estrela e nada marcado; a tabela do motor manda quando vem
  assert.equal(mod.bonusSquares(undefined, null, null)[2].value, "+2%");
  assert.ok(mod.bonusSquares(undefined, null, null).every((s) => !s.selected));
  const custom = mod.bonusSquares({ dano: [1, 2, 3, 4, 5], defesa: [1, 2, 3, 4, 5], captura: [9, 9, 9, 9, 9], spawn: [7, 7, 7, 7, 7] }, 5, null);
  assert.equal(custom[2].value, "+9%");
});

test("o cabeçalho da cartela traz as regiões e o selo certo", async () => {
  const mod = await import(pathToFileURL(out).href);
  assert.equal(mod.regionText(["Hoenn", "Sinnoh"]), "Hoenn + Sinnoh");
  assert.equal(mod.regionText(["Kanto"]), "Kanto");
  assert.match(mod.regionText([]), /sem sorteio/);
  assert.equal(mod.regionText(undefined), mod.regionText([]));
  assert.equal(mod.cartelaBadge(null, data(), 5), "BLOQUEADA");
  assert.equal(mod.cartelaBadge(null, data(), 0), "SEM ROLAGEM");
  assert.equal(mod.cartelaBadge(card({ pk: null }), data(), 0), "INCOMPLETA");
  assert.equal(mod.cartelaBadge(card(), data(), 0), "ATIVA");
  assert.equal(mod.cartelaBadge(card(), data({ hunting: { on: true, card: 0, back: true } }), 0), "CAÇANDO");
  assert.equal(mod.cartelaBadge(card(), data({ hunting: { on: true, card: 1, back: true } }), 0), "ATIVA");
});
