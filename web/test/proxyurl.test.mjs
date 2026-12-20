// Endereço de proxy colado de uma vez: tipo, login opcional, porta, e recusa do https.
// Rode na pasta web:  node --test test/proxyurl.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "proxy-")), "p.mjs");
await build({ entryPoints: ["src/lib/proxyUrl.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { parseProxyUrl } = await import(pathToFileURL(out).href);

test("lê tipo, usuário, senha, host e porta", () => {
  assert.deepEqual(parseProxyUrl("socks5://ana:segredo@proxy.exemplo.com:1080"), {
    scheme: "socks5", host: "proxy.exemplo.com", port: "1080", username: "ana", password: "segredo",
  });
});

test("http sem login, e a barra final é ignorada", () => {
  assert.deepEqual(parseProxyUrl("http://10.0.0.5:8080/"), { scheme: "http", host: "10.0.0.5", port: "8080", username: "", password: "" });
});

test("sem tipo usa o escolhido na tela; senha com símbolos vem escapada", () => {
  const p = parseProxyUrl("ana:p%40ss%3A1@host.com:3128", "http");
  assert.equal(p.scheme, "http");
  assert.equal(p.password, "p@ss:1");
});

test("https e tipos desconhecidos são recusados com o motivo", () => {
  assert.match(parseProxyUrl("https://host.com:443").error, /https não é aceito/);
  assert.match(parseProxyUrl("ftp://host.com:21").error, /ftp não é aceito/);
});

test("formato errado e porta fora do limite dizem o que fazer", () => {
  assert.match(parseProxyUrl("host.com").error, /tipo:\/\/usuario:senha@host:porta/);
  assert.match(parseProxyUrl("socks5://host.com:70000").error, /1 e 65535/);
  assert.match(parseProxyUrl("   ").error, /Cole o endereço/);
});

test("formato host:porta:usuario:senha (o que os vendedores de proxy entregam)", () => {
  assert.deepEqual(parseProxyUrl("p1.exemplo.net:1337:usuario-10.0.0.1:se:nha", "http"), {
    scheme: "http", host: "p1.exemplo.net", port: "1337", username: "usuario-10.0.0.1", password: "se:nha",
  });
  assert.equal(parseProxyUrl("socks5://p1.exemplo.net:1080:u:s").scheme, "socks5");
});
