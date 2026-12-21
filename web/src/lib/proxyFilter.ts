/** Filtro do Dashboard por IP de saída: "Todas", "Direto (IP local)" ou um proxy. */
export const ALL = "all";
export const DIRECT = "direct";

export interface ProxyGroup {
  key: string;
  label: string;
  ids: string[];
}
type AccountProxy = { proxy?: string | null; proxyName?: string | null };
type SavedIp = { label: string; host: string; lastIp: string | null };

/** Os grupos existentes, com o Direto primeiro. Vazio quando nenhuma conta usa proxy. */
export function proxyGroups(ids: string[], accounts: Record<string, AccountProxy | undefined>, saved: SavedIp[]): ProxyGroup[] {
  const groups = new Map<string, ProxyGroup>();
  for (const id of ids) {
    const a = accounts[id];
    const name = a?.proxyName || a?.proxy || "";
    const key = name ? `p:${name}` : DIRECT;
    let g = groups.get(key);
    if (!g) {
      const ip = saved.find((p) => p.label === name || p.host === name)?.lastIp;
      const label = !name ? "Direto (IP local)" : ip && ip !== name ? `${name} (${ip})` : name;
      groups.set(key, (g = { key, label, ids: [] }));
    }
    g.ids.push(id);
  }
  if (![...groups.keys()].some((k) => k !== DIRECT)) return [];
  return [...groups.values()].sort((a, b) => (a.key === DIRECT ? -1 : b.key === DIRECT ? 1 : a.label.localeCompare(b.label, "pt-BR", { numeric: true })));
}

/** Os cartões a mostrar, na ordem escolhida pela pessoa. */
export function idsFor(order: string[], groups: ProxyGroup[], selected: string): string[] {
  const g = groups.find((x) => x.key === selected);
  return g ? order.filter((id) => g.ids.includes(id)) : order;
}
