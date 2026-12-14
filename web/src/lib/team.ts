import { numId } from "./actions";
import { call } from "./admin";

export interface TeamMember {
  id: number;
  name: string;
  level: number;
  hp: number;
  maxHp: number;
  shiny: boolean;
  looktype: number | null;
  /** É o líder agora. */
  active: boolean;
  /** false = o nível dele passa do que o treinador pode usar. */
  usable: boolean;
}

export const teamApi = {
  list: (accId: string) => call<{ team: TeamMember[] }>("GET", `/api/accounts/${numId(accId)}/team`),
  lead: (accId: string, pokemonId: number) => call<{ ok: boolean }>("POST", `/api/accounts/${numId(accId)}/lead`, { pokemonId }),
};
