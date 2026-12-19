/** Regras da lista de andares da aba Torre, sem React para poderem ser testadas. */
export type TowerSide = "dano" | "defesa";

/** O lado mostrado como padrão: o escolhido ou, para quem ainda usa a marcação antiga, o que ela faz nos andares comuns. */
export function defaultSide(strategy: TowerSide | null | undefined, common: string[] | undefined): TowerSide {
  if (strategy) return strategy;
  return !common || common.includes("dano") ? "dano" : "defesa";
}

export const sideOf = (floor: number, floors: Record<string, TowerSide>, base: TowerSide): TowerSide => floors[String(floor)] ?? base;

/** Marca o lado de um andar; igual ao padrão, a escolha própria some (o andar volta a seguir a estratégia). */
export function setFloor(floors: Record<string, TowerSide>, floor: number, side: TowerSide, base: TowerSide): Record<string, TowerSide> {
  const next = { ...floors };
  if (side === base) delete next[String(floor)];
  else next[String(floor)] = side;
  return next;
}

/** Os andares em dezenas, até o máximo: cada grupo termina no andar de chefe. */
export function floorGroups(max: number): { boss: number; floors: number[] }[] {
  return Array.from({ length: Math.floor(max / 10) }, (_, g) => ({ boss: (g + 1) * 10, floors: Array.from({ length: 9 }, (_, i) => g * 10 + i + 1) }));
}
