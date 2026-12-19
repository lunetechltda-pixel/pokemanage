/** Regras da escolha de proxy de uma conta (principal e reserva), sem React para poderem ser testadas. */
export interface ProxyChoice {
  mode: "none" | "saved" | "manual";
  proxyId: number | null;
  backupId: number | null;
}
export interface ProxySeat {
  id: number;
  host: string;
  primary: string[];
  backup: string[];
}

export function choiceOf(acc: { proxy: unknown; proxyId?: number | null; backupProxyId?: number | null }): ProxyChoice {
  if (!acc.proxy) return { mode: "none", proxyId: null, backupId: null };
  return { mode: acc.proxyId != null ? "saved" : "manual", proxyId: acc.proxyId ?? null, backupId: acc.backupProxyId ?? null };
}

/** O que vai para o servidor. `manual` é o proxy digitado (só vale no modo "manual"). */
export function choiceBody<T>(c: ProxyChoice, manual: T | null): { proxy?: T | null; proxy_id?: number | null; backup_proxy_id: number | null } {
  if (c.mode === "saved") return { proxy_id: c.proxyId, backup_proxy_id: c.backupId };
  if (c.mode === "manual") return { proxy: manual, backup_proxy_id: c.backupId };
  return { proxy: null, proxy_id: null, backup_proxy_id: null };
}

/** O reserva não pode ser o próprio principal. */
export function backupChoices<P extends { id: number }>(proxies: P[], primaryId: number | null): P[] {
  return proxies.filter((p) => p.id !== primaryId);
}

/** Vagas ocupadas no IP do proxy: contas diferentes que o usam como principal ou reserva. */
export function proxySeats(proxies: ProxySeat[], of: ProxySeat): number {
  const same = proxies.filter((p) => p.host.toLowerCase() === of.host.toLowerCase());
  return new Set(same.flatMap((p) => [...p.primary, ...p.backup])).size;
}
