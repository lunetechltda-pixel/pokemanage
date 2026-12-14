import { numId } from "./actions";
import { call } from "./admin";

export interface RouteStepIn {
  level: number;
  slug: string;
}
export interface RouteStepOut extends RouteStepIn {
  id: number;
  done: boolean;
}
/** Resumo da rota que o servidor também manda junto com cada conta (`AccountSnapshot.route`). */
export interface RouteStatus {
  enabled: boolean;
  /** Próximo degrau; `remaining` é null enquanto o Pokémon ativo ainda não é conhecido. */
  next: { level: number; slug: string; remaining: number | null } | null;
  /** Motivo (pt-BR) de a rota estar esperando, por exemplo a hunt exigir mais nível da conta. */
  blocked: string | null;
}
export interface RouteData {
  enabled: boolean;
  returnToHunt: boolean;
  steps: RouteStepOut[];
  status: RouteStatus;
  pokemonLevel: number | null;
}
export interface AutomationPatch {
  autoPotion?: boolean;
  /** Fração de 0,05 a 0,95: 0,4 = usar poção com HP ≤ 40%. */
  hpLimiar?: number;
  autoRevive?: boolean;
  autoBallAteCapturar?: boolean;
  autoBallSemParar?: boolean;
  autoVoltarHunt?: boolean;
  /** 205 = Revive, 206 = Max Revive. */
  reviveIds?: number[];
}

export const routeApi = {
  get: (accId: string) => call<RouteData>("GET", `/api/accounts/${numId(accId)}/route`),
  save: (accId: string, enabled: boolean, steps: RouteStepIn[]) =>
    call<{ ok: boolean }>("PUT", `/api/accounts/${numId(accId)}/route`, { enabled, steps }),
  copy: (accId: string, targets: string[]) =>
    call<{ ok: boolean; copied: number }>("POST", `/api/accounts/${numId(accId)}/route/copy`, { targets: targets.map(numId) }),
  setAutomation: (accId: string, patch: AutomationPatch) =>
    call<{ ok: boolean; sent: string[] }>("POST", `/api/accounts/${numId(accId)}/automation`, patch),
  setAutoSell: (accId: string, on: boolean) =>
    call<{ ok: boolean }>("POST", `/api/accounts/${numId(accId)}/auto-sell`, { on }),
  setReturnToHunt: (accId: string, on: boolean) =>
    call<{ ok: boolean; on: boolean }>("PUT", `/api/accounts/${numId(accId)}/return-to-hunt`, { on }),
};

/** Mesma regra do servidor: níveis inteiros, de 1 para cima e estritamente crescentes. Devolve a mensagem de erro ou null. */
export function validateSteps(steps: RouteStepIn[]): string | null {
  let last = 0;
  for (const s of steps) {
    if (!Number.isInteger(s.level) || s.level < 1) return "Cada degrau precisa de um nível inteiro, 1 ou mais.";
    if (s.level <= last) return "Os níveis precisam ser crescentes (sem repetir).";
    if (!s.slug) return "Escolha a hunt de cada degrau.";
    last = s.level;
  }
  return null;
}
