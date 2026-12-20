/** Onde cada card do Dashboard fica: a ordem e quais começam uma linha nova. Sem React, para poder ser testado. */
export interface Layout {
  order: string[];
  /** Contas cujo card começa uma linha nova. */
  breaks: string[];
}

const strings = (v: unknown): string[] => (Array.isArray(v) ? [...new Set(v.filter((x): x is string => typeof x === "string"))] : []);

export const cleanLayout = (v: unknown): Layout => {
  const o = (v ?? {}) as Partial<Record<keyof Layout, unknown>>;
  return { order: strings(o.order), breaks: strings(o.breaks) };
};

export const effectiveOrder = (saved: string[], ids: string[]): string[] => [...saved.filter((i) => ids.includes(i)), ...ids.filter((i) => !saved.includes(i))];

/** Troca dois cards de lugar. A quebra de linha é do lugar, não da conta: o desenho das linhas não muda. */
export function swapCards(layout: Layout, ids: string[], a: string, b: string): Layout | null {
  const order = effectiveOrder(layout.order, ids);
  const i = order.indexOf(a);
  const j = order.indexOf(b);
  if (i < 0 || j < 0 || i === j) return null;
  [order[i], order[j]] = [order[j]!, order[i]!];
  return { order, breaks: layout.breaks.map((x) => (x === a ? b : x === b ? a : x)) };
}

export const toggleBreak = (layout: Layout, id: string): Layout => ({
  order: layout.order,
  breaks: layout.breaks.includes(id) ? layout.breaks.filter((x) => x !== id) : [...layout.breaks, id],
});
