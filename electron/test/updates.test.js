"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { EventEmitter } = require("node:events");
const { createUpdates } = require("../updates");

/** Faz o papel do autoUpdater do electron-updater. */
function fakeUpdater({ found = null, fail = null } = {}) {
  const u = new EventEmitter();
  u.calls = [];
  u.checkForUpdates = async () => {
    u.calls.push("check");
    if (fail) throw new Error(fail);
    if (found) u.emit("update-available", { version: found });
    else u.emit("update-not-available", {});
  };
  u.downloadUpdate = async () => {
    u.calls.push("download");
    u.emit("download-progress", { percent: 41.6 });
    u.emit("update-downloaded", { version: found });
  };
  u.quitAndInstall = () => u.calls.push("install");
  return u;
}
const make = (updater, extra = {}) => {
  const seen = [];
  const updates = createUpdates({ updater, current: "6.0.0", packaged: true, configured: true, publish: (s) => seen.push(s), beforeInstall: async () => updater.calls.push("stop-bot"), ...extra });
  return { updates, seen };
};

test("sem endereço de atualizações configurado, explica em vez de dar erro", async () => {
  const u = fakeUpdater();
  const { updates } = make(u, { configured: false });
  const s = await updates.check();
  assert.strictEqual(s.status, "unconfigured");
  assert.match(s.message, /atualiza/i);
  assert.deepStrictEqual(u.calls, []);
});

test("avisa quando há versão nova, sem baixar sozinho", async () => {
  const u = fakeUpdater({ found: "6.1.0" });
  const { updates } = make(u);
  const s = await updates.check();
  assert.deepStrictEqual([s.status, s.version, s.current], ["available", "6.1.0", "6.0.0"]);
  assert.strictEqual(u.autoDownload, false);
  assert.deepStrictEqual(u.calls, ["check"]);
});

test("diz quando já está na versão mais recente", async () => {
  const { updates } = make(fakeUpdater());
  assert.strictEqual((await updates.check()).status, "none");
});

test("falha de rede vira uma mensagem legível", async () => {
  const { updates } = make(fakeUpdater({ fail: "net::ERR_INTERNET_DISCONNECTED" }));
  const s = await updates.check();
  assert.strictEqual(s.status, "error");
  assert.match(s.message, /internet/i);
});

test("ao clicar em atualizar: baixa, para o bot e só então instala", async () => {
  const u = fakeUpdater({ found: "6.1.0" });
  const { updates, seen } = make(u);
  await updates.check();
  await updates.install();
  await new Promise((r) => setImmediate(r));
  assert.deepStrictEqual(u.calls, ["check", "download", "stop-bot", "install"]);
  assert.ok(seen.some((s) => s.status === "downloading" && s.percent === 42));
});

test("não instala nada se não há versão nova", async () => {
  const u = fakeUpdater();
  const { updates } = make(u);
  await updates.check();
  await updates.install();
  assert.deepStrictEqual(u.calls, ["check"]);
});

test("antes da primeira publicação no GitHub, o aviso sai em português", async () => {
  for (const fail of ["No published versions on GitHub", "Cannot find latest.yml in the latest release artifacts: HttpError: 404"]) {
    const { updates } = make(fakeUpdater({ fail }));
    assert.match((await updates.check()).message, /nenhuma versão publicada/i);
  }
});
