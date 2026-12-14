// A tag em cima do Pokémon no cartão mostra só o bônus de XP ativo, em %.
// Rode na pasta web:  node --test test/xpbonus.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "xpb-")), "xpb.mjs");
await build({ entryPoints: ["src/lib/xpBonus.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { xpBonusLabel, xpBonusTitle } = await import(pathToFileURL(out).href);

const none = { trainerPct: 0, pokemonPct: 0, vip: false, guildRankPct: 0, guildBoost: false, twitchPct: 0, eventTrainerPct: 0, eventPokemonPct: 0 };

test("o texto da tag é só a porcentagem de bônus", () => {
  assert.equal(xpBonusLabel({ ...none, trainerPct: 150 }), "XP +150%");
  assert.equal(xpBonusLabel({ ...none, trainerPct: 138.2 }), "XP +138,2%");
  assert.equal(xpBonusLabel({ ...none, trainerPct: 65 }), "XP +65%");
});

test("sem bônus ativo mostra +0%, nunca o ganho de XP por hora", () => {
  assert.equal(xpBonusLabel(none), "XP +0%");
  assert.equal(xpBonusLabel(undefined), "XP +0%");
  assert.ok(!/\/h|M\b|K\b/.test(xpBonusLabel({ ...none, trainerPct: 40 })));
});

test("a dica lista o que está valendo", () => {
  const t = xpBonusTitle({ ...none, trainerPct: 138.2, vip: true, guildRankPct: 5, guildBoost: true, twitchPct: 25, eventTrainerPct: 10 });
  for (const part of ["VIP +50%", "Guilda +5%", "Boost da guilda +10%", "Twitch +25%", "Evento +10%"]) assert.ok(t.includes(part), part);
  assert.ok(xpBonusTitle(none).includes("Nenhum bônus"));
});
