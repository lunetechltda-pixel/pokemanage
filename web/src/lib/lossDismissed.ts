/** "Manter bloqueado": o alerta vermelho não volta a perguntar pelo mesmo item, preço e conta.
 *  Só esconde o aviso — o bloqueio em si é do motor e continua valendo. */
import { useSyncExternalStore } from "react";

const KEY = "loss-dismissed";
const MAX = 2000;
const listeners = new Set<() => void>();

function read(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

let current: ReadonlySet<string> = new Set(typeof localStorage === "undefined" ? [] : read());

export const lossKey = (acc: string, itemId: number, moeda: string, price: number) => `${acc}:${itemId}:${moeda}:${price}`;

export function dismissLoss(key: string): void {
  if (current.has(key)) return;
  const next = [...current, key].slice(-MAX);
  current = new Set(next);
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    /* sem armazenamento: vale só até fechar */
  }
  listeners.forEach((l) => l());
}

export function useDismissedLosses(): ReadonlySet<string> {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => current,
  );
}
