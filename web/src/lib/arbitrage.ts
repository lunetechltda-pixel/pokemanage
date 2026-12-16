import { useCallback, useEffect, useState } from "react";
import { call } from "./admin";
import type { PeriodId } from "./arbitrageCalc";
import { everyWhileVisible } from "./visible";

/** Uma arbitragem: comprar o item (só anúncios disponíveis) até `buyUpTo` e revender por `sellFor`, tudo em ouro. */
export interface ArbitrageDeal {
  itemId: number;
  /** Período do preço justo de referência. */
  period: PeriodId;
  buyUpTo: number;
  sellFor: number;
}
export interface ArbitrageConfig {
  on: boolean;
  accounts: number[];
  reserveGold: number;
  maxQty: number;
  /** Taxa da loja na venda (%); null enquanto ninguém informou. */
  feePct: number | null;
  deals: ArbitrageDeal[];
}
export interface CatalogEntry {
  id: number;
  name: string;
  icon: string | null;
  minGold: number | null;
}
export interface ArbitrageData {
  ts: number;
  catalog: CatalogEntry[];
  accounts: { id: number; nick: string; gold: number; online: boolean }[];
  config: ArbitrageConfig;
  log: { ts: number; text: string }[];
  /** Taxa vista nas vendas da própria conta (1 − líquido ÷ bruto), ou null. */
  detectedFee: number | null;
}
export interface PriceAt {
  price: number;
  qty: number;
}
/** Os menores preços de um item em ouro: o retido (na espera de compra do jogo) e o disponível (comprável agora). */
export interface Quote {
  itemId: number;
  period: PeriodId;
  available: PriceAt | null;
  retained: PriceAt | null;
  /** Média real do período, sem as vendas fora do padrão; null com poucas vendas. */
  avg: { avg: number; sales: number; dropped: number } | null;
}

export const arbitrageApi = {
  read: (force = false) => call<ArbitrageData>("GET", `/api/market/arbitrage${force ? "?force=true" : ""}`),
  save: (config: ArbitrageConfig) => call<{ ok: boolean; config: ArbitrageConfig; log: ArbitrageData["log"] }>("PUT", "/api/market/arbitrage", config),
  quote: (itemId: number, period: PeriodId) => call<Quote>("GET", `/api/market/arbitrage/quote?itemId=${itemId}&period=${period}`),
};

/** A configuração e o registro, atualizados de tempos em tempos. `error` vem quando nenhuma conta está online. */
export function useArbitrage() {
  const [data, setData] = useState<ArbitrageData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(
    (force = false) =>
      arbitrageApi
        .read(force)
        .then((d) => {
          setData(d);
          setError(null);
        })
        .catch((e: unknown) => setError(e instanceof Error ? e.message : "Não consegui ler o Market.")),
    [],
  );
  useEffect(() => {
    void reload();
    return everyWhileVisible(() => void reload(), 20_000);
  }, [reload]);
  return { data, error, reload, setData };
}

/** Os preços retido e disponível de um item, atualizados enquanto a tela está aberta. */
export function useQuote(itemId: number | null, period: PeriodId) {
  const [quote, setQuote] = useState<{ key: string; q: Quote } | null>(null);
  const [error, setError] = useState("");
  const key = `${itemId}:${period}`;
  useEffect(() => {
    if (itemId == null) return;
    let alive = true;
    const load = () =>
      arbitrageApi.quote(itemId, period).then(
        (q) => alive && (setQuote({ key, q }), setError("")),
        (e: unknown) => alive && setError(e instanceof Error ? e.message : "Não consegui ler os preços."),
      );
    void load();
    const stop = everyWhileVisible(() => void load(), 20_000);
    return () => {
      alive = false;
      stop();
    };
  }, [itemId, period, key]);
  return { quote: quote?.key === key ? quote.q : null, error: itemId == null ? "" : error };
}
