// PokeIdle Manager para Windows: uma janela própria, o motor do bot rodando escondido por trás
// e a atualização automática. O navegador só abre quando a pessoa clica num link ou em "Abrir Navegador".
"use strict";

const { app, BrowserWindow, Menu, Tray, ipcMain, shell, dialog, session } = require("electron");
const { autoUpdater } = require("electron-updater");
const fs = require("node:fs");
const path = require("node:path");
const backend = require("./backend");
const { createUpdates } = require("./updates");

const NAME = "PokeIdle Manager";
const ROOT = path.join(__dirname, "..");
const ICON = path.join(__dirname, "assets", "icon.ico");
// Mesma pasta de dados de sempre; fica fora da instalação, então atualizar ou desinstalar não apaga nada.
const HOME = path.join(process.env.LOCALAPPDATA || app.getPath("appData"), "PokeIdleManager");
const PORT = Number(process.env.TELEMETRY_PORT || 8080);
const CHECK_EVERY_MS = 4 * 60 * 60 * 1000;

let win = null;
let tray = null;
let engine = null;
let panel = ""; // origem do painel, quando ele já está no ar
let quitting = false;
let eco = false; // Ultra Economia: a janela mostra só a tela leve
let swapping = false;
let crashes = [];

app.setPath("userData", path.join(HOME, "electron"));
app.setAppUserModelId("io.pokeidle.manager.desktop"); // igual ao appId do instalador

const updates = createUpdates({
  updater: autoUpdater,
  current: app.getVersion(),
  packaged: app.isPackaged,
  // O electron-builder grava este arquivo quando o package.json diz de onde baixar atualizações.
  configured: fs.existsSync(path.join(process.resourcesPath || "", "app-update.yml")),
  publish: (state) => win?.webContents.send("update:changed", state),
  beforeInstall: async () => {
    quitting = true;
    await engine?.stop();
  },
});

function showWindow() {
  if (!win) return;
  if (win.isMinimized()) win.restore();
  win.show();
  win.focus();
}

const isPanel = (url) => panel !== "" && url.startsWith(`${panel}/`);

/** Só endereços https, e só em resposta a um clique (Discord, guias). */
function openLink(url) {
  if (url.startsWith("https://")) void shell.openExternal(url);
}

/** Janela em branco é o chat solto, que a própria tela desenha. O resto sai para o navegador. */
function onNewWindow({ url }) {
  if (url === "about:blank") return { action: "allow", overrideBrowserWindowOptions: { title: NAME, icon: ICON, autoHideMenuBar: true, backgroundColor: "#171b1d" } };
  openLink(url);
  return { action: "deny" };
}

function createWindow(bounds = {}, autoShow = true) {
  const w = (win = new BrowserWindow({
    title: NAME,
    icon: ICON,
    width: 1280,
    height: 820,
    ...bounds,
    minWidth: 900,
    minHeight: 600,
    backgroundColor: "#171b1d",
    autoHideMenuBar: true,
    show: false,
    webPreferences: { preload: path.join(__dirname, "preload.js"), contextIsolation: true, nodeIntegration: false, sandbox: true },
  }));
  if (autoShow) w.once("ready-to-show", () => w.show());
  w.on("page-title-updated", (event) => event.preventDefault());
  w.on("close", (event) => {
    if (quitting) return;
    event.preventDefault(); // fechar esconde: o bot continua rodando na bandeja
    w.hide();
  });
  w.webContents.setWindowOpenHandler(onNewWindow);
  w.webContents.on("did-create-window", (child) => child.webContents.setWindowOpenHandler(onNewWindow));
  w.webContents.on("will-navigate", (event, url) => {
    if (isPanel(url)) return;
    event.preventDefault();
    openLink(url);
  });
  return w;
}

/**
 * Ultra Economia: troca a janela por uma nova, com a tela leve (ou de volta com o painel). Trocar só a página deixa
 * o processo da tela antiga com quase toda a memória; destruindo a janela, o processo vai embora (e o chat solto junto).
 */
async function setEco(on, hash) {
  if (swapping || !win || !panel) return false;
  swapping = true;
  const old = win;
  const visible = old.isVisible();
  const maximized = old.isMaximized();
  const url = `${panel}/${on ? "eco.html" : ""}${/^#[\w/-]*$/.test(hash) ? hash : ""}`;
  try {
    const next = createWindow(old.getNormalBounds(), false);
    try {
      await next.loadURL(url);
    } catch (e) {
      // A janela nova não carregou: fica com a atual e troca só a página (solta menos memória, mas o botão funciona).
      console.warn("não consegui abrir a janela nova:", e?.message || e);
      next.destroy();
      win = old;
      await old.loadURL(url);
      eco = on;
      return true;
    }
    eco = on;
    if (visible) {
      if (maximized) next.maximize();
      next.show();
      next.focus();
    }
    old.destroy();
    return true;
  } finally {
    swapping = false;
  }
}

