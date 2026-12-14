// O motor do bot (Python) rodando escondido, como processo filho do app.
"use strict";

const childProcess = require("node:child_process");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");

const EXE = "PokeIdleBackend.exe";

/** Instalado, o motor vem dentro do app; rodando da pasta do projeto, é o Python do venv. */
function backendCommand({ packaged, resourcesPath, root, env }) {
  if (packaged) {
    const dir = path.join(resourcesPath, "backend");
    return { file: path.join(dir, EXE), args: [], cwd: dir };
  }
  return { file: env.POKEIDLE_PYTHON || path.join(root, "venv", "Scripts", "python.exe"), args: [path.join(root, "backend.py")], cwd: root };
}

/** "bot" = o painel já responde nessa porta; "other" = outro programa; "free" = ninguém. */
function probe(port, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get({ host: "127.0.0.1", port, path: "/healthz", timeout: timeoutMs }, (res) => {
      let body = "";
      res.setEncoding("utf8");
      res.on("data", (chunk) => (body += chunk));
      res.on("end", () => {
        try {
          resolve(res.statusCode === 200 && JSON.parse(body).ok === true ? "bot" : "other");
        } catch {
          resolve("other");
        }
      });
    });
    req.on("timeout", () => req.destroy(new Error("timeout")));
    req.on("error", (e) => resolve(e.code === "ECONNREFUSED" ? "free" : "other"));
  });
}

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => resolve(port));
    });
  });
}

/** Espera o painel responder. Desiste se o motor morrer ou se passar do prazo. */
async function waitForPanel(port, { alive = () => true, timeoutMs = 90_000, intervalMs = 300 } = {}) {
  const end = Date.now() + timeoutMs;
  while (Date.now() < end && alive()) {
    if ((await probe(port)) === "bot") return true;
    await new Promise((r) => setTimeout(r, intervalMs));
  }
  return false;
}

function startBackend({ command, port, parentPid, onExit = () => {} }) {
  let running = true;
  let finished;
  const exited = new Promise((resolve) => (finished = resolve));
  const child = childProcess.spawn(command.file, command.args, {
    cwd: command.cwd,
    env: { ...process.env, TELEMETRY_PORT: String(port), POKEIDLE_PARENT_PID: String(parentPid) },
    stdio: "ignore",
    windowsHide: true,
  });
  const done = (code) => {
    if (!running) return;
    running = false;
    finished();
    onExit(code);
  };
  child.once("exit", (code) => done(code ?? 1));
  child.once("error", () => done(1)); // o arquivo não existe ou o Windows bloqueou

  return {
    alive: () => running,
    /** Encerra o motor e o que ele abriu (janelas de login e do jogo). */
    async stop() {
      if (!running) return;
      if (process.platform === "win32") childProcess.spawnSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], { windowsHide: true });
      else child.kill("SIGKILL");
      await exited;
    },
  };
}

module.exports = { backendCommand, probe, freePort, waitForPanel, startBackend };
