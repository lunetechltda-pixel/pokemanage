/** O bônus de XP ativo da conta, como o servidor do bot calcula (VIP, guilda, boost, Twitch e evento). */
export interface XpBonus {
  trainerPct: number;
  pokemonPct: number;
  vip: boolean;
  guildRankPct: number;
  guildBoost: boolean;
  twitchPct: number;
  eventTrainerPct: number;
  eventPokemonPct: number;
}

const pct = (n: number) => `${Number.isInteger(n) ? n : n.toFixed(1).replace(".", ",")}%`;

/** Texto da tag em cima do Pokémon: só a porcentagem de bônus (o XP por hora fica nas métricas do cartão). */
export function xpBonusLabel(b?: XpBonus | null): string {
  return `XP +${pct(b?.trainerPct ?? 0)}`;
}

/** Dica da tag: de onde vem cada parte do bônus. */
export function xpBonusTitle(b?: XpBonus | null): string {
  if (!b) return "Nenhum bônus de XP ativo";
  const parts = [
    b.vip && "VIP +50%",
    b.guildRankPct > 0 && `Guilda +${pct(b.guildRankPct)}`,
    b.guildBoost && "Boost da guilda +10%",
    b.twitchPct > 0 && `Twitch +${pct(b.twitchPct)}`,
    b.eventTrainerPct > 0 && `Evento +${pct(b.eventTrainerPct)}`,
  ].filter(Boolean);
  return parts.length ? `Bônus de XP ativo: ${parts.join(", ")}` : "Nenhum bônus de XP ativo";
}
