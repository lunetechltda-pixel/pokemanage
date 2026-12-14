import type { PokemonRow } from "@/lib/types";

/**
 * O que o "Vender Depot" pode levar embora sem trava: os shinies parados no Depot.
 * O comando do jogo (shop.sellAllPokemons) só poupa o que está trancado no jogo, e o painel não sabe o que está
 * trancado. Quem está na equipe (slot) não é Depot e nunca entra na conta.
 */
export function depotRisk(rows: PokemonRow[] | null | undefined, account: string): { shinies: number; accounts: string[] } {
  const hit = (rows ?? []).filter((p) => p.shiny && p.slot === null && (account === "all" || p.account === account));
  return { shinies: hit.length, accounts: [...new Set(hit.map((p) => p.account))].sort() };
}
