import type { PreyBonus, PreyCard, PreyCategory, PreyData } from "@/lib/prey";

/** O valor de cada bônus em 1 a 5 estrelas, igual ao do jogo (o motor manda a dele; esta é a reserva). */
export const DEFAULT_BONUS_TABLE: Record<PreyBonus, number[]> = {
  dano: [10, 20, 30, 40, 50],
  defesa: [10, 20, 30, 40, 50],
  captura: [2, 4, 6, 8, 10],
  spawn: [1, 2, 3, 4, 5],
};
const BONUS_NAME: Record<PreyBonus, { name: string; sign: string; unit: string }> = {
  dano: { name: "Dano", sign: "+", unit: "%" },
  defesa: { name: "Defensivo", sign: "−", unit: "%" },
  captura: { name: "Capture Boost", sign: "+", unit: "%" },
  spawn: { name: "Spawn", sign: "+", unit: "" },
};
export const BONUS_ORDER: PreyBonus[] = ["dano", "defesa", "captura", "spawn"];

/** Os quatro quadrados de bônus da cartela; o texto mostra o valor nas estrelas dela (ou em 1 estrela, sem rolagem). */
export function bonusSquares(table: PreyData["bonusTable"], stars: number | null, chosen: PreyBonus | null) {
  const t = table ?? DEFAULT_BONUS_TABLE;
  const at = Math.min(5, Math.max(1, stars ?? 1)) - 1;
  return BONUS_ORDER.map((id) => {
    const b = BONUS_NAME[id];
    return { id, name: b.name, value: `${b.sign}${t[id]?.[at] ?? DEFAULT_BONUS_TABLE[id][at]}${b.unit}`, selected: id === chosen };
  });
}

/** "Hoenn + Sinnoh": as regiões da cartela, ou um aviso quando a lista ainda não veio. */
export const regionText = (regions?: string[] | null) => (regions && regions.length ? regions.join(" + ") : "Região ainda sem sorteio");

/** O selo da cartela: bloqueada, sem rolagem, caçando, incompleta (falta escolher o Pokémon) ou ativa. */
export function cartelaBadge(card: PreyCard | null, data: PreyData, index: number): string {
  if (index >= data.unlocked) return "BLOQUEADA";
  if (!card?.bonus) return "SEM ROLAGEM";
  if (data.hunting.on && data.hunting.card === index) return "CAÇANDO";
  return card.pk == null ? "INCOMPLETA" : "ATIVA";
}

/** As três trocas pagas de uma cartela (a primeira rolagem, de graça, é à parte). */
export const REROLLS: { id: Exclude<PreyCategory, "tudo">; label: string }[] = [
  { id: "pokemon", label: "Trocar os Pokémon" },
  { id: "bonus", label: "Trocar o bônus" },
  { id: "estrelas", label: "Trocar as estrelas" },
];

const DAY_MS = 86_400_000;

/** Quanto do dia da Prey ainda resta, de 0 a 1 (as cartelas trocam à meia-noite do jogo). */
export function dayLeft(resetsAt: number, now: number): number {
  return Math.min(1, Math.max(0, (resetsAt - now) / DAY_MS));
}

/** O reroll de UMA cartela: o custo é dela e só vale se o ouro da conta cobre. */
export function rerollChoices(card: PreyCard, gold: number) {
  return REROLLS.map((r) => ({ ...r, cost: card.rollCost[r.id], affordable: gold >= card.rollCost[r.id] }));
}

export type SlotTone = "ready" | "hunting" | "wait" | "blocked";

/** O que o slot mostra como situação: o que falta para ele estar pronto. */
export function slotStatus(card: PreyCard | null, data: PreyData, index: number): { label: string; tone: SlotTone } {
  if (index >= data.unlocked) return { label: "Bloqueada", tone: "blocked" };
  if (!card?.bonus) return { label: "Não rolada hoje", tone: "wait" };
  if (data.hunting.on && data.hunting.card === index) return { label: "Caçando agora", tone: "hunting" };
  if (card.pk == null) return { label: "Escolha o Pokémon", tone: "wait" };
  if (!card.hunt) return { label: "Sem hunt nesta conta", tone: "blocked" };
  if (!card.hunt.allowed) return { label: `Hunt pede nível ${card.hunt.level}`, tone: "blocked" };
  return { label: "Pronta para caçar", tone: "ready" };
}
