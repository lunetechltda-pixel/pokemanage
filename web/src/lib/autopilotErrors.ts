import { useSyncExternalStore } from "react";

/** Falha do último cálculo de hunt de cada conta. A tela do cartão mostra; ela some quando o cálculo volta a dar certo. */
const errors = new Map<string, string>();
const listeners = new Set<() => void>();

export function setAutopilotError(accId: string, text: string | null) {
  if (text === null) {
    if (!errors.delete(accId)) return;
  } else {
    if (errors.get(accId) === text) return;
    errors.set(accId, text);
    console.warn(`[hunt automática] ${accId}: ${text}`);
  }
  listeners.forEach((l) => l());
}

export const useAutopilotError = (accId: string | undefined): string | null =>
  useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => (accId ? errors.get(accId) ?? null : null),
  );
