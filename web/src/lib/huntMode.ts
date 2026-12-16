import { numId } from "./actions";
import { call } from "./admin";
import type { HuntLine } from "./huntAdvisor";

export type HuntModeId = "off" | "xp" | "gold" | "kills" | "outland" | "species" | "drop" | "pokedex" | "bestiary";
export interface HuntModeData {
  mode: HuntModeId;
  maxDeaths: number;
  last: { action: "off" | "switch" | "stay" | "blocked"; slug: string | null; reason: string; ts: number } | null;
  log: { ts: number; text: string }[];
}

export const MODE_NAME: Record<HuntModeId, string> = { off: "Desligado", xp: "Subir XP", gold: "Mais ouro", kills: "Mais abates por minuto", outland: "Gemas (Outland)", species: "Pokémon específico", drop: "Drop específico", pokedex: "Completar Pokédex", bestiary: "Bestiário" };

const base = (accId: string) => `/api/accounts/${numId(accId)}/hunt-mode`;
export const huntModeApi = {
  get: (accId: string) => call<HuntModeData>("GET", base(accId)),
  save: (accId: string, mode: HuntModeId, maxDeaths: number) => call<HuntModeData>("PUT", base(accId), { mode, maxDeaths }),
  ranking: (accId: string, lines: HuntLine[]) =>
    call<{ action: string }>("POST", `${base(accId)}/ranking`, {
      lines: lines.map(({ slug, xpPokemonH, ouroH, kph, mortesH, inviavel }) => ({ slug, xpPokemonH, ouroH, kph, mortesH, inviavel })),
    }),
};
