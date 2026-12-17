import type { CatalogItem, Currency, PeriodId, SaleRule } from "@/lib/sales";

/** Os períodos da média de mercado, na ordem em que aparecem. */
export const PERIODS: readonly { id: PeriodId; label: string }[] = [
  { id: "24h", label: "Últimas 24 horas" },
  { id: "3d", label: "Últimos 3 dias" },
  { id: "7d", label: "Últimos 7 dias (1 semana)" },
];
export const DEFAULT_PERIOD: PeriodId = "7d";

/** Média de venda do item no período; com poucas vendas, a média de 7 dias do jogo (como o motor faz). */
export function periodAverage(item: CatalogItem, moeda: Currency, period: PeriodId): number | null {
  return item.avgs?.[period]?.[moeda] ?? (moeda === "gold" ? item.gold : item.orb);
}

/** As abas da lista do Mercado & Vendas, separadas como no mercado do jogo. */
export const TABS = [
  { id: "dashboard", label: "Itens do Dashboard" },
  { id: "market", label: "Itens no Mercado" },
  { id: "stones", label: "Pedras de Evolução" },
  { id: "fragments", label: "Fragmentos" },
  { id: "tokens", label: "Boss Token" },
  { id: "other", label: "Outros itens" },
] as const;
export type TabId = (typeof TABS)[number]["id"];

/** O item aparece nesta aba? */
export const inTab = (item: { groups: readonly string[] }, tab: TabId): boolean => item.groups.includes(tab);

/** Filtros rápidos, dentro da aba aberta. */
export const FILTERS = [
  { id: "all", label: "Todos os itens" },
  { id: "listed", label: "Apenas itens listados / vendendo no mercado" },
  { id: "on", label: "Ativos neste perfil" },
  { id: "owned", label: "Só os que tenho" },
] as const;
export type FilterId = (typeof FILTERS)[number]["id"];

export function matchesFilter(item: Pick<CatalogItem, "id" | "stock" | "listed">, filter: FilterId, rules: Readonly<Record<number, unknown>>): boolean {
  if (filter === "all") return true;
  if (filter === "listed") return item.listed > 0;
  if (filter === "on") return item.id in rules;
  return item.stock > 0;
}

/* ------------------------------------------------------------ trava de prejuízo (mesma regra do motor) */
export const GUARD_RATIO = 0.7;
export const MAX_PERCENT = 1000;

/** O maior entre o menor anúncio e a média; anúncio muito acima da média é pedida, não preço. */
export function referencePrice(lowest: number | null, avg: number | null): number | null {
  if (!avg) return lowest || null;
  if (!lowest || lowest > avg * 1.5) return Math.round(avg);
  return Math.round(Math.max(lowest, avg));
}

export function marketOf(item: CatalogItem, moeda: Currency, rule?: SaleRule): { lowest: number | null; avg: number | null } {
  const lowest = moeda === "gold" ? item.minGold : item.minOrb;
  // Regra em %: a base é a média do período escolhido. As outras olham a média de 7 dias do jogo.
  const percent = rule && (rule.strategy === "market_pct" || rule.strategy === "avg_pct");
  return { lowest, avg: percent ? periodAverage(item, moeda, rule.period ?? DEFAULT_PERIOD) : moeda === "gold" ? item.gold : item.orb };
}

/** Preço por unidade que a regra anunciaria agora, ou null quando não dá para saber. */
export function plannedPrice(rule: SaleRule, item: CatalogItem): number | null {
  const { lowest, avg } = marketOf(item, rule.moeda, rule);
  if (rule.strategy === "fixed") return rule.value;
  if (rule.strategy === "undercut") return lowest ? lowest - rule.value : null;
  return avg ? Math.round((avg * rule.value) / 100) : null;       // o menor anúncio nunca entra: pode ser uma isca
}

/** Venda que precisa de confirmação (abaixo de 70% do mercado, ou preço fixo sem mercado para conferir); null se está tudo bem. */
export function lossOf(rule: SaleRule, item: CatalogItem): { price: number; ref: number | null } | null {
  const price = plannedPrice(rule, item);
  if (price == null || price < 1 || price < rule.minPrice) return null; // o motor nem anuncia
  const { lowest, avg } = marketOf(item, rule.moeda, rule);
  const ref = referencePrice(lowest, avg);
  if (ref != null && price >= ref * GUARD_RATIO) return null;
  if (ref == null && rule.strategy !== "fixed") return null;
  const ok = rule.confirmed;
  if (ok) {
    if (rule.strategy === "fixed") {
      if (price >= ok.price && (ref == null || (ok.ref != null && ref <= ok.ref * 1.15))) return null;
    } else if (ok.ref != null && ref != null && price / ref >= ok.price / ok.ref - 0.01) return null;
  }
  return { price, ref };
}

/* ------------------------------------------------------------ porcentagem: barra 0–100 + "+%" */
export function percentParts(value: number): { base: number; extra: number } {
  return { base: Math.min(100, value), extra: Math.max(0, value - 100) };
}

export function joinPercent(base: number, extra: number): number {
  return Math.min(MAX_PERCENT, Math.max(1, Math.round(base) + Math.max(0, Math.round(extra))));
}

/* ------------------------------------------------------------ edição em massa */
/** "Marcar / Desmarcar todos" da lista aberta: se todos já estão marcados, tira só esses; senão marca todos. */
export function toggleAll(selected: ReadonlySet<number>, visible: readonly number[]): Set<number> {
  const next = new Set(selected);
  const all = visible.length > 0 && visible.every((id) => next.has(id));
  for (const id of visible) {
    if (all) next.delete(id);
    else next.add(id);
  }
  return next;
}

export type BulkKind = "percent" | "fixed";
export interface BulkSettings {
  moeda: Currency;
  kind: BulkKind;
  /** % do mercado (barra + "+%") ou preço por unidade (para "Preço fixo"; 0 = a média de cada item). */
  value: number;
  reserve: number;
  /** Período da média, para a porcentagem (o preço fixo não usa). */
  period?: PeriodId;
}

/** Aplica a moeda, a regra de preço e o "guardar" a todos os itens marcados (ligando-os). Não altera o original. */
export function applyBulk(rules: Readonly<Record<number, SaleRule>>, items: readonly CatalogItem[], selected: ReadonlySet<number>, s: BulkSettings): Record<number, SaleRule> {
  const out: Record<number, SaleRule> = { ...rules };
  for (const item of items) {
    if (!selected.has(item.id)) continue;
    const prev = rules[item.id];
    const avg = s.moeda === "gold" ? item.gold : item.orb;
    const price =
      s.kind === "percent"
          ? { strategy: "market_pct" as const, value: Math.max(1, Math.min(MAX_PERCENT, Math.round(s.value) || 100)), period: s.period ?? DEFAULT_PERIOD }
          : { strategy: "fixed" as const, value: Math.max(1, Math.round(s.value > 0 ? s.value : (avg ?? 1))) };
    out[item.id] = { itemId: item.id, minPrice: prev?.minPrice ?? 0, ...price, reserve: Math.max(0, Math.round(s.reserve)), moeda: s.moeda };
  }
  return out;
}
