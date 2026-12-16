/** Contas da arbitragem: a mesma lógica do bot (arbitrage.py), para o painel mostrar o lucro antes de salvar. */
export type PeriodId = "24h" | "3d" | "7d";

export const PERIOD_OPTIONS: readonly { id: PeriodId; label: string }[] = [
  { id: "24h", label: "Últimas 24 horas" },
  { id: "3d", label: "Últimos 3 dias" },
  { id: "7d", label: "Últimos 7 dias (1 semana)" },
];

export interface Profit {
  /** Taxa da loja sobre a venda, em ouro, por unidade. */
  fee: number;
  /** Lucro líquido por unidade (pode ser negativo). */
  net: number;
  /** Lucro líquido sobre o custo, em %. */
  pct: number;
  /** Só é lucro quando sobra mais que zero depois da taxa. */
  ok: boolean;
}

/** Lucro por unidade ao comprar por `buy` e vender por `sell`, depois da taxa (%) da loja sobre a venda. */
export function netProfit(buy: number, sell: number, feePct: number): Profit {
  const fee = Math.floor((sell * feePct) / 100 + 0.5);
  const net = Math.trunc(sell) - fee - Math.trunc(buy);
  const pct = buy ? Math.round((net / buy) * 1000) / 10 : 0;
  return { fee, net, pct: pct === 0 ? 0 : pct, ok: net > 0 };
}

/** O menor preço de venda que ainda dá lucro depois da taxa. */
export function minSellFor(buy: number, feePct: number): number {
  let sell = Math.max(1, Math.floor(buy / (1 - Math.min(feePct, 99) / 100)));
  while (!netProfit(buy, sell, feePct).ok) sell += 1;
  while (sell > 1 && netProfit(buy, sell - 1, feePct).ok) sell -= 1;
  return sell;
}

const n = (v: number) => Math.abs(v).toLocaleString("pt-BR");
const p = (v: number) => Math.abs(v).toLocaleString("pt-BR", { maximumFractionDigits: 1 });

/** A frase em destaque da calculadora. */
export function profitText(profit: Profit, feePct: number): string {
  if (profit.ok) return `Lucro líquido: +${n(profit.net)} Gold (+${p(profit.pct)}%) já descontando a taxa de ${p(feePct)}% da loja`;
  if (profit.net === 0) return `Sem lucro: a taxa de ${p(feePct)}% da loja consome toda a margem`;
  return `Prejuízo: −${n(profit.net)} Gold (−${p(profit.pct)}%) por unidade depois da taxa de ${p(feePct)}% da loja`;
}
