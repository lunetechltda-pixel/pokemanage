/** Quanto cada conta anuncia de um item: o "Guardar na mochila" vale POR CONTA, não pela soma de todas. */
import type { SaleRule } from "@/lib/sales";

export interface Holder {
  id: number;
  nick: string;
  stock: number;
  listed: number;
}

/** Para cada conta: o que sobra acima da reserva (é isso que o bot anuncia) e o total das contas. */
export function sellable(accounts: Holder[] | undefined, reserve: number) {
  const keep = Math.max(0, Math.floor(reserve) || 0);
  const rows = (accounts ?? []).map((a) => ({ ...a, sell: Math.max(0, a.stock - keep) }));
  return { rows, total: rows.reduce((n, r) => n + r.sell, 0) };
}

/** Uma regra sem o que não conta para "mudou?": a confirmação do alerta e o período de quem não usa porcentagem. */
const plain = (r: SaleRule) => [r.itemId, r.strategy, r.value, r.reserve, r.minPrice, r.moeda, r.strategy === "fixed" || r.strategy === "undercut" ? "" : (r.period ?? "")];
const signature = (rules: Iterable<SaleRule>) => JSON.stringify([...rules].map(plain).sort((a, b) => Number(a[0]) - Number(b[0])));

/** O perfil em tela tem mudanças que ainda não foram salvas? (o bot só enxerga o que foi salvo) */
export function draftChanged(
  saved: { name: string; rules: SaleRule[] } | undefined,
  draft: { name: string; rules: Record<number, SaleRule> },
): boolean {
  const rules = Object.values(draft.rules);
  if (!saved) return rules.length > 0;
  return saved.name !== draft.name || signature(saved.rules) !== signature(rules);
}
