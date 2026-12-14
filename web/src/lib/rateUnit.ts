import { useSyncExternalStore } from "react";
import { fmtShort } from "@/lib/utils";

/** Unidade em que o painel mostra os ganhos de XP e ouro. O servidor sempre manda por hora. */
export type RateUnit = "s" | "min" | "h" | "dia";

export const RATE_UNITS: Record<RateUnit, { option: string; suffix: string; words: string; fromHour: number }> = {
  s: { option: "Por Segundo (/s)", suffix: "/s", words: "por segundo", fromHour: 1 / 3600 },
  min: { option: "Por Minuto (/min)", suffix: "/min", words: "por minuto", fromHour: 1 / 60 },
  h: { option: "Por Hora (/h)", suffix: "/h", words: "por hora", fromHour: 1 },
  dia: { option: "Por Dia (/dia)", suffix: "/dia", words: "por dia", fromHour: 24 },
};
export const RATE_ORDER: RateUnit[] = ["s", "min", "h", "dia"];

/** Abaixo de 100 mostra uma casa decimal, para o "por segundo" não virar zero. */
export function fmtRate(value: number): string {
  if (value > 0 && value < 100) return (Math.round(value * 10) / 10).toLocaleString("pt-BR");
  return fmtShort(Math.round(value));
}

const KEY = "pim.rateUnit";
const valid = (v: unknown): v is RateUnit => RATE_ORDER.includes(v as RateUnit);

let current: RateUnit = "h";
try {
  const saved = localStorage.getItem(KEY);
  if (valid(saved)) current = saved;
} catch {
  /* sem armazenamento: fica por hora */
}

const subs = new Set<() => void>();

export function setRateUnit(v: RateUnit) {
  if (v === current) return;
  current = v;
  try {
    localStorage.setItem(KEY, v);
  } catch {
    /* ignora */
  }
  subs.forEach((f) => f());
}

export const useRateUnit = () =>
  useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => subs.delete(f);
    },
    () => current,
  );