function createTray() {
  tray = new Tray(ICON);
  tray.setToolTip(NAME);
  tray.setContextMenu(
    Menu.buildFromTemplate([
      { label: "Abrir o painel", click: showWindow },
      { label: "Procurar atualização", click: () => { showWindow(); void updates.check(); } },
      { type: "separator" },
      { label: "Sair (para o bot)", click: () => app.quit() },
    ]),
  );
  tray.on("click", showWindow);
}

async function ask(type, message, detail) {
  const { response } = await dialog.showMessageBox(win, { type, title: NAME, message, detail, buttons: ["Tentar de novo", "Fechar"], defaultId: 0, cancelId: 1 });
  return response === 0;
}

async function startEngine() {
  panel = "";
  let port = PORT;
  let who = await backend.probe(port);
  // Dois bots com as mesmas contas derrubariam um ao outro no jogo.
  while (who === "bot") {
    if (!(await ask("warning", "O PokeIdle Bot já está aberto neste computador.", "Feche o outro (ícone ao lado do relógio, depois Sair) e clique em Tentar de novo."))) return app.quit();
    who = await backend.probe(port);
  }
  if (who === "other") port = await backend.freePort();

  let up = false;
  const mine = backend.startBackend({
    command: backend.backendCommand({ packaged: app.isPackaged, resourcesPath: process.resourcesPath, root: ROOT, env: process.env }),
    port,
    parentPid: process.pid,
    onExit: () => {
      if (up && !quitting) void recover();
    },
  });
  engine = mine;
  if (!(await backend.waitForPanel(port, { alive: () => mine.alive() }))) {
    await mine.stop();
    return giveUp();
  }
  up = true;
  panel = `http://127.0.0.1:${port}`;
  await win.loadURL(`${panel}/${eco ? "eco.html" : ""}`);
}

/** O motor caiu com o app aberto: sobe de novo, mas sem ficar em laço se ele cair sem parar. */
async function recover() {
  const now = Date.now();
  crashes = [...crashes.filter((t) => now - t < 10 * 60 * 1000), now];
  if (crashes.length > 3) return giveUp();
  await win.loadFile(path.join(__dirname, "loading.html"));
  await startEngine();
}

async function giveUp() {
  showWindow();
  const again = await ask("error", "O motor do bot não conseguiu iniciar.", `O que aconteceu fica registrado em:\n${path.join(HOME, "bot.log")}`);
  if (!again) return app.quit();
  crashes = [];
  await startEngine();
}

function registerUpdateBridge() {
  const only = (fn) => async (event) => (isPanel(event.senderFrame?.url || "") ? fn() : null);
  ipcMain.handle("update:state", only(() => updates.state()));
  ipcMain.handle("update:check", only(() => updates.check()));
  ipcMain.handle("update:install", only(() => updates.install()));
  ipcMain.handle("eco:set", async (event, on, hash) => (isPanel(event.senderFrame?.url || "") ? setEco(!!on, String(hash || "")) : null));
}

// O painel é um PWA: o service worker guarda uma cópia dele na pasta do Electron e, depois de uma atualização, a janela
// podia abrir uma vez o painel da versão anterior. Ao mudar de versão joga essa cópia fora (as preferências, que ficam
// no localStorage, e as contas não são tocadas).
async function dropStaleCaches() {
  const marker = path.join(HOME, "electron", "last-version.txt");
  let last = "";
  try {
    last = fs.readFileSync(marker, "utf8").trim();
  } catch {
    /* primeira vez */
  }
  if (last === app.getVersion()) return;
  try {
    await session.defaultSession.clearStorageData({ storages: ["serviceworkers", "cachestorage"] });
    await session.defaultSession.clearCache();
    fs.mkdirSync(path.dirname(marker), { recursive: true });
    fs.writeFileSync(marker, app.getVersion());
  } catch (e) {
    console.warn("não consegui limpar o cache do painel:", e?.message || e);
  }
}

async function start() {
  await dropStaleCaches();
  Menu.setApplicationMenu(null);
  registerUpdateBridge();
  createWindow();
  createTray();
  await win.loadFile(path.join(__dirname, "loading.html"));
  await startEngine();
  if (app.isPackaged) {
    setTimeout(() => void updates.check(), 8000);
    setInterval(() => void updates.check(), CHECK_EVERY_MS);
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit(); // já há uma janela aberta: ela recebe o aviso abaixo e aparece
} else {
  app.on("second-instance", showWindow);
  app.on("window-all-closed", () => {}); // o app vive na bandeja
  app.on("before-quit", () => {
    quitting = true;
    void engine?.stop();
  });
  void app.whenReady().then(start);
}
