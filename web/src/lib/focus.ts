import { numId } from "./actions";
import { call } from "./admin";

export type AntiWipeMode = "off" | "revive" | "center";

export interface FocusMon {
  id: number;
  name: string | null;
  level: number;
  hp: number;
  maxHp: number;
  shiny: boolean;
  looktype?: number | null;
}
/** O que o card mostra do Pokémon Foco (null/ausente = sem Foco). */
export interface FocusCard extends FocusMon {
  inTeam: boolean;
  mode: AntiWipeMode;
  state: "idle" | "waiting" | "going" | "healing";
}
export interface FocusData {
  focusId: number | null;
  mode: AntiWipeMode;
  team: FocusMon[];
  log: { ts: number; text: string }[];
  state: FocusCard["state"];
}

export const focusApi = {
  get: (accId: string) => call<FocusData>("GET", `/api/accounts/${numId(accId)}/focus`),
  save: (accId: string, focusId: number | null, mode: AntiWipeMode) =>
    call<{ ok: boolean }>("PUT", `/api/accounts/${numId(accId)}/focus`, { focusId, mode }),
};
