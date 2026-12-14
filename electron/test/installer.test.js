// A limpeza que o instalador faz antes de gravar a versão nova (electron/installer.nsh).
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

const root = path.join(__dirname, "..", "..");
const script = path.join(root, "electron", "installer.nsh");
const pkg = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
// só o que o NSIS executa: sem os comentários
const code = () => fs.readFileSync(script, "utf8").split(/\r?\n/).filter((l) => !l.trim().startsWith(";")).join("\n");

function findMakensis(dir, depth = 3) {
  if (!dir || !fs.existsSync(dir)) return null;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isFile() && entry.name.toLowerCase() === "makensis.exe") return full;
    const inside = entry.isDirectory() && depth > 0 ? findMakensis(full, depth - 1) : null;
    if (inside) return inside;
  }
  return null;
}

const makensis =
  process.env.MAKENSIS ||
  findMakensis(process.env.ELECTRON_BUILDER_CACHE) ||
  findMakensis(path.join(process.env.LOCALAPPDATA || os.tmpdir(), "electron-builder", "Cache", "nsis"));

test("o instalador usa a rotina de limpeza, e ela não vai dentro do app", () => {
  assert.strictEqual(pkg.build.nsis.include, "electron/installer.nsh");
  assert.ok(pkg.build.files.includes("!electron/installer.nsh"));
});

test("fecha só o que é do app: nunca o Python de ninguém, nem o próprio instalador junto", () => {
  const nsh = code();
  assert.ok(nsh.includes('/IM "PokeIdle Manager.exe"') && nsh.includes('/IM "PokeIdleBackend.exe"'));
  assert.ok(!/python/i.test(nsh), "o Python do usuário não é encerrado");
  assert.ok(!/taskkill[^\n]*\/T\b/.test(nsh), "/T mataria o instalador que o próprio app abriu para atualizar");
});

test("a pasta de dados das contas não é citada em nenhum comando", () => {
  assert.ok(!/\\PokeIdleManager["\\]/.test(code().replace(/\\Programs\\PokeIdleManager/g, "")));
});

test("apaga atalhos e sobras antigas, e deixa os dados e o resto como estavam", { skip: !makensis && "makensis não encontrado" }, () => {
  const box = fs.mkdtempSync(path.join(os.tmpdir(), "pim-limpeza-"));
  const at = (...parts) => path.join(box, ...parts);
  const put = (file) => {
    fs.mkdirSync(path.dirname(at(file)), { recursive: true });
    fs.writeFileSync(at(file), "x");
  };
  const removed = [
    "Desktop/PokeIdle Manager.lnk", "Desktop/PokeIdle Bot.lnk", "Desktop/PokeIdle Manager (2).lnk", "Desktop/PokeIdleManager - Atalho.lnk",
    "Programs/PokeIdle Manager.lnk", "Programs/PokeIdle Manager/PokeIdle Manager.lnk",
    "Local/Programs/PokeIdleManager/_internal/python.dll", "Local/Programs/PokeIdleManager/PokeIdleManager.exe", "Local/Programs/PokeIdleManager/unins000.exe",
    "install/resources/app.asar", "install/resources/backend/PokeIdleBackend.exe", "install/locales/pt-BR.pak", "install/velho.dll", "install/velho.pak",
    "Local/pokeidle-manager-updater/pending/antigo.exe",
  ];
  const kept = [
    "Desktop/PokeIdle.lnk", "Desktop/Jogo.lnk", "Desktop/PokeIdleManager-Setup-6.6.1.exe", "Programs/Outro.lnk",
    "Local/PokeIdleManager/data/app.db", "Local/PokeIdleManager/session_state.json",
    "install/Uninstall PokeIdle Manager.exe",
  ];
  [...removed, ...kept].forEach(put);
  const win = (rel) => at(rel).replace(/\//g, "\\");
  fs.writeFileSync(at("harness.nsi"), [
    "Unicode true",
    "!include LogicLib.nsh",
    `!define PIM_DESKTOP "${win("Desktop")}"`,
    `!define PIM_PROGRAMS "${win("Programs")}"`,
    `!define PIM_LOCAL "${win("Local")}"`,
    `!include "${script}"`,
    `OutFile "${win("harness.exe")}"`,
    "RequestExecutionLevel user",
    "SilentInstall silent",
    "Section",
    `  StrCpy $INSTDIR "${win("install")}"`,
    "  !insertmacro pimClean",
    "SectionEnd",
  ].join("\r\n"), "utf8");
  execFileSync(makensis, ["/V2", "/INPUTCHARSET", "UTF8", at("harness.nsi")]);
  execFileSync(at("harness.exe"), ["/S"]);

  assert.deepStrictEqual(removed.filter((f) => fs.existsSync(at(f))), [], "sobrou o que devia sair");
  assert.deepStrictEqual(kept.filter((f) => !fs.existsSync(at(f))), [], "saiu o que devia ficar");
  fs.rmSync(box, { recursive: true, force: true });
});
