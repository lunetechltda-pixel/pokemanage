import { useSyncExternalStore } from "react";
import type { HuntFailure } from "./huntErrors";

/** Falha do último cálculo de hunt de cada conta. A tela do cartão mostra; ela some quando o cálculo volta a dar certo. */
const errors = new Map<string, HuntFailure>();
const listeners = new Set<() => void>();

export function setAutopilotError(accId: string, failure: HuntFailure | null) {
  if (failure === null) {
    if (!errors.delete(accId)) return;
  } else {
    if (errors.get(accId)?.full === failure.full) return;
    errors.set(accId, failure);
    console.warn(`[hunt automática] ${accId}: ${failure.full}`);
  }
  listeners.forEach((l) => l());
}

export const useAutopilotError = (accId: string | undefined): HuntFailure | null =>
  useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => (accId ? errors.get(accId) ?? null : null),
  );
