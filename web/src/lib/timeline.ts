/**
 * Contas de tempo da linha do tempo de 24 h (Torre, Top Catch e Prey).
 * Tudo em minutos. Uma "faixa" (Span) começa em `start` (minutos desde o início do eixo) e dura `len`; ela pode passar do
 * fim do eixo e volta ao começo (o dia é um círculo). O eixo da Torre e do Top Catch começa à meia-noite; o da Prey, às 18:00.
 */
export const DAY = 1440;
export const STEP = 5;
/** Quanto a Torre segura a conta por andar, em minutos (estimativa; o mesmo número do servidor, tower_raid.py). */
export const TOWER_MIN_PER_FLOOR = 1.5;
export const TOWER_JITTER_MAX = 20;

export interface Span {
  start: number;
  len: number;
}

export const mod = (n: number, m = DAY) => ((n % m) + m) % m;
export const snap = (n: number, step = STEP) => Math.round(n / step) * step;
export const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, n));

const pad = (n: number) => String(n).padStart(2, "0");
/** 90 → "01:30" (passa de 24 h e volta). */
export const hhmm = (minutes: number) => `${pad(Math.floor(mod(minutes) / 60))}:${pad(mod(minutes) % 60)}`;
/** "01:30" → 90, ou null se o texto não for um horário. */
export function parseHhmm(text: string): number | null {
  const m = /^([01]?\d|2[0-3]):([0-5]\d)$/.exec(text ?? "");
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}
/** 62 → "1h02"; 45 → "45 min". */
export const lengthText = (minutes: number) => (minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)}h${pad(minutes % 60)}`);

export const towerMinutes = (target: number) => Math.max(10, Math.round(target * TOWER_MIN_PER_FLOOR));

/** Os pedaços de uma faixa dentro do eixo [0, 24 h]: uma faixa que passa do fim volta ao começo. */
export function pieces(span: Span): [number, number][] {
  const len = clamp(span.len, 0, DAY);
  const start = mod(span.start);
  if (start + len <= DAY) return [[start, start + len]];
  return [[start, DAY], [0, start + len - DAY]];
}

/** As partes em comum entre duas faixas (cada uma pode ter voltado ao começo do eixo). */
export function overlapPieces(a: Span, b: Span): [number, number][] {
  const out: [number, number][] = [];
  for (const [a0, a1] of pieces(a)) {
    for (const [b0, b1] of pieces(b)) {
      const lo = Math.max(a0, b0);
      const hi = Math.min(a1, b1);
      if (hi > lo) out.push([lo, hi]);
    }
  }
  return out;
}

export const overlaps = (a: Span, b: Span) => overlapPieces(a, b).length > 0;

// ---------------------------------------------------------------- Torre e Top Catch
export interface TowerTime {
  hour: number;
  minute: number;
  jitter: number;
  target: number;
}
export interface TopCatchTime {
  start: string;
  end: string;
  durMax: number;
}

/** O que a Torre ocupa: a janela em que ela pode começar (horário + atraso) mais a subida estimada. */
export function towerSpan(t: TowerTime): Span {
  return { start: mod(t.hour * 60 + t.minute), len: t.jitter + towerMinutes(t.target) };
}
/** A janela em que a Torre pode começar (a parte forte da barra). */
export const towerWindow = (t: TowerTime): Span => ({ start: mod(t.hour * 60 + t.minute), len: t.jitter });

/** A janela em que o Top Catch pode começar (de `start` a `end`, passando da meia-noite se preciso). */
export function topCatchWindow(c: TopCatchTime): Span {
  const a = parseHhmm(c.start) ?? 0;
  const b = parseHhmm(c.end) ?? a;
  return { start: a, len: mod(b - a) };
}
/** O que o Top Catch ocupa: a janela mais a maior run. */
export function topCatchSpan(c: TopCatchTime): Span {
  const w = topCatchWindow(c);
  return { start: w.start, len: w.len + c.durMax };
}

/** Arrasta a janela da Torre: o horário vai para `start`, e o atraso aleatório para `len` (de 0 a 20 min). */
export function towerFromWindow(start: number, len: number): { hour: number; minute: number; jitter: number } {
  const s = mod(start);
  return { hour: Math.floor(s / 60), minute: s % 60, jitter: clamp(Math.round(len), 0, TOWER_JITTER_MAX) };
}
export function topCatchFromWindow(start: number, len: number): { start: string; end: string } {
  return { start: hhmm(start), end: hhmm(start + clamp(Math.round(len), 0, DAY - 1)) };
}

// ---------------------------------------------------------------- Prey (ciclo de 18:00 a 18:00)
export const PREY_ORIGIN = 18 * 60;
/** Minuto do relógio → posição no eixo do ciclo da Prey (18:00 = 0). */
export const toPreyAxis = (clock: number) => mod(clock - PREY_ORIGIN);
export const fromPreyAxis = (axis: number) => mod(axis + PREY_ORIGIN);

// ---------------------------------------------------------------- arrastar
export type Drag = "move" | "start" | "end";

/**
 * A faixa depois de um arrasto de `delta` minutos. `move` leva a faixa inteira; `start` e `end` mexem num dos lados da
 * janela. Fica sempre dentro do eixo (sem dar a volta) e o tamanho da janela respeita `[minLen, maxLen]`.
 */
export function drag(mode: Drag, from: Span, delta: number, opts: { minLen?: number; maxLen?: number } = {}): Span {
  const minLen = opts.minLen ?? STEP;
  const maxLen = opts.maxLen ?? DAY;
  const d = snap(delta);
  if (mode === "move") {
    return { start: clamp(snap(from.start + d), 0, Math.max(0, DAY - from.len)), len: from.len };
  }
  if (mode === "end") {
    const len = clamp(snap(from.len + d), minLen, Math.min(maxLen, DAY - from.start));
    return { start: from.start, len };
  }
  const end = from.start + from.len;
  const start = clamp(snap(from.start + d), Math.max(0, end - maxLen), Math.max(0, end - minLen));
  return { start, len: end - start };
}
