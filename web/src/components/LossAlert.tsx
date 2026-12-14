import { TriangleAlert } from "lucide-react";
import { useEffect } from "react";
import type { Currency } from "@/lib/sales";

export interface Loss {
  name: string;
  price: number;
  market: number | null;
  moeda: Currency;
}

const money = (n: number, moeda: Currency) => `${n.toLocaleString("pt-BR")} ${moeda === "gold" ? "de ouro" : "Gemas"}`;

/** Alerta vermelho da trava de prejuízo: uma venda abaixo de 70% do mercado só anda com a confirmação. */
export function LossAlert({ loss, extra, busy, onConfirm, onKeep }: { loss: Loss | null; extra?: string; busy?: boolean; onConfirm: () => void; onKeep: () => void }) {
  useEffect(() => {
    if (!loss) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onKeep();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [loss, busy, onKeep]);
  if (!loss) return null;
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-4" role="presentation">
      <div role="alertdialog" aria-modal="true" aria-labelledby="loss-title" aria-describedby="loss-text" className="card w-full max-w-md !border-2 !border-poke-red p-5">
        <h2 id="loss-title" className="flex items-center gap-2 text-xl font-extrabold text-poke-red">
          <TriangleAlert className="size-6 shrink-0" aria-hidden /> ALERTA DE PREJUÍZO
        </h2>
        <p id="loss-text" className="mt-3 text-base leading-relaxed">
          Você está tentando vender <b>{loss.name}</b> por <b className="tnum text-poke-red">{money(loss.price, loss.moeda)}</b>
          {loss.market != null ? (
            <>
              , que é menos de 70% do preço de mercado (<b className="tnum">{money(loss.market, loss.moeda)}</b>). Confirma essa venda?
            </>
          ) : (
            <>, mas não há preço de mercado para conferir esse valor. Confirma essa venda?</>
          )}
        </p>
        {extra && <p className="mt-2 text-sm text-mute">{extra}</p>}
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <button type="button" className="btn-primary" disabled={busy} onClick={onKeep} autoFocus>
            Não, manter bloqueado
          </button>
          <button type="button" className="btn !border-poke-red !text-poke-red" disabled={busy} onClick={onConfirm}>
            {busy ? "Confirmando…" : "Sim, vender assim mesmo"}
          </button>
        </div>
      </div>
    </div>
  );
}
