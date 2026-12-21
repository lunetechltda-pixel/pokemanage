// Roda o main.js de verdade com um Electron de mentira, para conferir o que ele faz ao abrir.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const Module = require("node:module");
const { EventEmitter } = require("node:events");

const log = { windows: [], external: [], menus: [], loads: [], dialogs: [], engine: [], handlers: {} };

class FakeWindow extends EventEmitter {
  constructor(options) {
    super();
    this.options = options;
    this.visible = false;
    this.webContents = Object.assign(new EventEmitter(), {
      send: () => {},
      setWindowOpenHandler: (fn) => (this.openHandler = fn),
    });
    log.windows.push(this);
  }
  async loadFile(file) { log.loads.push(file); this.emit("ready-to-show"); }
  async loadURL(url) { if (log.failLoad) { log.failLoad = false; throw new Error("ERR_ABORTED"); } this.url = url; log.loads.push(url); this.emit("ready-to-show"); }
  getNormalBounds() { return { x: 10, y: 20, width: 1100, height: 700 }; }
  isMaximized() { return false; }
  maximize() {}
  isVisible() { return this.visible; }
  destroy() { this.destroyed = true; this.visible = false; }
  show() { this.visible = true; }
  hide() { this.visible = false; }
  focus() {}
  restore() {}
  isMinimized() { return false; }
}

const app = Object.assign(new EventEmitter(), {
  isPackaged: true,
  setPath: (name, value) => (log.userData = name === "userData" ? value : log.userData),
  getPath: () => "C:\\Users\\x\\AppData\\Roaming",
  setAppUserModelId: () => {},
  getVersion: () => "6.0.0",
  requestSingleInstanceLock: () => true,
  whenReady: () => Promise.resolve(),
  quit: () => app.emit("before-quit"),
});

const electron = {
  app,
  BrowserWindow: FakeWindow,
  Menu: { setApplicationMenu: (m) => log.menus.push(m), buildFromTemplate: (t) => t },
  Tray: class extends EventEmitter { setToolTip() {} setContextMenu(m) { log.tray = m; } },
  ipcMain: { handle: (name, fn) => (log.handlers[name] = fn) },
  shell: { openExternal: async (url) => log.external.push(url) },
  dialog: { showMessageBox: async (_w, o) => { log.dialogs.push(o.message); return { response: 1 }; } },
};
const fakeBackend = {
  backendCommand: () => ({ file: "motor", args: [], cwd: "." }),
  probe: async () => "free",
  freePort: async () => 5000,
  waitForPanel: async () => true,
  startBackend: ({ port }) => {
    log.engine.push(`start ${port}`);
    return { alive: () => true, stop: async () => log.engine.push("stop") };
  },
};
const updater = Object.assign(new EventEmitter(), { checkForUpdates: async () => {}, downloadUpdate: async () => {}, quitAndInstall: () => {} });

const realLoad = Module._load;
Module._load = function (request, parent, ...rest) {
  if (request === "electron") return electron;
  if (request === "electron-updater") return { autoUpdater: updater };
  if (request === "./backend" && parent?.filename.endsWith("main.js")) return fakeBackend;
  return realLoad.call(this, request, parent, ...rest);
};
// Os relógios longos do main.js (procurar atualização) não podem segurar o teste aberto.
for (const name of ["setTimeout", "setInterval"]) {
  const real = global[name];
  global[name] = (fn, ms, ...args) => {
    const timer = real(fn, ms, ...args);
    return ms >= 1000 ? timer.unref() : timer;
  };
}
require("../main");
const settle = () => new Promise((r) => setTimeout(r, 30));

test("abre uma janela própria, sem menu, com título e ícone", async () => {
  await settle();
  assert.strictEqual(log.windows.length, 1);
  const o = log.windows[0].options;
  assert.strictEqual(o.title, "PokeIdle Manager");
  assert.ok(fs.existsSync(o.icon), "o ícone precisa existir");
  assert.deepStrictEqual(log.menus[0], null);
  assert.strictEqual(o.webPreferences.contextIsolation, true);
  assert.strictEqual(o.webPreferences.nodeIntegration, false);
  assert.ok(fs.existsSync(o.webPreferences.preload));
  assert.strictEqual(log.windows[0].visible, true);
});

test("mostra o painel dentro da janela e nunca abre o navegador ao iniciar", () => {
  assert.ok(fs.existsSync(log.loads[0]), "tela de carregamento");
  assert.strictEqual(log.loads.at(-1), "http://127.0.0.1:8080/");
  assert.deepStrictEqual(log.external, []);
});

