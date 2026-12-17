import { useCallback, useEffect, useState } from "react";
import { numId } from "./actions";
import { call } from "./admin";
import type { Shortage } from "./towerRaid";
import { everyWhileVisible } from "./visible";

/** O que o bot pode escolher ao limpar um andar com escolha: chefe = andar de dezena, comum = os demais. */
export interface TowerChoices {
  chefe: string[];
  comum: string[];
}
/** Top Catch: uma run por dia, com hora, duração e capturas sorteadas dentro dos limites escolhidos. */
export interface TopCatchCfg {
  on: boolean;
  /** As espécies da semana, na ordem em que a run as caça. */
  species: string[];
  start: string;
  end: string;
  durMin: number;
  durMax: number;
  capMin: number;
  capMax: number;
  /** Mortes sem nenhuma captura para passar à próxima espécie. */
  maxDeaths: number;
}
export interface ActivityData {
  tower: { on: boolean; target: number; hour: number; minute: number; jitter: number; onShortage: Shortage; maxTokenPrice: number; choices: TowerChoices; smart: boolean };
  topCatch: TopCatchCfg;
  raid: { on: boolean; keepToken: boolean };
  boss: { on: boolean; key: string; perDay: number; keepTokens: number; buyRevive: boolean };
  pass: { on: boolean };
  pvp: { on: boolean };
}
export interface ActivityProfile {
  id: number;
  name: string;
  summary: string;
  data: ActivityData;
}
export interface ActivityProfiles {
  profiles: ActivityProfile[];
  active: Record<string, number>;
  /** Contas com Torre, Raid ou PvP ligados antes de existirem os perfis de atividades. */
  custom: string[];
  /** Horário da Torre trocado só naquela conta. */
  times: Record<string, { hour: number; minute: number }>;
  default: ActivityData;
  targets: number[];
  /** Opções de escolha da Torre que se pode marcar (as conhecidas e as que o jogo já ofereceu). */
  towerOptions: string[];
  bosses: { key: string; name: string; level: number }[];
}

export const activitiesApi = {
  list: () => call<ActivityProfiles>("GET", "/api/activities/profiles"),
  create: (name: string, data: ActivityData) => call<{ ok: boolean; profile: ActivityProfile }>("POST", "/api/activities/profiles", { name, data }),
  update: (id: number, name: string, data: ActivityData) => call<{ ok: boolean; profile: ActivityProfile }>("PUT", `/api/activities/profiles/${id}`, { name, data }),
  remove: (id: number) => call<{ ok: boolean }>("DELETE", `/api/activities/profiles/${id}`),
  /** `profileId` 0 desliga as atividades da conta. */
  apply: (accId: string, profileId: number) => call<{ ok: boolean }>("POST", `/api/accounts/${numId(accId)}/activity-profile`, { profileId }),
  /** `hour` null volta ao horário do perfil. */
  setTime: (accId: string, hour: number | null, minute: number | null) => call<{ ok: boolean }>("PUT", `/api/accounts/${numId(accId)}/tower-time`, { hour, minute }),
};

export function useActivityProfiles() {
  const [data, setData] = useState<ActivityProfiles | null>(null);
  const reload = useCallback(() => activitiesApi.list().then(setData).catch(() => undefined), []);
  useEffect(() => {
    void reload();
    return everyWhileVisible(() => void reload(), 5000);
  }, [reload]);
  return { data, reload };
}
