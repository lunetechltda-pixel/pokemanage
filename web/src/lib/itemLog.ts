/** Histórico de itens da conta (aba Inventário > Histórico): dropou, anunciou, vendeu, voltou da loja, comprou. */
import { useCallback, useEffect, useState } from "react";
import { call } from "@/lib/admin";

export type ItemLogKind = "drop" | "anunciado" | "vendido" | "retornou" | "comprado" | "outro";

export interface ItemLogEntry {
  id: number;
  ts: number;               // segundos
  accountId: number;
  nick: string;
  kind: ItemLogKind;
  itemId: number | null;
  name: string;
  qty: number;
  text: string;
}

export interface ItemLogData {
  labels: Record<ItemLogKind, string>;
  entries: ItemLogEntry[];
}

/** O que cada tipo de linha mostra: título curto, cor (classe do Tailwind) e se é o desfecho ruim (voltou sem vender). */
export const KIND_STYLE: Record<ItemLogKind, { short: string; tone: string }> = {
  drop: { short: "Drop", tone: "text-poke-green" },
  anunciado: { short: "Anunciado", tone: "text-poke-gold" },
  vendido: { short: "Vendido", tone: "text-poke-green" },
  retornou: { short: "Voltou da loja", tone: "text-poke-red" },
  comprado: { short: "Comprado", tone: "text-mute" },
  outro: { short: "Entrou sem abate", tone: "text-mute" },
};

/** Filtro da tela: "tudo" ou um tipo só. */
export type ItemLogFilter = "all" | ItemLogKind;

export function filterEntries(entries: ItemLogEntry[], kind: ItemLogFilter, search: string): ItemLogEntry[] {
  const q = search.trim().toLowerCase();
  return entries.filter((e) => (kind === "all" || e.kind === kind) && (!q || e.name.toLowerCase().includes(q)));
}

/** "16/12 15:22:52": dia e hora da linha (hora do computador). */
export function stamp(ts: number): string {
  const d = new Date(ts * 1000);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(d.getDate())}/${two(d.getMonth() + 1)} ${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`;
}

/** Lê o histórico da conta ("all" = todas) e atualiza a cada 20 s. `refresh()` lê agora. */
export function useItemLog(account: string) {
  const [data, setData] = useState<ItemLogData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);
  const id = account === "all" ? "all" : account.replace(/\D/g, "");

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const d = await call<ItemLogData>("GET", `/api/item-log?account=${id || "all"}&limit=400`);
        if (!alive) return;
        setData(d);
        setError(null);
      } catch (e) {
        if (!alive) return;
        setError(e instanceof Error ? e.message : "Erro");
      }
      if (alive) timer = setTimeout(load, 20000);
    };
    void load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [id, nonce]);

  const refresh = useCallback(() => setNonce((n) => n + 1), []);
  return { data, error, refresh };
}
