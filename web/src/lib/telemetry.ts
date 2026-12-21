import { useSyncExternalStore } from "react";
import { wsUrl } from "./api";
import { setEconomyMode } from "./visible";
import type { AccountSnapshot, ConnectionState, SnapshotMessage } from "./types";

/**
 * Store de telemetria fora do React (useSyncExternalStore).
 * - Cada conta mantem a MESMA referencia se nada mudou -> React.memo evita re-render.
 * - `lastMessageAt` fica em store separado para o indicador de saude nao
 *   re-renderizar os cards a cada snapshot.
 */

export interface HistoryPoint {
  t: number;
  [accountId: string]: number;
}

const HISTORY_MAX = 120;

interface DataState {
  order: string[];
  accounts: Record<string, AccountSnapshot>;
  history: HistoryPoint[];
}
interface LinkState {
  state: ConnectionState;
  lastMessageAt: number | null;
  attempts: number;
}

function createStore<T>(initial: T) {
  let value = initial;
  const listeners = new Set<() => void>();
  return {
    get: () => value,
    set(next: T) {
      value = next;
      listeners.forEach((l) => l());
    },
    subscribe(l: () => void) {
      listeners.add(l);
      return () => listeners.delete(l);
    },
  };
}

const data = createStore<DataState>({ order: [], accounts: {}, history: [] });
const link = createStore<LinkState>({ state: "connecting", lastMessageAt: null, attempts: 0 });

/** Igualdade profunda de valores vindos de JSON. Não depende de uma lista de campos: campo novo do servidor já conta. */
function deepEqual(x: unknown, y: unknown): boolean {
  if (x === y) return true;
  if (typeof x !== "object" || typeof y !== "object" || x === null || y === null) return false;
  if (Array.isArray(x) !== Array.isArray(y)) return false;
  if (Array.isArray(x) && Array.isArray(y)) {
    return x.length === y.length && x.every((v, i) => deepEqual(v, y[i]));
  }
  const ox = x as Record<string, unknown>;
  const oy = y as Record<string, unknown>;
  const kx = Object.keys(ox);
  if (kx.length !== Object.keys(oy).length) return false;
  return kx.every((k) => k in oy && deepEqual(ox[k], oy[k]));
}

/** Verdadeiro só se NADA na conta mudou (qualquer campo, em qualquer profundidade): aí a mesma referência é mantida. */
export const sameAccount = (a: AccountSnapshot, b: AccountSnapshot) => deepEqual(a, b);

export function applySnapshot(msg: SnapshotMessage) {
  if (typeof msg.economy === "boolean") setEconomyMode(msg.economy);
  const prev = data.get();
  let changed = false;
  const accounts: Record<string, AccountSnapshot> = {};
  // O servidor manda só o que mudou (delta): junta com o último estado conhecido da conta.
  const incoming: Record<string, AccountSnapshot> = {};
  for (const part of msg.accounts) {
    const old = prev.accounts[part.id];
    incoming[part.id] = msg.delta && old ? ({ ...old, ...part } as AccountSnapshot) : (part as AccountSnapshot);
  }
  const order = msg.order ?? msg.accounts.map((a) => a.id);
  for (const id of order) {
    const old = prev.accounts[id];
    const acc = incoming[id];
    if (!acc) {
      if (old) accounts[id] = old;
      continue;
    }
    if (old && sameAccount(old, acc)) accounts[id] = old;
    else {
      accounts[id] = acc;
      changed = true;
    }
  }
  const orderChanged = order.length !== prev.order.length || order.some((id, i) => id !== prev.order[i]);

  // Historico para os graficos: um ponto cada vez que alguma taxa muda (elas mudam de minuto em minuto).
  const point: HistoryPoint = { t: msg.ts };
  for (const id of order) {
    const acc = accounts[id];
    if (!acc) continue;
    point[`${id}:gold`] = acc.goldPerHour;
    point[`${id}:xp`] = acc.xpPerHour;
  }
  const last = prev.history[prev.history.length - 1];
  const moved = !last || Object.keys(point).some((k) => k !== "t" && point[k] !== last[k]);
  const history = moved ? [...prev.history, point].slice(-HISTORY_MAX) : prev.history;

  data.set({
    order: orderChanged ? order : prev.order,
    accounts: changed || orderChanged ? accounts : prev.accounts,
    history,
  });
  clockOffset = msg.ts - Date.now();
  link.set({ ...link.get(), lastMessageAt: Date.now() });
}

