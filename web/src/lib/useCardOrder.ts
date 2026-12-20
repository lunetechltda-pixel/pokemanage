import { useCallback, useMemo, useSyncExternalStore } from "react";
import { call } from "@/lib/admin";
import { cleanLayout, effectiveOrder, swapCards, toggleBreak, type Layout } from "@/lib/layout";

/** A chave antiga guardava só a ordem, no navegador; hoje o desenho fica no app.db (e aqui como cópia). */
const KEY = "pokeidle-card-order";
const BREAKS = "pokeidle-card-breaks";
const URL = "/api/dashboard/layout";

/** Quando o último arrasto terminou: evita que o "clique" que o navegador gera ao soltar abra algo. */
export const dragState = { endedAt: 0 };
export const justDragged = () => performance.now() - dragState.endedAt < 250;

const read = (key: string): unknown => {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "[]");
  } catch {
    return [];
  }
};

let layout: Layout = cleanLayout({ order: read(KEY), breaks: read(BREAKS) });
let loaded = false;
let touched = false;
const subs = new Set<() => void>();

function publish(next: Layout) {
  layout = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(next.order));
    localStorage.setItem(BREAKS, JSON.stringify(next.breaks));
  } catch {
    /* sem armazenamento: vale o que está no app */
  }
  subs.forEach((f) => f());
}

const send = () => void call("PUT", URL, layout).catch(() => {});

function save(next: Layout) {
  touched = true;
  publish(next);
  send();
}

function load() {
  if (loaded) return;
  loaded = true;
  call<unknown>("GET", URL).then(
    (r) => {
      if (touched) return;
      const server = cleanLayout(r);
      if (server.order.length || server.breaks.length) publish(server);
      else if (layout.order.length) send(); // primeira vez: leva a ordem que estava só no navegador
    },
    () => {
      loaded = false;
    },
  );
}

const subscribe = (f: () => void) => {
  subs.add(f);
  load();
  return () => subs.delete(f);
};

/** Ordem e quebras de linha dos cards do Dashboard. */
export function useCardOrder(ids: string[]) {
  const saved = useSyncExternalStore(subscribe, () => layout);
  const order = useMemo(() => effectiveOrder(saved.order, ids), [saved.order, ids]);

  const swap = useCallback(
    (a: string, b: string) => {
      const next = swapCards(layout, ids, a, b);
      if (next) save(next);
    },
    [ids],
  );
  const toggle = useCallback((id: string) => save(toggleBreak({ ...layout, order: effectiveOrder(layout.order, ids) }, id)), [ids]);
  return { order, breaks: saved.breaks, swap, toggle };
}
