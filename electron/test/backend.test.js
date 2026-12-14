"use strict";
const test = require("node:test");
const assert = require("node:assert");
const http = require("node:http");
const path = require("node:path");
const backend = require("../backend");

const serve = (handler, port = 0) =>
  new Promise((resolve) => {
    const server = http.createServer(handler);
    server.listen(port, "127.0.0.1", () => resolve(server));
  });
const panel = (_req, res) => res.end(JSON.stringify({ ok: true }));

test("o app instalado usa o motor que vem dentro dele", () => {
  const cmd = backend.backendCommand({ packaged: true, resourcesPath: "C:\\app\\resources", root: "C:\\x", env: {} });
  assert.strictEqual(cmd.file, path.join("C:\\app\\resources", "backend", "PokeIdleBackend.exe"));
  assert.deepStrictEqual(cmd.args, []);
});

test("rodando da pasta, usa o Python do projeto", () => {
  const cmd = backend.backendCommand({ packaged: false, resourcesPath: "", root: "C:\\x", env: {} });
  assert.strictEqual(cmd.file, path.join("C:\\x", "venv", "Scripts", "python.exe"));
  assert.deepStrictEqual(cmd.args, [path.join("C:\\x", "backend.py")]);
  assert.strictEqual(cmd.cwd, "C:\\x");
});

test("sabe se a porta está livre, com o bot ou com outro programa", async () => {
  const mine = await serve(panel);
  const other = await serve((_req, res) => { res.statusCode = 404; res.end("nada"); });
  assert.strictEqual(await backend.probe(mine.address().port), "bot");
  assert.strictEqual(await backend.probe(other.address().port), "other");
  mine.close();
  other.close();
  assert.strictEqual(await backend.probe(await backend.freePort()), "free");
});

test("espera o painel responder antes de mostrar a tela", async () => {
  const port = await backend.freePort();
  let server;
  setTimeout(async () => { server = await serve(panel, port); }, 300);
  assert.strictEqual(await backend.waitForPanel(port, { timeoutMs: 5000, intervalMs: 50 }), true);
  server.close();
});

test("desiste na hora se o motor morrer", async () => {
  const started = Date.now();
  assert.strictEqual(await backend.waitForPanel(await backend.freePort(), { alive: () => false, timeoutMs: 5000 }), false);
  assert.ok(Date.now() - started < 1000);
});

test("entrega a porta e o próprio PID ao motor, e consegue encerrá-lo", async () => {
  const script = "if (process.env.TELEMETRY_PORT !== '4321' || process.env.POKEIDLE_PARENT_PID !== '99') process.exit(3); setInterval(() => {}, 1000)";
  let exited = null;
  const engine = backend.startBackend({
    command: { file: process.execPath, args: ["-e", script], cwd: __dirname },
    port: 4321,
    parentPid: 99,
    onExit: (code) => { exited = code; },
  });
  await new Promise((r) => setTimeout(r, 700));
  assert.strictEqual(engine.alive(), true, `o motor saiu com ${exited}`);
  await engine.stop();
  assert.strictEqual(engine.alive(), false);
});

test("um motor que não existe é avisado, sem derrubar o app", async () => {
  const code = await new Promise((resolve) => {
    backend.startBackend({ command: { file: "C:\\nao-existe.exe", args: [], cwd: __dirname }, port: 1, parentPid: 1, onExit: resolve });
  });
  assert.notStrictEqual(code, 0);
});
