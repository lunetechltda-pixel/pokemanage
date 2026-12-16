/** Total real de um item (Boss Token): no inventário + anunciado no Market, e quanto disso está guardado. */
import { useEffect, useState } from "react";
import { call } from "@/lib/admin";

export const BOSS_TOKEN_ID = 70000;

export interface Holding {
  id: number;
  nick: string;
  online: boolean;
  inventory: number;       // na mochila
  listed: number;          // anunciado no Market agora
  listedKnown: boolean;    // falso até o bot consultar o Market uma vez
  total: number;           // inventory + listed
  guarded: number;         // o que a automação manda ficar na mochila (reserva da venda, Boss e Raid)
  saleReserve: number;
  activityKeep: number;
  surplus: number;         // o que está na mochila acima do que se manda guardar
  reason: string | null;   // por que esse excedente ainda não foi anunciado
}

export interface HoldingsData {
  item: { id: number; name: string };
  accounts: Holding[];
  totals: { inventory: number; listed: number; total: number; guarded: number };
}

const n = (v: number) => v.toLocaleString("pt-BR");

/** "6 anunciados (2 guardados)": os listados no Market e, entre parênteses, os mantidos na mochila. */
export function listedText(listed: number, guarded: number, known = true): string {
  if (!known) return "anunciados ainda não consultados";
  const head = `${n(listed)} ${listed === 1 ? "anunciado" : "anunciados"}`;
  return guarded > 0 ? `${head} (${n(guarded)} ${guarded === 1 ? "guardado" : "guardados"})` : head;
}

/** A conta que a tela está olhando: uma só, ou o total de todas. */
export function pickHolding(data: HoldingsData, account: string): { inventory: number; listed: number; total: number; guarded: number; known: boolean } {
  if (account === "all") return { ...data.totals, known: data.accounts.every((a) => a.listedKnown) };
  const id = Number(account.replace(/\D/g, ""));
  const a = data.accounts.find((x) => x.id === id);
  return a ? { inventory: a.inventory, listed: a.listed, total: a.total, guarded: a.guarded, known: a.listedKnown } : { inventory: 0, listed: 0, total: 0, guarded: 0, known: true };
}

/** Lê o retrato do item e atualiza a cada 30 s. */
export function useHoldings(itemId = BOSS_TOKEN_ID) {
  const [data, setData] = useState<HoldingsData | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const d = await call<HoldingsData>("GET", `/api/item-holdings?item=${itemId}`);
        if (!alive) return;
        setData(d);
        setError(null);
      } catch (e) {
        if (!alive) return;
        setError(e instanceof Error ? e.message : "Erro");
      }
      if (alive) timer = setTimeout(load, 30000);
    };
    void load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [itemId]);
  return { data, error };
}
