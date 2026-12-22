import { numId } from "./actions";
import { call } from "./admin";
import type { TowerBoss, TowerChoices } from "./activities";
import type { TowerSide } from "./towerFloors";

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
  /** A conta está dentro da Torre agora (Prey e troca de hunt ficam travadas). */
  busy?: boolean;
  /** Andar lido do jogo, quando ele informa. */
  floor?: number | null;
}
export interface TowerRaidData extends TowerRaidCfg {
  tokens: number;
  busy: boolean;
  log: { ts: number; text: string }[];
  /** Pokémon da equipe da conta, para escolher o alvo de "Reviver" e de "AoE 3×3". */
  team?: { id: number; name: string; level: number; hp: number; maxHp?: number; slot?: number; speciesId?: number | null; types: string[] }[];
  /** Alvo escolhido por opção (id do Pokémon) e as opções para as quais o app já viu o formato na janela do jogo. */
  targets?: Record<string, number>;
  frames?: Record<string, string>;
  options?: { id: string; seen: boolean }[];
  /** Lado dos andares sem escolha própria (null = ainda vale a lista antiga de marcação). */
  strategy?: TowerSide | null;
  floors?: Record<string, TowerSide>;
  /** Um bloco de condições do chefe por dezena, até o andar máximo (`target`). */
  bossBlocks?: Record<string, TowerBoss>;
  choices?: TowerChoices;
  smart?: boolean;
}
export type TowerFloorsPatch = Partial<{ tower: boolean; target: number; strategy: TowerSide; floors: Record<string, TowerSide>; bossBlocks: Record<string, TowerBoss>; smart: boolean; hour: number; minute: number; jitter: number; onShortage: Shortage; maxTokenPrice: number }>;
export const TOWER_TARGETS = [10, 20, 30, 40, 50, 60, 100] as const;
export const towerCost = (target: number) => (target === 100 ? 10 : target / 10);

export const towerRaidApi = {
  get: (accId: string) => call<TowerRaidData>("GET", `/api/accounts/${numId(accId)}/tower-raid`),
  /** Grava só o alvo das vantagens do chefe desta conta; o resto da configuração segue como está. */
  saveTargets: (accId: string, targets: Record<string, number>) => call<TowerRaidData>("PUT", `/api/accounts/${numId(accId)}/tower-raid`, { targets }),
  /** Repete em `accId` a Torre inteira da conta `from`. */
  copy: (accId: string, from: string) => call<TowerRaidData>("POST", `/api/accounts/${numId(accId)}/tower-raid/copy`, { from: Number(numId(from)) }),
  patch: (accId: string, body: TowerFloorsPatch) => call<TowerRaidData>("PUT", `/api/accounts/${numId(accId)}/tower-raid`, body),
  save: (accId: string, cfg: TowerRaidCfg) => call<TowerRaidData>("PUT", `/api/accounts/${numId(accId)}/tower-raid`, cfg),
};