test("os dados do app ficam junto dos dados do bot", () => {
  assert.match(log.userData, /PokeIdleManager[\\/]electron$/);
});

test("um link para fora abre no navegador só quando clicado; o próprio painel não sai do app", () => {
  const w = log.windows[0];
  assert.deepStrictEqual(w.openHandler({ url: "https://discord.gg/abc" }), { action: "deny" });
  assert.deepStrictEqual(log.external, ["https://discord.gg/abc"]);
  w.openHandler({ url: "file:///C:/Windows/notepad.exe" });
  assert.strictEqual(log.external.length, 1);
  let stopped = false;
  w.webContents.emit("will-navigate", { preventDefault: () => (stopped = true) }, "http://127.0.0.1:8080/#mapa");
  assert.strictEqual(stopped, false);
});

test("o chat pode ser solto numa janelinha, e os links dentro dela também vão para o navegador", () => {
  const w = log.windows[0];
  const answer = w.openHandler({ url: "about:blank" });
  assert.strictEqual(answer.action, "allow");
  assert.strictEqual(answer.overrideBrowserWindowOptions.autoHideMenuBar, true);
  let inside;
  w.webContents.emit("did-create-window", { webContents: Object.assign(new EventEmitter(), { setWindowOpenHandler: (fn) => (inside = fn) }) });
  const before = log.external.length;
  assert.deepStrictEqual(inside({ url: "https://pokeidle.io/guia" }), { action: "deny" });
  assert.deepStrictEqual(log.external.slice(before), ["https://pokeidle.io/guia"]);
});

test("só a tela do painel pode pedir atualização", async () => {
  const from = (url) => ({ senderFrame: { url } });
  assert.strictEqual(await log.handlers["update:state"](from("https://site-estranho.com/")), null);
  assert.strictEqual((await log.handlers["update:state"](from("http://127.0.0.1:8080/"))).current, "6.0.0");
});

test("a Ultra Economia troca a janela por uma nova com a tela leve, e depois volta", async () => {
  const panel = { senderFrame: { url: "http://127.0.0.1:8080/" } };
  const first = log.windows.at(-1);
  first.show();
  assert.strictEqual(await log.handlers["eco:set"]({ senderFrame: { url: "https://site-estranho.com/" } }, true, ""), null);
  assert.strictEqual(log.windows.length, 1);

  await log.handlers["eco:set"](panel, true, "#contas");
  const light = log.windows.at(-1);
  assert.notStrictEqual(light, first, "processo novo: a janela antiga não é reaproveitada");
  assert.strictEqual(first.destroyed, true);
  assert.strictEqual(light.url, "http://127.0.0.1:8080/eco.html#contas");
  assert.strictEqual(light.visible, true);
  assert.strictEqual(light.options.width, 1100);
  assert.strictEqual(light.options.webPreferences.preload, first.options.webPreferences.preload);

  await log.handlers["eco:set"]({ senderFrame: { url: light.url } }, false, "javascript:alert(1)");
  assert.strictEqual(light.destroyed, true);
  assert.strictEqual(log.windows.at(-1).url, "http://127.0.0.1:8080/", "só um #âncora passa");
});

test("se a janela nova não carregar, a troca acontece na janela atual", async () => {
  const current = log.windows.at(-1);
  log.failLoad = true;
  assert.strictEqual(await log.handlers["eco:set"]({ senderFrame: { url: current.url } }, true, ""), true);
  assert.strictEqual(log.windows.at(-1).destroyed, true, "a janela que falhou é jogada fora");
  assert.ok(!current.destroyed);
  assert.strictEqual(current.url, "http://127.0.0.1:8080/eco.html");
  await log.handlers["eco:set"]({ senderFrame: { url: current.url } }, false, "");
});

test("fechar a janela só esconde; Sair encerra o bot", async () => {
  const w = log.windows.filter((x) => !x.destroyed).at(-1);
  let prevented = false;
  w.emit("close", { preventDefault: () => (prevented = true) });
  assert.strictEqual(prevented, true);
  assert.strictEqual(w.visible, false);
  assert.ok(!log.engine.includes("stop"));
  log.tray.find((i) => i.label?.startsWith("Sair")).click();
  await settle();
  assert.ok(log.engine.includes("stop"));
});
