import { test } from "node:test";
import assert from "node:assert/strict";
import { build } from "esbuild";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const out = join(mkdtempSync(join(tmpdir(), "proxyfilter-")), "proxyfilter.mjs");
await build({ entryPoints: ["src/lib/proxyFilter.ts"], bundle: true, format: "esm", platform: "neutral", outfile: out, logLevel: "silent" });
const { proxyGroups, idsFor, ALL, DIRECT } = await import(pathToFileURL(out).href);

const accounts = {
  acc1: { proxy: null, proxyName: null },
  acc2: { proxy: "http", proxyName: "Proxy 2" },
  acc3: { proxy: "socks5", proxyName: "Proxy 1" },
  acc4: { proxy: "http", proxyName: "Proxy 2" },
};
const ids = ["acc1", "acc2", "acc3", "acc4"];

test("as contas se dividem em Direto e um grupo por proxy, com o IP quando conhecido", () => {
  const groups = proxyGroups(ids, accounts, [{ label: "Proxy 1", host: "a.example", lastIp: "203.0.113.7" }]);
  assert.deepEqual(groups.map((g) => [g.label, g.ids]), [
    ["Direto (IP local)", ["acc1"]],
    ["Proxy 1 (203.0.113.7)", ["acc3"]],
    ["Proxy 2", ["acc2", "acc4"]],
  ]);
  assert.equal(groups[0].key, DIRECT);
});

test("sem nenhuma conta em proxy não há o que filtrar", () => {
  assert.deepEqual(proxyGroups(["acc1"], accounts, []), []);
});

test("o filtro mantém a ordem dos cartões; um grupo que sumiu volta para Todas", () => {
  const groups = proxyGroups(ids, accounts, []);
  const order = ["acc4", "acc1", "acc3", "acc2"];
  assert.deepEqual(idsFor(order, groups, groups[2].key), ["acc4", "acc2"]);
  assert.deepEqual(idsFor(order, groups, ALL), order);
  assert.deepEqual(idsFor(order, groups, "p:Apagado"), order);
});
