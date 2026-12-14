// A cor secundária da borda do Pokémon no cartão Padrão: derivada da cor escolhida, sempre legível sobre o cartão escuro.
// Rode na pasta web:  node --test test/color.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "color-")), "color.mjs");
await build({ entryPoints: ["src/lib/color.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { secondaryColor, parseColor } = await import(pathToFileURL(out).href);

const hsl = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2, d = max - min;
  if (!d) return { h: 0, s: 0, l };
  const s = d / (1 - Math.abs(2 * l - 1));
  const h = max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return { h: h * 60, s, l };
};
const gap = (a, b) => Math.min(Math.abs(a - b), 360 - Math.abs(a - b));

test("devolve um hex válido, diferente da cor de partida", () => {
  for (const c of ["#8fd3c7", "#b7a8e0", "#f5bfa0", "#dcc9a0", "#a9d3ee"]) {
    const s = secondaryColor(c);
    assert.match(s, /^#[0-9a-f]{6}$/);
    assert.notEqual(s, c);
  }
});

test("o matiz anda de 25 a 60 graus: harmônico, sem virar outra cor", () => {
  for (const c of ["#8fd3c7", "#b7a8e0", "#f5bfa0", "#a8e0b5", "#d9a3a8"]) {
    const g = gap(hsl(c).h, hsl(secondaryColor(c)).h);
    assert.ok(g >= 25 && g <= 60, `${c}: ${g}`);
  }
});

test("fica claro o bastante para aparecer sobre o cartão escuro", () => {
  for (const c of ["#8fd3c7", "#8a9296", "#2c5e5a", "#101010"]) assert.ok(hsl(secondaryColor(c)).l >= 0.5, c);
});

test("o cinza (Grafite) ganha um tom de cor em vez de ficar cinza", () => {
  assert.ok(hsl(secondaryColor("#8a9296")).s >= 0.25);
});

test("é estável: a mesma cor dá sempre a mesma secundária", () => {
  assert.equal(secondaryColor("#8fd3c7"), secondaryColor("#8FD3C7"));
  assert.equal(parseColor("143,211,199"), "#8fd3c7");
});
