"use strict";
// Copia o instalador recém-gerado para a pasta "mandar pro gabriel roludo", na Área de Trabalho.
// Uso: node scripts/deliver-installer.js   (o `npm run dist` já chama no fim)
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

const FOLDER_NAME = "mandar pro gabriel roludo";
const installerName = (version) => `PokeIdleManager-Setup-${version}.exe`;

/** A Área de Trabalho de verdade: no Windows pode estar dentro do OneDrive, e não em %USERPROFILE%\Desktop. */
function desktopDir() {
  if (process.platform === "win32") {
    try {
      const out = execFileSync("powershell.exe", ["-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"], { encoding: "utf8", timeout: 15000 }).trim();
      if (out && fs.existsSync(out)) return out;
    } catch {
      /* cai no padrão abaixo */
    }
  }
  return path.join(process.env.USERPROFILE || os.homedir(), "Desktop");
}

/** Cria a pasta e copia só o instalador desta versão; o que já está lá fica como está. Devolve o caminho da cópia. */
function deliver({ dist, version, desktop }) {
  const from = path.join(dist, installerName(version));
  if (!fs.existsSync(from)) throw new Error(`Não encontrei o instalador ${from}. Gere-o antes (npm run dist).`);
  const dir = path.join(desktop, FOLDER_NAME);
  fs.mkdirSync(dir, { recursive: true });
  const to = path.join(dir, installerName(version));
  fs.copyFileSync(from, to);
  return to;
}

module.exports = { deliver, desktopDir, FOLDER_NAME, installerName };

if (require.main === module) {
  const root = path.join(__dirname, "..");
  const version = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8")).version;
  try {
    console.log(`Instalador copiado para: ${deliver({ dist: path.join(root, "dist_instalador"), version, desktop: desktopDir() })}`);
  } catch (e) {
    console.error(e.message);
    process.exit(1);
  }
}
