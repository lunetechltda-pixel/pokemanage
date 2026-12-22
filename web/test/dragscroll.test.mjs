// Arrastar para rolar. Rode na pasta web:  node --test test/dragscroll.test.mjs
import assert from "node:assert/strict";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import { test } from "node:test";
import { build } from "esbuild";

const out = path.join(mkdtempSync(path.join(tmpdir(), "drag-")), "drag.mjs");
await build({ entryPoints: ["src/lib/dragScroll.ts"], bundle: true, format: "esm", platform: "browser", outfile: out, logLevel: "silent" });
const { installDragScroll } = await import(pathToFileURL(out).href);

/** Documento de mentira: guarda os ouvintes e devolve o que `closest` deve achar. */
function setup({ tabs = false, control = false } = {}) {
  const on = {};
  const doc = {
    addEventListener: (type, fn) => ((on[type] ??= []).push(fn)),
    removeEventListener: () => {},
    body: { style: {} },
  };
  const bar = { scrollLeft: 100, scrollTop: 0, scrollWidth: 900, clientWidth: 300, scrollHeight: 40, clientHeight: 40 };
  const main = { scrollLeft: 0, scrollTop: 200, scrollWidth: 300, clientWidth: 300, scrollHeight: 2000, clientHeight: 500 };
  const target = {
    closest: (selector) => {
      if (selector === ".acc-tabs") return tabs ? bar : null;
      if (selector === "#area-rolagem") return main;
      return control ? {} : null;
    },
  };
  const fire = (type, event = {}) => {
    const e = { button: 0, buttons: 1, pointerType: "mouse", target, clientX: 0, clientY: 0, prevented: false, stopped: false, ...event };
    e.preventDefault = () => (e.prevented = true);
    e.stopPropagation = () => (e.stopped = true);
    for (const fn of on[type] ?? []) fn(e);
    return e;
  };
  installDragScroll(doc);
  return { bar, main, fire };
}

test("arrastar as abas rola de lado e o clique depois do arrasto não vale", () => {
  const { bar, fire } = setup({ tabs: true });
  fire("pointerdown", { clientX: 200 });
  fire("pointermove", { clientX: 140 });
  assert.equal(bar.scrollLeft, 160);
  fire("pointerup", { clientX: 140 });
  assert.equal(fire("click").stopped, true);
  assert.equal(fire("click").stopped, false);          // só o clique do próprio arrasto é engolido
});

test("um clique com tremida de até 5px continua sendo clique", () => {
  const { bar, fire } = setup({ tabs: true });
  fire("pointerdown", { clientX: 200 });
  fire("pointermove", { clientX: 196 });
  fire("pointerup", { clientX: 196 });
  assert.equal(bar.scrollLeft, 100);
  assert.equal(fire("click").stopped, false);
});

test("a área principal rola na vertical, menos quando o arrasto começa num controle", () => {
  const free = setup();
  free.fire("pointerdown", { clientY: 300 });
  free.fire("pointermove", { clientY: 250 });
  assert.equal(free.main.scrollTop, 250);
  const busy = setup({ control: true });
  busy.fire("pointerdown", { clientY: 300 });
  busy.fire("pointermove", { clientY: 250 });
  assert.equal(busy.main.scrollTop, 200);
});

test("toque e botão direito ficam com o comportamento normal", () => {
  for (const extra of [{ pointerType: "touch" }, { button: 2 }]) {
    const { main, fire } = setup();
    fire("pointerdown", { clientY: 300, ...extra });
    fire("pointermove", { clientY: 200 });
    assert.equal(main.scrollTop, 200);
  }
});
