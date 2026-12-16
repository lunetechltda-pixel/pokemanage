import type { PreyCard, PreyCategory, PreyData } from "@/lib/prey";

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
