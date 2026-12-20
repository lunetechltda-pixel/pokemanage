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
  /** "always": o dia inteiro, sem sorteio de hora. "window": no horário escolhido. */
  scheduleMode?: "always" | "window";
  /** A run para ao bater este tanto de capturas (0 = sem limite). */
  until?: number | null;
  rateUnit?: "min" | "h";
  /** Só caça espécie que rende pelo menos isto de abates na unidade escolhida. */
  rateMin?: number;
  /** Em vez da lista marcada, caça tudo o que ainda falta nas hunts que a conta alcança. */
  missing?: boolean;
}
export interface TopCatchRate {
  name: string;
  /** null = ainda sem amostra suficiente. */
  perMin: number | null;
  hunt: string | null;
}
/** Prioridade do andar de chefe: três blocos avaliados na ordem escolhida, cada um olhando a equipe por slot (1 a 5). */
export type BossBlock = "reviver" | "curar" | "aoe";
export const SLOTS = [1, 2, 3, 4, 5] as const;
export interface TowerBoss {
  /** Ligado: o chefe segue os blocos. Desligado: vale a lista "O que escolher em cada andar". */
  on: boolean;
  order: BossBlock[];
  /** Reviver: slots que podem receber, e a ordem em que recebem. */
  revive: { slots: number[]; order: number[] };
  /** Curar a equipe (+15% da vida máxima): só dispara com algum slot marcado vivo e com a vida em `pct`% ou menos. */
  heal: { slots: number[]; pct: number };
  /** AoE 3×3: slots marcados, ordem e quantos Pokémon podem receber o buff na subida. */
  aoe: { slots: number[]; order: number[]; limit: number };
}
export interface ActivityData {
  tower: { on: boolean; target: number; hour: number; minute: number; jitter: number; onShortage: Shortage; maxTokenPrice: number; choices: TowerChoices; smart: boolean; boss: TowerBoss };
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
  default: ActivityData;
  targets: number[];
  /** Opções de escolha da Torre que se pode marcar (as conhecidas e as que o jogo já ofereceu). */
  towerOptions: string[];
  bosses: { key: string; name: string; level: number }[];
}

/** As espécies capturáveis nas hunts das contas online (para marcar no Top Catch). */
export interface CapturableSpecies {
  id: number;
  name: string;
  level: number;
}
/** O Top Catch de uma conta: a configuração e o que está acontecendo. */
export type TopCatchCard = TopCatchCfg & {
  conflict: string | null;
  running: boolean;
  week?: { done: number; total: number };
  /** As espécies que ainda faltam na semana. */
  pending?: { id: number | null; name: string }[];
  log?: { ts: number; text: string }[];
};
export const topCatchApi = {
  species: () => call<{ species: CapturableSpecies[] }>("GET", "/api/top-catch/species"),
  rates: (accId: string) => call<{ rates?: TopCatchRate[] }>("GET", `/api/accounts/${numId(accId)}/top-catch`),
  card: (accId: string) => call<TopCatchCard>("GET", `/api/accounts/${numId(accId)}/top-catch`),
  patch: (accId: string, body: Partial<TopCatchCfg>) => call<TopCatchCard>("PUT", `/api/accounts/${numId(accId)}/top-catch`, body),
};

export const activitiesApi = {
  list: () => call<ActivityProfiles>("GET", "/api/activities/profiles"),
  create: (name: string, data: ActivityData) => call<{ ok: boolean; profile: ActivityProfile }>("POST", "/api/activities/profiles", { name, data }),
  update: (id: number, name: string, data: ActivityData) => call<{ ok: boolean; profile: ActivityProfile }>("PUT", `/api/activities/profiles/${id}`, { name, data }),
  remove: (id: number) => call<{ ok: boolean }>("DELETE", `/api/activities/profiles/${id}`),
  /** `profileId` 0 desliga as atividades da conta. */
  apply: (accId: string, profileId: number) => call<{ ok: boolean }>("POST", `/api/accounts/${numId(accId)}/activity-profile`, { profileId }),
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
