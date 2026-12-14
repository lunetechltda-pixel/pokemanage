"use strict";
// Publica no GitHub a versão já gerada: é de lá que o botão "Procurar atualização" baixa.
// Uso: entre uma vez com `gh auth login`, gere o instalador (npm run dist) e rode `npm run publicar`.
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const { installerName } = require("./deliver-installer");

const REPO = "brandieditor-beep/pokeidle-manager";

/** Os argumentos do `gh release create`. Falha se o instalador ou o latest.yml não forem desta versão. */
function releaseArgs({ dist, version }) {
  const installer = installerName(version);
  const files = [installer, `${installer}.blockmap`, "latest.yml"].map((f) => path.join(dist, f));
  if (!files.slice(0, 2).every((f) => fs.existsSync(f))) throw new Error(`Não encontrei o instalador da ${version} em ${dist}. Gere-o antes (npm run dist).`);
  const feed = fs.existsSync(files[2]) ? fs.readFileSync(files[2], "utf8") : "";
  if (!new RegExp(`^version: ${version.replace(/\./g, "\\.")}\\s*$`, "m").test(feed)) throw new Error(`O latest.yml não é da versão ${version}. Gere o instalador de novo.`);
  return ["release", "create", `v${version}`, "--repo", REPO, "--title", version, "--notes", `PokeIdle Manager ${version}`, ...files];
}

module.exports = { releaseArgs, REPO };

if (require.main === module) {
  const root = path.join(__dirname, "..");
  const version = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8")).version;
  try {
    execFileSync("gh", releaseArgs({ dist: path.join(root, "dist_instalador"), version }), { stdio: "inherit" });
  } catch (e) {
    console.error(e.message);
    process.exit(1);
  }
}
