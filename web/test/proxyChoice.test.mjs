import { test } from "node:test";
import assert from "node:assert/strict";
import { backupChoices, choiceBody, choiceOf, proxySeats } from "../src/lib/proxyChoice.ts";

const proxies = [
  { id: 1, host: "a.net", primary: ["Ash", "Misty"], backup: ["Brock"] },
  { id: 2, host: "A.net", primary: ["Gary"], backup: ["Ash"] },
  { id: 3, host: "b.net", primary: [], backup: [] },
];

test("a conta mostra o proxy que tem", () => {
  assert.deepEqual(choiceOf({ proxy: null }), { mode: "none", proxyId: null, backupId: null });
  assert.deepEqual(choiceOf({ proxy: {}, proxyId: 1, backupProxyId: 3 }), { mode: "saved", proxyId: 1, backupId: 3 });
  assert.deepEqual(choiceOf({ proxy: {} }), { mode: "manual", proxyId: null, backupId: null });
});

test("o pedido leva só o que a escolha pede", () => {
  assert.deepEqual(choiceBody({ mode: "saved", proxyId: 1, backupId: null }, { host: "x" }), { proxy_id: 1, backup_proxy_id: null });
  assert.deepEqual(choiceBody({ mode: "manual", proxyId: null, backupId: 3 }, { host: "x" }), { proxy: { host: "x" }, backup_proxy_id: 3 });
  assert.deepEqual(choiceBody({ mode: "none", proxyId: 1, backupId: 3 }, null), { proxy: null, proxy_id: null, backup_proxy_id: null });
});

test("o reserva nunca é o principal e as vagas contam por IP", () => {
  assert.deepEqual(backupChoices(proxies, 1).map((p) => p.id), [2, 3]);
  assert.equal(proxySeats(proxies, proxies[0]), 4);
  assert.equal(proxySeats(proxies, proxies[2]), 0);
});
