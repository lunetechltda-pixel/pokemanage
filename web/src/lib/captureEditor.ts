/** Regras do editor de captura e avisos (a nota digitada, a lista de espécies, o resumo). */
export interface AlertConfig {
  on: boolean;
  species: string[];
  p4: boolean;
  shiny: boolean;
  minGrade: number | null;
}

export type Grade = { ok: true; value: number | null } | { ok: false };

/** A nota digitada: vírgula ou ponto, de 0 a 10; vazia = sem filtro de nota. */
export function parseGrade(text: string): Grade {
  const t = text.trim();
  if (t === "") return { ok: true, value: null };
  if (!/^\d+([.,]\d+)?$/.test(t)) return { ok: false };
  const value = Number(t.replace(",", "."));
  return Number.isFinite(value) && value >= 0 && value <= 10 ? { ok: true, value } : { ok: false };
}

/** A nota como se escreve no Brasil: 3,8. */
export function gradeText(value: number | null): string {
  return value == null ? "" : String(value).replace(".", ",");
}

const same = (a: string, b: string) => a.trim().toLocaleLowerCase("pt-BR") === b.trim().toLocaleLowerCase("pt-BR");

export function addSpecies(list: readonly string[], name: string): string[] {
  const n = name.trim();
  return !n || list.some((s) => same(s, n)) ? [...list] : [...list, n];
}

export function removeSpecies(list: readonly string[], name: string): string[] {
  return list.filter((s) => !same(s, name));
}

/** Nomes que combinam com o que foi digitado (os que começam igual primeiro), sem os já escolhidos. */
export function searchSpecies(all: readonly string[], query: string, chosen: readonly string[], limit = 8): string[] {
  const q = query.trim().toLocaleLowerCase("pt-BR");
  if (!q) return [];
  const free = all.filter((n) => !chosen.some((c) => same(c, n)));
  const starts = free.filter((n) => n.toLocaleLowerCase("pt-BR").startsWith(q));
  const inside = free.filter((n) => !starts.includes(n) && n.toLocaleLowerCase("pt-BR").includes(q));
  return [...starts, ...inside].slice(0, limit);
}

export function alertSummary(c: AlertConfig): string {
  if (!c.on) return "Aviso desligado.";
  const parts: string[] = [];
  if (c.shiny) parts.push("Shiny");
  if (c.p4) parts.push("P4+");
  if (c.minGrade != null) parts.push(`nota ${gradeText(c.minGrade)} ou mais`);
  if (c.species.length) parts.push(`${c.species.length} ${c.species.length === 1 ? "espécie" : "espécies"} da lista`);
  return parts.length ? `Avisa quando capturar: ${parts.join(", ")}.` : "Ligado, mas sem nenhum critério marcado.";
}
