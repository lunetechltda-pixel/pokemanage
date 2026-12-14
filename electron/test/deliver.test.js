// Depois de gerar o instalador, o script copia o .exe para a pasta "mandar pro gabriel roludo" da Área de Trabalho.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { deliver, FOLDER_NAME, installerName } = require("../../scripts/deliver-installer");

const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "deliver-"));

test("o nome do instalador segue a versão", () => {
  assert.equal(installerName("6.5.0"), "PokeIdleManager-Setup-6.5.0.exe");
  assert.equal(FOLDER_NAME, "mandar pro gabriel roludo");
});

test("cria a pasta na Área de Trabalho e copia o instalador para dentro dela", () => {
  const dist = tmp();
  const desktop = tmp();
  fs.writeFileSync(path.join(dist, installerName("6.5.0")), "conteudo");
  const to = deliver({ dist, version: "6.5.0", desktop });
  assert.equal(to, path.join(desktop, FOLDER_NAME, installerName("6.5.0")));
  assert.equal(fs.readFileSync(to, "utf8"), "conteudo");
});

test("não mexe no que já está na pasta (outros instaladores ou arquivos)", () => {
  const dist = tmp();
  const desktop = tmp();
  const dir = path.join(desktop, FOLDER_NAME);
  fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir, "PokeIdleManager-Setup-6.4.0.exe"), "antigo");
  fs.writeFileSync(path.join(dir, "leia-me.txt"), "nota");
  fs.writeFileSync(path.join(dist, installerName("6.5.0")), "novo");
  deliver({ dist, version: "6.5.0", desktop });
  assert.equal(fs.readFileSync(path.join(dir, "PokeIdleManager-Setup-6.4.0.exe"), "utf8"), "antigo");
  assert.equal(fs.readFileSync(path.join(dir, "leia-me.txt"), "utf8"), "nota");
  assert.equal(fs.readFileSync(path.join(dir, installerName("6.5.0")), "utf8"), "novo");
});

test("refazer a mesma versão troca só aquele arquivo", () => {
  const dist = tmp();
  const desktop = tmp();
  fs.writeFileSync(path.join(dist, installerName("6.5.0")), "um");
  deliver({ dist, version: "6.5.0", desktop });
  fs.writeFileSync(path.join(dist, installerName("6.5.0")), "dois");
  const to = deliver({ dist, version: "6.5.0", desktop });
  assert.equal(fs.readFileSync(to, "utf8"), "dois");
});

test("sem instalador gerado, avisa em vez de criar pasta vazia", () => {
  const desktop = tmp();
  assert.throws(() => deliver({ dist: tmp(), version: "6.5.0", desktop }), /não encontrei/i);
  assert.equal(fs.existsSync(path.join(desktop, FOLDER_NAME)), false);
});
