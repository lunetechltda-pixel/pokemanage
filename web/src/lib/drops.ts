import type { Creature, Drop, Hunt } from "@/lib/actions";

type Creatures = Record<string, Creature> | null;

/** "0,5%", "0,0004%": só as casas que fazem diferença. */
export const fmtChance = (p: number) => `${p.toLocaleString("pt-BR", { maximumSignificantDigits: 3 })}%`;

const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();

/** Chance do drop numa área: na Outland, os raros são multiplicados pelo nível de Outland da conta. */
export const chanceIn = (d: Drop, h: Hunt, outlandMult: number) => (d.r && h.area === "outland" ? d.p * outlandMult : d.p);

/** Todos os itens que caem em alguma área, para o campo de busca sugerir (raros primeiro). */
export function allDrops(hunts: Hunt[], creatures: Creatures): Drop[] {
  const found = new Map<string, Drop>();
  for (const h of hunts) {
    for (const d of h.drops ?? []) found.set(d.n, { ...d, r: true });
    for (const e of h.especies) for (const d of creatures?.[String(e.pokeId)]?.l ?? []) found.set(d.n, d);
  }
  return [...found.values()].sort((a, b) => Number(!!b.r) - Number(!!a.r) || a.n.localeCompare(b.n, "pt-BR"));
}

export interface DropHit {
  drop: Drop;
  chance: number;
  /** Quem dropa. Vazio = o item é da área, não de um Pokémon. */
  species: string[];
}

/** O que a área dropa e bate com a busca, e quantas vezes por abate isso deve acontecer (para ordenar). */
export function dropHits(h: Hunt, creatures: Creatures, query: string, outlandMult: number): { hits: DropHit[]; perKill: number } {
  const q = plain(query);
  const hits = new Map<string, DropHit>();
  let weighted = 0;
  let weights = 0;
  for (const e of h.especies) {
    const weight = e.pontos || 1;
    weights += weight;
    for (const d of creatures?.[String(e.pokeId)]?.l ?? []) {
      if (!plain(d.n).includes(q)) continue;
      const chance = chanceIn(d, h, outlandMult);
      weighted += weight * chance;
      const hit = hits.get(d.n) ?? { drop: d, chance, species: [] };
      hit.chance = Math.max(hit.chance, chance);
      if (!hit.species.includes(e.nome)) hit.species.push(e.nome);
      hits.set(d.n, hit);
    }
  }
  let perKill = weights ? weighted / weights : 0;
  for (const d of h.drops ?? []) {
    if (!plain(d.n).includes(q)) continue;
    hits.set(d.n, { drop: d, chance: d.p, species: [] });
    perKill += d.p;
  }
  return { hits: [...hits.values()].sort((a, b) => b.chance - a.chance), perKill };
}
