// Confere a configuração do instalador contra o resto do projeto.
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const backend = require("../backend");

const root = path.join(__dirname, "..", "..");
const read = (file) => fs.readFileSync(path.join(root, file), "utf8");
const pkg = () => JSON.parse(read("package.json"));

test("o app abre pelo Electron, e a versão é a mesma do bot", () => {
  assert.strictEqual(pkg().main, "electron/main.js");
  assert.strictEqual(pkg().version, read("version.py").match(/VERSION = "(.+)"/)[1]);
});

test("gera um instalador NSIS para Windows", () => {
  const { win } = pkg().build;
  assert.deepStrictEqual(win.target, [{ target: "nsis", arch: ["x64"] }]);
  assert.ok(fs.existsSync(path.join(root, win.icon)));
});

test("o motor vai dentro do instalador, no lugar em que o app procura", () => {
  const [extra] = pkg().build.extraResources;
  const found = backend.backendCommand({ packaged: true, resourcesPath: "R", root, env: {} }).file;
  assert.strictEqual(found, path.join("R", extra.to, path.basename(found)));
  const script = read("scripts/build_backend.py");
  const name = path.basename(found, ".exe");
  assert.ok(script.includes(`NAME = "${name}"`), "o script precisa gerar o executável com esse nome");
  assert.strictEqual(extra.from, `build/backend/${name}`);
});

test("os arquivos da janela e a biblioteca de atualização vão junto", () => {
  assert.ok(pkg().build.files.includes("electron/**/*"));
  assert.ok(pkg().dependencies["electron-updater"], "precisa estar em dependencies, não só em devDependencies");
});

test("desinstalar ou atualizar nunca apaga os dados", () => {
  assert.strictEqual(pkg().build.nsis.deleteAppDataOnUninstall, false);
});

test("as atualizações vêm só do repositório do dono, nunca do projeto original", () => {
  assert.deepStrictEqual(pkg().build.publish, [{ provider: "github", owner: "brandieditor-beep", repo: "pokeidle-manager", releaseType: "release" }]);
  assert.match(read("updater.py"), /^REPO = "brandieditor-beep\/pokeidle-manager"$/m);
});

test("publicar manda o instalador, o bloco e o latest.yml da mesma versão", () => {
  const { releaseArgs } = require("../../scripts/publish-release");
  const dist = fs.mkdtempSync(path.join(require("node:os").tmpdir(), "pub-"));
  const put = (name, text = "x") => fs.writeFileSync(path.join(dist, name), text);
  assert.throws(() => releaseArgs({ dist, version: "6.8.0" }), /instalador/);
  put("PokeIdleManager-Setup-6.8.0.exe");
  put("PokeIdleManager-Setup-6.8.0.exe.blockmap");
  put("latest.yml", "version: 6.7.0\n");
  assert.throws(() => releaseArgs({ dist, version: "6.8.0" }), /latest\.yml/);
  put("latest.yml", "version: 6.8.0\n");
  const args = releaseArgs({ dist, version: "6.8.0" });
  assert.deepStrictEqual(args.slice(0, 5), ["release", "create", "v6.8.0", "--repo", "brandieditor-beep/pokeidle-manager"]);
  assert.deepStrictEqual(args.filter((a) => a.startsWith(dist)).map((a) => path.basename(a)),
    ["PokeIdleManager-Setup-6.8.0.exe", "PokeIdleManager-Setup-6.8.0.exe.blockmap", "latest.yml"]);
});