/** Diferença (servidor - navegador) medida no último snapshot, p/ cronômetros sem depender do relógio local. */
let clockOffset = 0;
export const serverNow = () => Date.now() + clockOffset;

// --------------------------------------------------------------- conexao

let started = false;

export function startTelemetry() {
  if (started) return;
  started = true;
  if (import.meta.env.VITE_MOCK) {
    void import("./mock").then((m) => m.startMock(applySnapshot, (s) => link.set({ ...link.get(), state: s })));
    return;
  }
  connect();
}

function connect() {
  const url = wsUrl();
  const attempts = link.get().attempts;
  link.set({ ...link.get(), state: attempts === 0 ? "connecting" : "reconnecting" });

  let ws: WebSocket;
  try {
    ws = new WebSocket(url);
  } catch {
    scheduleRetry();
    return;
  }
  ws.onopen = () => {
    link.set({ ...link.get(), state: "open", attempts: 0 });
    sendVisibility(ws);
  };
  current = ws;
  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data as string);
      if (msg?.type === "snapshot" && Array.isArray(msg.accounts)) applySnapshot(msg as SnapshotMessage);
    } catch {
      /* mensagem invalida: ignora */
    }
  };
  ws.onclose = () => {
    if (current === ws) current = null;
    scheduleRetry();
  };
  ws.onerror = () => ws.close();
}

// Aba oculta (tela apagada, outro app): o servidor passa a mandar com menos frequência. Ao voltar, manda na hora.
let current: WebSocket | null = null;
let forceHidden = false;
/** Ultra Economia: age como se a aba estivesse oculta (o servidor manda menos). Desligar manda o estado na hora. */
export function setForceHidden(on: boolean) {
  if (forceHidden === on) return;
  forceHidden = on;
  sendVisibility();
}
function sendVisibility(ws: WebSocket | null = current) {
  if (ws?.readyState !== WebSocket.OPEN) return;
  try {
    ws.send(JSON.stringify({ type: "visibility", hidden: document.hidden || forceHidden }));
  } catch {
    /* socket fechando: o reconectar cuida */
  }
}
if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => sendVisibility());

function scheduleRetry() {
  const attempts = link.get().attempts + 1;
  link.set({ ...link.get(), state: "reconnecting", attempts });
  // backoff exponencial: 1s, 2s, 4s ... max 15s
  setTimeout(connect, Math.min(15000, 1000 * 2 ** (attempts - 1)));
}

// ----------------------------------------------------------------- hooks

export const useAccountIds = () =>
  useSyncExternalStore(data.subscribe, () => data.get().order);

export const useAccountsMap = () =>
  useSyncExternalStore(data.subscribe, () => data.get().accounts);

/** Leitura pontual do mapa atual (para temporizadores): não assina nem re-renderiza. */
export const getAccountsNow = () => data.get().accounts;

/**
 * Assina só um valor derivado das contas. O componente re-renderiza apenas quando o resultado muda,
 * não a cada snapshot. `select` deve devolver um valor primitivo (número, texto, booleano): é ele que o React compara.
 */
export function useAccountsSelect<T extends string | number | boolean | null>(select: (accounts: Record<string, AccountSnapshot>) => T): T {
  return useSyncExternalStore(data.subscribe, () => select(data.get().accounts));
}

export function useAccount(id: string): AccountSnapshot | undefined {
  return useSyncExternalStore(data.subscribe, () => data.get().accounts[id]);
}

export const useHistory = () =>
  useSyncExternalStore(data.subscribe, () => data.get().history);

export const useLink = () => useSyncExternalStore(link.subscribe, link.get);
