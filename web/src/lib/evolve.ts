import { numId } from "./actions";
import { call } from "./admin";

export interface EvolveData {
  on: boolean;
  minPotency: number;
  includeTeam: boolean;
  buyStones: boolean;
  maxStonePrice: number;
  log: { ts: number; text: string }[];
}
export type EvolveCfg = Omit<EvolveData, "log">;

export const evolveApi = {
  get: (accId: string) => call<EvolveData>("GET", `/api/accounts/${numId(accId)}/evolve`),
  save: (accId: string, cfg: EvolveCfg) =>
    call<EvolveData>("PUT", `/api/accounts/${numId(accId)}/evolve`, cfg),
};
