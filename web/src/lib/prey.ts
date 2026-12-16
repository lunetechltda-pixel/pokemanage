import { numId } from "./actions";
import { call } from "./admin";

export type PreyBonus = "dano" | "defesa" | "captura" | "spawn";
export type PreyCategory = "tudo" | "pokemon" | "bonus" | "estrelas";

export interface PreyHunt {
  slug: string;
  name: string;
  level: number;
  /** O treinador tem nível para entrar. */
  allowed: boolean;
}
export interface PreyCard {
  /** As regiões das espécies sorteadas, em ordem de geração (ex.: Hoenn, Sinnoh). */
  regions?: string[];
  pk: number | null;
  name: string | null;
  bonus: PreyBonus | null;
  stars: number | null;
  value: number | null;
  options: { id: number; name: string; hunt: PreyHunt | null }[];
  rollCost: Record<"pokemon" | "bonus" | "estrelas", number>;
  hunt: PreyHunt | null;
}
export interface PreyData {
  /** O valor de cada bônus em 1 a 5 estrelas (vem do motor, para a tela não repetir a tabela). */
  bonusTable?: Record<PreyBonus, number[]>;
  day: string;
  /** Hora do servidor (ms) em que o jogo troca as cartelas. */
  resetsAt: number;
  unlocked: number;
  gold: number;
  cards: (PreyCard | null)[];
  hunting: { on: boolean; card: number; back: boolean };
  /** Por que a Prey não pode mandar a conta caçar agora (pausa manual), ou null. */
  holding: string | null;
}

export function bonusText(bonus: PreyBonus | null, value: number | null): string {
  if (!bonus || value == null) return "Sem bônus";
  if (bonus === "dano") return `+${value}% de dano`;
  if (bonus === "defesa") return `−${value}% de dano recebido`;
  if (bonus === "captura") return `+${value}% de captura`;
  return `+${value} no spawn`;
}

const base = (accId: string) => `/api/accounts/${numId(accId)}`;
type Reply = { ok: boolean; prey: PreyData };

export const preyApi = {
  view: (accId: string) => call<Reply>("GET", `${base(accId)}/prey`),
  roll: (accId: string, card: number, category: PreyCategory) => call<Reply>("POST", `${base(accId)}/prey/roll`, { card, category }),
  choose: (accId: string, card: number, pk: number) => call<Reply>("POST", `${base(accId)}/prey/choose`, { card, pk }),
  hunt: (accId: string, card: number, back: boolean) => call<Reply>("POST", `${base(accId)}/prey/hunt`, { card, back }),
  stop: (accId: string) => call<Reply>("DELETE", `${base(accId)}/prey/hunt`),
  resumeHunt: (accId: string) => call<{ ok: boolean }>("POST", `${base(accId)}/hunt-pause/resume`),
};
