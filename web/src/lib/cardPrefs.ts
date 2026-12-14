import { useSyncExternalStore } from "react";

import { type CaptureChoice, readChoice } from "@/lib/captureView";

/** Preferências de cada cartão (cor, modo compacto e contador de capturas), lembradas neste computador. */
interface Prefs {
  colors: Record<string, string>;
  /** Cartões que fogem do botão global. */
  compact: Record<string, boolean>;
  allCompact: boolean;
  capture: Record<string, CaptureChoice>;
}

const KEY = "pim.cardPrefs";

function read(): Prefs {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Prefs>;
    return { colors: v.colors ?? {}, compact: v.compact ?? {}, allCompact: !!v.allCompact, capture: v.capture ?? {} };
  } catch {
    return { colors: {}, compact: {}, allCompact: false, capture: {} };
  }
}

let current = read();
const subs = new Set<() => void>();

function save(next: Prefs) {
  current = next;
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    /* sem armazenamento: vale só até fechar */
  }
  subs.forEach((f) => f());
}

const subscribe = (f: () => void) => {
  subs.add(f);
  return () => subs.delete(f);
};

export function setCardColor(id: string, hex: string | null) {
  const colors = { ...current.colors };
  if (hex) colors[id] = hex;
  else delete colors[id];
  save({ ...current, colors });
}

export const setCardCompact = (id: string, compact: boolean) => save({ ...current, compact: { ...current.compact, [id]: compact } });
/** O botão do topo vale para todos e esquece as escolhas individuais. */
export const setAllCompact = (allCompact: boolean) => save({ ...current, compact: {}, allCompact });

export const setCaptureChoice = (id: string, choice: CaptureChoice) => save({ ...current, capture: { ...current.capture, [id]: choice } });

const DEFAULT_CHOICE = readChoice(null);
export const useCaptureChoice = (id: string): CaptureChoice => {
  const raw = useSyncExternalStore(subscribe, () => current.capture[id]);
  return raw ? readChoice(raw) : DEFAULT_CHOICE;
};
/** Todas as cores de cartão, para listas que pintam várias contas de uma vez. */
export const useCardColors = (): Record<string, string> => useSyncExternalStore(subscribe, () => current.colors);
export const useCardColor = (id: string): string | null => useSyncExternalStore(subscribe, () => current.colors[id] ?? null);
export const useCardCompact = (id: string): boolean => useSyncExternalStore(subscribe, () => current.compact[id] ?? current.allCompact);
export const useAllCompact = (): boolean => useSyncExternalStore(subscribe, () => current.allCompact);
