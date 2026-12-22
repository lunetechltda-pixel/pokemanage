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
  area?: string | null;
}
export interface PreyCard {
  /** As regiões das espécies sorteadas, em ordem de geração (ex.: Hoenn, Sinnoh). */
  regions?: string[];
  pk: number | null;
  name: string | null;
  bonus: PreyBonus | null;
  stars: number | null;
  value: number | null;
  options: { id: number; name: string; hunt: PreyHunt | null; /** Mapas em que a espécie aparece. */ areas?: string[] }[];
  /** Mapas em que a cartela pode caçar (vazio = todos). */
  areas?: string[];
  rollCost: Record<"pokemon" | "bonus" | "estrelas", number>;
  hunt: PreyHunt | null;
}
/** Um horário da Prey, em minutos desde o reset das 18:00 (0 a 1440). */
export interface PreyWindow {
  from: number;
  to: number;
}
export interface PreySchedule {
  /** "Lançada": a conta caça a Prey nos horários marcados (sem horário nenhum, o tempo todo). */
  armed: boolean;
  windows: PreyWindow[];
  /** Não fazer Top Catch enquanto a Prey estiver ativa (padrão: marcado). */
  noTopCatch: boolean;
  /** Não fazer Torre enquanto a Prey estiver ativa. */
  noTower: boolean;
  card: number | null;
  /** Ao concluir ou trocar a Prey, voltar ao perfil de estratégia. */
  back?: boolean;
  inWindow: boolean;
  /** Minutos desde o último reset (hora do servidor). */
  cycleMinute: number;
  /** Hora do servidor (ms) do último reset. */
  cycleStart: number;
}
export interface PreyData {
  schedule: PreySchedule;
  /** O valor de cada bônus em 1 a 5 estrelas (vem do motor, para a tela não repetir a tabela). */
  maps?: { id: string; label: string; level?: number }[];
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
  setAreas: (accId: string, card: number, areas: string[]) => call<Reply>("PUT", `${base(accId)}/prey/area`, { card, areas }),
  stop: (accId: string) => call<Reply>("DELETE", `${base(accId)}/prey/hunt`),
  saveSchedule: (accId: string, s: Pick<PreySchedule, "windows" | "noTopCatch" | "noTower" | "card" | "back">) => call<Reply>("PUT", `${base(accId)}/prey/schedule`, s),
  launch: (accId: string) => call<Reply>("POST", `${base(accId)}/prey/launch`),
  cancel: (accId: string) => call<Reply>("DELETE", `${base(accId)}/prey/launch`),
  resumeHunt: (accId: string) => call<{ ok: boolean }>("POST", `${base(accId)}/hunt-pause/resume`),
};
