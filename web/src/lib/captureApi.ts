import { numId } from "./actions";
import { call } from "./admin";
import type { AlertConfig } from "./captureEditor";

export type FilterMode = "all" | "only" | "except";
export interface FilterConfig {
  mode: FilterMode;
  species: string[];
  once?: boolean;
}
export interface ListedCapture {
  id: number;
  speciesId: number;
  looktype?: number | null;
  name: string;
  grade: number;
  shiny: boolean;
  ts: number;
}
type WithNames<T> = T & { suggestions: string[] };

const base = (acc: string) => `/api/accounts/${numId(acc)}`;

export const captureApi = {
  filter: (acc: string) => call<WithNames<FilterConfig>>("GET", `${base(acc)}/capture-filter`),
  saveFilter: (acc: string, c: FilterConfig) => call<FilterConfig & { ok: boolean }>("PUT", `${base(acc)}/capture-filter`, { mode: c.mode, species: c.species, once: !!c.once }),
  listed: (acc: string) => call<{ items: ListedCapture[] }>("GET", `${base(acc)}/captured-listed`),
  alerts: (acc: string) => call<WithNames<AlertConfig>>("GET", `${base(acc)}/capture-alerts`),
  /** `minGrade` vai como texto: a vírgula é aceita pelo motor. */
  saveAlerts: (acc: string, c: Omit<AlertConfig, "minGrade"> & { minGrade: string }) => call<AlertConfig & { ok: boolean }>("PUT", `${base(acc)}/capture-alerts`, c),
};
