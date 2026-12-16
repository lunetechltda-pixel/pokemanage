import { useCallback, useEffect, useState } from "react";
import { numId } from "./actions";
import { call } from "./admin";
import { everyWhileVisible } from "./visible";

export interface Profile {
  id: number;
  name: string;
  summary: string;
}
export interface ProfilesData {
  profiles: Profile[];
  /** Último perfil aplicado em cada conta ("acc1" → id do perfil). */
  active: Record<string, number>;
  /** Contas com o Perfil de Hunt em "Nenhum". */
  off?: string[];
  max: number;
}
export interface ApplyResult {
  ok: boolean;
  /** A conta reinicia (as compras só são lidas ao conectar); o resto chega quando ela volta. */
  restart: boolean;
  warnings: string[];
}

export type HuntChoice = "xp" | "gold" | "kills" | "outland" | "species" | "drop" | "pokedex" | "bestiary" | "keep";
export type Protect = "off" | "revive" | "center";
/** Como jogar a bola: o bot ao matar (qualquer conta) ou um dos dois modos do jogo (só com VIP). */
export type BallMode = "bot" | "until" | "nonstop";
export interface Stock {
  buy: boolean;
  min: number;
  max: number;
}
export interface ProfileForm {
  potion: Stock & { use: boolean; id: number | null; hp: number };
  revive: Stock & { use: boolean; protect: Protect };
  /** `buy` liga e desliga a compra automática; `mode` é como a bola é jogada. */
  ball: Stock & { id: number | null; mode: BallMode };
  keepPlaying: boolean;
  /** `bestiaryMin`/`bestiaryMax`: a meta de abates de cada espécie é sorteada nessa faixa. `regions`: territórios
   *  que o modo considera (vazio = todos). */
  hunt: { mode: HuntChoice; species: string; drop: string; maxDeaths: number; bestiaryMin: number; bestiaryMax: number; regions: string[] };
}
export interface EditorOptions {
  species: string[];
  drops: string[];
  potions: { id: number; name: string; icon?: string | null }[];
  balls: { id: number; name: string; icon?: string | null }[];
  revives: { id: number; name: string; icon?: string | null }[];
  regions: { id: string; label: string }[];
  defaults: ProfileForm;
}

export const profilesApi = {
  list: () => call<ProfilesData>("GET", "/api/profiles"),
  options: () => call<EditorOptions>("GET", "/api/profiles/options"),
  read: (id: number) => call<Profile & { form: ProfileForm }>("GET", `/api/profiles/${id}`),
  create: (name: string, fromAccount: string) =>
    call<{ ok: boolean; profile: Profile }>("POST", "/api/profiles", { name, fromAccount: numId(fromAccount) }),
  createFromForm: (name: string, form: ProfileForm) => call<{ ok: boolean; profile: Profile }>("POST", "/api/profiles", { name, form }),
  update: (id: number, name: string, form: ProfileForm) => call<{ ok: boolean; profile: Profile }>("PUT", `/api/profiles/${id}`, { name, form }),
  rename: (id: number, name: string) => call<{ ok: boolean }>("PATCH", `/api/profiles/${id}`, { name }),
  remove: (id: number) => call<{ ok: boolean }>("DELETE", `/api/profiles/${id}`),
  apply: (accId: string, profileId: number) => call<ApplyResult>("POST", `/api/accounts/${numId(accId)}/profile`, { profileId }),
};

/** Lista de perfis, atualizada de tempos em tempos; `reload` força a leitura. */
export function useProfiles() {
  const [data, setData] = useState<ProfilesData | null>(null);
  const reload = useCallback(() => profilesApi.list().then(setData).catch(() => undefined), []);
  useEffect(() => {
    void reload();
    return everyWhileVisible(() => void reload(), 5000);
  }, [reload]);
  return { data, reload };
}
