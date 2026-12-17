import { useCallback, useEffect, useState } from "react";
import { numId } from "./actions";
import { call } from "./admin";
import { everyWhileVisible } from "./visible";

export type Currency = "gold" | "orb";
/** Janela da média de mercado usada nas regras em %. */
export type PeriodId = "24h" | "3d" | "7d";
export interface SaleRule {
  itemId: number;
  /** market_pct = % do mercado agora; fixed = preço digitado. */
  strategy: "market_pct" | "fixed" | "undercut" | "avg_pct";
  value: number;
  reserve: number;
  minPrice: number;
  moeda: Currency;
  /** Só nas regras em %: de quanto tempo é a média de vendas que serve de base. Sem ele, vale 7 dias. */
  period?: PeriodId;
  /** Venda abaixo de 70% do mercado que a pessoa confirmou (preço e mercado daquele momento). */
  confirmed?: { price: number; ref: number | null };
}
export interface SaleProfile {
  id: number;
  name: string;
  rules: SaleRule[];
  /** A chave geral do perfil: desligada, nada é vendido (as regras ficam). */
  enabled?: boolean;
}
export interface SaleProfiles {
  profiles: SaleProfile[];
  active: Record<string, number>;
  /** Contas vendendo com regras gravadas antes dos perfis de venda. */
  custom: string[];
}
export interface CatalogItem {
  id: number;
  name: string;
  icon: string | null;
  /** Soma do que está guardado nas contas. */
  stock: number;
  category: string;
  /** Abas da lista em que o item aparece (um item pode estar em mais de uma). */
  groups: ("dashboard" | "market" | "stones" | "fragments" | "tokens" | "other")[];
  /** Média de venda dos últimos 7 dias. */
  gold: number | null;
  orb: number | null;
  /** Menor anúncio agora. */
  minGold: number | null;
  minOrb: number | null;
  /** Unidades que as minhas contas estão vendendo agora. */
  listed: number;
  /** O que cada conta tem na mochila e anunciado (a reserva da regra vale por conta, não pela soma). */
  accounts?: { id: number; nick: string; stock: number; listed: number }[];
  /** Média real de venda por período, sem as vendas fora do padrão; null com poucas vendas. */
  avgs?: Record<PeriodId, { gold: number | null; orb: number | null }>;
}
export interface Catalog {
  categories: { id: string; label: string }[];
  items: CatalogItem[];
  pricesOk: boolean;
}

/** Venda que o motor segurou por estar abaixo de 70% do mercado. */
export interface SellAlert {
  itemId: number;
  name: string;
  price: number;
  market: number | null;
  moeda: Currency;
  qty: number;
}

export const salesApi = {
  confirm: (accId: string, a: Pick<SellAlert, "itemId" | "price" | "moeda"> & { ref: number | null }) =>
    call<{ ok: boolean }>("POST", `/api/accounts/${numId(accId)}/market-sell/confirm`, { itemId: a.itemId, price: a.price, ref: a.ref, moeda: a.moeda }),
  catalog: () => call<Catalog>("GET", "/api/sales/catalog"),
  list: () => call<SaleProfiles>("GET", "/api/sales/profiles"),
  create: (name: string, rules: SaleRule[]) => call<{ ok: boolean; profile: SaleProfile }>("POST", "/api/sales/profiles", { name, rules }),
  update: (id: number, name: string, rules: SaleRule[]) => call<{ ok: boolean; profile: SaleProfile }>("PUT", `/api/sales/profiles/${id}`, { name, rules }),
  setEnabled: (id: number, on: boolean) => call<{ ok: boolean; profile: SaleProfile }>("POST", `/api/sales/profiles/${id}/enabled`, { on }),
  remove: (id: number) => call<{ ok: boolean }>("DELETE", `/api/sales/profiles/${id}`),
  /** `profileId` 0 desliga a venda automática da conta. */
  apply: (accId: string, profileId: number) => call<{ ok: boolean }>("POST", `/api/accounts/${numId(accId)}/sale-profile`, { profileId }),
};

export function useSaleProfiles() {
  const [data, setData] = useState<SaleProfiles | null>(null);
  const reload = useCallback(() => salesApi.list().then(setData).catch(() => undefined), []);
  useEffect(() => {
    void reload();
    return everyWhileVisible(() => void reload(), 5000);
  }, [reload]);
  return { data, reload };
}
