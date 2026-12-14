import { useCallback, useEffect, useState } from "react";
import { call } from "./admin";
import { everyWhileVisible } from "./visible";

export interface ArbitrageRow {
  id: number;
  name: string;
  icon?: string | null;
  category?: string | null;
  ads: number;
  units: number;
  minGold: number;
  minOrb: number;
  avgGold: number | null;
  avgOrb: number | null;
  /** Ouro que custa cada Gema por este caminho (menor ouro ÷ menor preço em Gemas). */
  costPerGem: number;
  avgCostPerGem: number | null;
}
export type ResellMode = "floor_pct" | "fixed";
export interface ArbitrageConfig {
  on: boolean;
  items: number[];
  accounts: number[];
  maxCostPerGem: number;
  reserveGold: number;
  resell: { mode: ResellMode; value: number };
  maxQty: number;
}
export interface ArbitrageData {
  ts: number;
  rows: ArbitrageRow[];
  accounts: { id: number; nick: string; gold: number; online: boolean }[];
  config: ArbitrageConfig;
  log: { ts: number; text: string }[];
}

export const arbitrageApi = {
  read: (force = false) => call<ArbitrageData>("GET", `/api/market/arbitrage${force ? "?force=true" : ""}`),
  save: (config: ArbitrageConfig) => call<{ ok: boolean; config: ArbitrageConfig; log: ArbitrageData["log"] }>("PUT", "/api/market/arbitrage", config),
};

/** O ranking e o registro, atualizados de tempos em tempos. `error` vem quando nenhuma conta está online. */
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
