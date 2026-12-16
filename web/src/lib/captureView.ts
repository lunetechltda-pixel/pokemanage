/** O contador de capturas do cartão: o critério (como o Auto-Coleção do jogo) e a cor da pokébola. */
export type CaptureRule = "alerts" | "all" | "p4" | "p5" | "top";
export type BallColor = "poke" | "great" | "ultra" | "master" | "shiny";

export interface CaptureChoice {
  rule: CaptureRule;
  ball: BallColor;
}

export const RULES: { id: CaptureRule; short: string; label: string }[] = [
  { id: "alerts", short: "Meus avisos", label: "Só o que marquei em Captura e avisos" },
  { id: "all", short: "Todos", label: "Todos os capturados" },
  { id: "p4", short: "P4+", label: "P4+ (4 ou mais IVs perfeitos)" },
  { id: "p5", short: "P5+", label: "P5+ (5 ou mais IVs perfeitos)" },
  { id: "top", short: "Nota máx.", label: "Nota máxima (selo dourado, N 8,5 ou mais)" },
];

/** `top` é a metade de cima da bola, `band` a faixa do meio (e os detalhes). */
export const BALLS: { id: BallColor; label: string; top: string; band: string }[] = [
  { id: "poke", label: "Vermelha (Poké)", top: "#e5493d", band: "#111111" },
  { id: "great", label: "Azul (Great)", top: "#2f6fd6", band: "#e5493d" },
  { id: "ultra", label: "Preta e amarela (Ultra)", top: "#26282b", band: "#f2c530" },
  { id: "master", label: "Roxa (Master)", top: "#7b3fb8", band: "#e58ad0" },
  { id: "shiny", label: "Dourada (Shiny)", top: "#e9b824", band: "#8a6410" },
];

/** O critério do contador é sempre o de Captura e avisos: escolhas antigas ("todos", "P4+"...) salvas no aparelho são ignoradas. */
export function readChoice(raw: { rule?: string; ball?: string } | undefined | null): CaptureChoice {
  const rule: CaptureRule = "alerts";
  const ball = BALLS.find((b) => b.id === raw?.ball)?.id ?? "poke";
  return { rule, ball };
}

export function captureCount(c: { session: number; p4?: number; p5?: number; top?: number; alert?: number } | null | undefined, rule: CaptureRule): number {
  if (!c) return 0;
  if (rule === "all") return c.session;
  return (rule === "alerts" ? c.alert : c[rule]) ?? 0;
}
