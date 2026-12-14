// Confere o Pix: CRC, campos do BR Code e, de verdade, que o QR desenhado é lido por um decodificador.
// Rode na pasta web (com `npm install`):  node --test test/pix.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";
import jsQR from "jsqr";

const out = path.join(mkdtempSync(path.join(tmpdir(), "pix-")), "pix.mjs");
await build({ entryPoints: ["src/lib/pix.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const pix = await import(pathToFileURL(out).href);

test("o CRC16 bate com o valor de referência do padrão (CCITT-FALSE)", () => {
  assert.equal(pix.crc16("123456789"), "29B1");
});

test("o payload tem os campos do BR Code, a chave e nenhum valor fixo", () => {
  const p = pix.pixPayload();
  assert.ok(p.startsWith("000201010211"), "formato 01 e uso repetido (11)");
  assert.ok(p.includes("0014br.gov.bcb.pix0136c4112783-7a2f-4e8f-bcdf-ed1f994a6c96"), "conta com a chave");
  assert.ok(p.includes("5303986") && p.includes("5802BR"), "moeda real e país");
  assert.equal(p.slice(-8, -4), "6304", "o CRC vem depois do identificador 63");
  assert.equal(p.slice(-4), pix.crc16(p.slice(0, -4)), "o CRC final confere");
});

test("nenhum campo traz valor (id 54) na lista de campos de primeiro nível", () => {
  const p = pix.pixPayload();
  const ids = [];
  for (let i = 0; i < p.length; ) {
    ids.push(p.slice(i, i + 2));
    i += 4 + Number(p.slice(i + 2, i + 4));
  }
  assert.deepEqual(ids, ["00", "01", "26", "52", "53", "58", "59", "60", "62", "63"]);
});

test("o QR desenhado é lido de volta e devolve exatamente o mesmo texto", () => {
  const text = pix.pixPayload();
  const m = pix.qrMatrix(text);
  const scale = 6;
  const size = m.length * scale;
  const px = new Uint8ClampedArray(size * size * 4);
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++) {
      const dark = m[Math.floor(y / scale)][Math.floor(x / scale)];
      const o = (y * size + x) * 4;
      px[o] = px[o + 1] = px[o + 2] = dark ? 0 : 255;
      px[o + 3] = 255;
    }
  const got = jsQR(px, size, size);
  assert.ok(got, "o decodificador achou o QR");
  assert.equal(got.data, text);
});
