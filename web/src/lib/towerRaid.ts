import { numId } from "./actions";
import { call } from "./admin";

export interface TowerRaidCfg {
  raid: boolean;
  tower: boolean;
  target: number;
  hour: number;
  minute: number;
  /** Atraso aleatório máximo, em minutos (0 = no horário exato). */
  jitter: number;
  keepRaidToken: boolean;
  /** Quando faltam tokens para o andar-alvo. */
  onShortage: Shortage;
  /** Teto em ouro por Boss Token, usado quando onShortage = "buy". */
  maxTokenPrice: number;
}
export type Shortage = "skip" | "max" | "buy";
export interface TowerNext {
  state: "off" | "andamento" | "agendada" | "pendente" | "feita";
  at: number | null;
}
export interface TowerRaidData extends TowerRaidCfg {
  tokens: number;
  busy: boolean;
  log: { ts: number; text: string }[];
}
export const TOWER_TARGETS = [10, 20, 30, 40, 50, 60, 100] as const;
export const towerCost = (target: number) => (target === 100 ? 10 : target / 10);

export const towerRaidApi = {
  get: (accId: string) => call<TowerRaidData>("GET", `/api/accounts/${numId(accId)}/tower-raid`),
  save: (accId: string, cfg: TowerRaidCfg) => call<TowerRaidData>("PUT", `/api/accounts/${numId(accId)}/tower-raid`, cfg),
};
