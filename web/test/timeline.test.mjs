// Contas da linha do tempo de 24 h: faixas que passam da meia-noite, choque Torre x Top Catch, arrasto e ciclo da Prey.
// Rode na pasta web:  node --test test/timeline.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "tl-")), "t.mjs");
await build({ entryPoints: ["src/lib/timeline.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const T = await import(pathToFileURL(out).href);

test("horários: formata, lê e rejeita texto inválido", () => {
  assert.equal(T.hhmm(90), "01:30");
  assert.equal(T.hhmm(1500), "01:00");
  assert.equal(T.parseHhmm("11:29"), 689);
  assert.equal(T.parseHhmm("25:00"), null);
  assert.equal(T.lengthText(62), "1h02");
  assert.equal(T.lengthText(45), "45 min");
});

test("a Torre dura mais com mais andares, igual ao servidor", () => {
  assert.equal(T.towerMinutes(10), 15);
  assert.equal(T.towerMinutes(20), 30);
  assert.equal(T.towerMinutes(100), 150);
  const a = T.towerSpan({ hour: 18, minute: 0, jitter: 10, target: 10 });
  const b = T.towerSpan({ hour: 18, minute: 0, jitter: 10, target: 20 });
  assert.ok(b.len > a.len);
});

test("uma janela de 1h02 centrada em 12:00 começa entre 11:29 e 12:31", () => {
  const w = T.topCatchWindow({ start: "11:29", end: "12:31", durMax: 0 });
  assert.deepEqual(w, { start: 689, len: 62 });
  assert.deepEqual(T.topCatchFromWindow(689, 62), { start: "11:29", end: "12:31" });
});

test("faixas que passam da meia-noite voltam ao começo do eixo", () => {
  assert.deepEqual(T.pieces({ start: 1400, len: 100 }), [[1400, 1440], [0, 60]]);
  assert.ok(T.overlaps({ start: 1400, len: 100 }, { start: 30, len: 10 }));
  assert.ok(!T.overlaps({ start: 100, len: 50 }, { start: 150, len: 10 }));
});

test("Top Catch às 11:30 e Torre dentro dessa hora aparecem como choque, e com a Torre depois não", () => {
  const top = T.topCatchSpan({ start: "11:30", end: "11:30", durMax: 60 });
  assert.ok(T.overlaps(top, T.towerSpan({ hour: 12, minute: 0, jitter: 0, target: 10 })));
  assert.ok(!T.overlaps(top, T.towerSpan({ hour: 13, minute: 0, jitter: 0, target: 10 })));
  const red = T.overlapPieces(top, T.towerSpan({ hour: 12, minute: 0, jitter: 0, target: 10 }));
  assert.deepEqual(red, [[720, 735]]);
});

test("a Torre sorteia o atraso só até 20 min", () => {
  assert.deepEqual(T.towerFromWindow(1090, 500), { hour: 18, minute: 10, jitter: 20 });
});

test("arrastar o meio leva a faixa inteira e para nas pontas do eixo", () => {
  assert.deepEqual(T.drag("move", { start: 100, len: 60 }, 33), { start: 135, len: 60 });
  assert.deepEqual(T.drag("move", { start: 100, len: 60 }, -500), { start: 0, len: 60 });
  assert.deepEqual(T.drag("move", { start: 1400, len: 60 }, 500), { start: 1380, len: 60 });
});

test("arrastar as pontas muda só aquele lado e respeita o tamanho mínimo e máximo", () => {
  assert.deepEqual(T.drag("end", { start: 100, len: 60 }, 30), { start: 100, len: 90 });
  assert.deepEqual(T.drag("end", { start: 100, len: 60 }, -300), { start: 100, len: 5 });
  assert.deepEqual(T.drag("start", { start: 100, len: 60 }, -30), { start: 70, len: 90 });
  assert.deepEqual(T.drag("start", { start: 100, len: 60 }, 300), { start: 155, len: 5 });
  assert.deepEqual(T.drag("end", { start: 100, len: 10 }, 500, { maxLen: 20 }), { start: 100, len: 20 });
});

test("o ciclo da Prey vai das 18:00 às 18:00", () => {
  assert.equal(T.toPreyAxis(18 * 60), 0);
  assert.equal(T.toPreyAxis(0), 6 * 60);
  assert.equal(T.toPreyAxis(17 * 60 + 59), 1439);
  assert.equal(T.fromPreyAxis(T.toPreyAxis(5 * 60)), 5 * 60);
});
