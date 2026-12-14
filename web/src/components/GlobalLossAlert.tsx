import { useState } from "react";
import { LossAlert } from "@/components/LossAlert";
import { dismissLoss, lossKey, useDismissedLosses } from "@/lib/lossDismissed";
import { salesApi, type SellAlert } from "@/lib/sales";
import { useAccountsSelect } from "@/lib/telemetry";

type Pending = SellAlert & { acc: string; nick: string };

/** Vendas que o motor segurou enquanto rodava: uma por vez, juntando as contas que vendem o mesmo pelo mesmo preço. */
export function GlobalLossAlert() {
  const json = useAccountsSelect((m) => JSON.stringify(Object.entries(m).flatMap(([acc, a]) => (a.sellAlerts ?? []).map((x) => ({ ...x, acc, nick: a.nick ?? acc })))));
  const dismissed = useDismissedLosses();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const open = (JSON.parse(json) as Pending[]).filter((a) => !dismissed.has(lossKey(a.acc, a.itemId, a.moeda, a.price)));
  const first = open[0];
  const same = first ? open.filter((a) => a.itemId === first.itemId && a.moeda === first.moeda && a.price === first.price) : [];

  const keep = () => {
    setError("");
    for (const a of same) dismissLoss(lossKey(a.acc, a.itemId, a.moeda, a.price));
  };
  const confirm = async () => {
    setBusy(true);
    setError("");
    try {
      for (const a of same) await salesApi.confirm(a.acc, { itemId: a.itemId, price: a.price, ref: a.market, moeda: a.moeda });
      // o motor já liberou; some daqui sem esperar a próxima leitura
      for (const a of same) dismissLoss(lossKey(a.acc, a.itemId, a.moeda, a.price));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Não consegui confirmar.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <LossAlert
      loss={first ? { name: first.name, price: first.price, market: first.market, moeda: first.moeda } : null}
      extra={first ? [`Contas: ${same.map((a) => a.nick).join(", ")}. A venda deste item está bloqueada.`, error].filter(Boolean).join(" ") : undefined}
      busy={busy}
      onConfirm={() => void confirm()}
      onKeep={keep}
    />
  );
}
