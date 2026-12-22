import { Castle, Fish } from "lucide-react";
import { useState } from "react";
import { preyApi } from "@/lib/prey";
import type { AccountSnapshot } from "@/lib/types";

/** Selos compactos do cartão: o Top Catch numa cápsula laranja, com o cancelar da Prey ao lado quando ela está ativa,
 *  e a Torre do dia num selo menor embaixo. Altura fixa, para os cartões da mesma linha ficarem alinhados. */
export function ActivityBadges({ acc }: { acc: AccountSnapshot }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const t = acc.topCatch;
  // O que já está no aviso de cima (a atividade ativa) não se repete aqui.
  const inSlot = { tower: !!acc.tower?.busy, topCatch: !!t?.active && !acc.tower?.busy && !acc.huntPauseUntil && !acc.prey };
  const tower = acc.tower && acc.tower.state !== "off" && !inSlot.tower ? acc.tower : null;
  // Na run: capturas/meta dela. Fora dela: espécies da semana já capturadas.
  const count = !t ? "" : t.active && t.caps ? `${t.got}/${t.caps}` : t.week ? `${t.week.done}/${t.week.total}` : String(t.got);
  const done = tower ? Math.min(tower.done ?? 0, tower.target) : 0;

  const cancel = async () => {
    setBusy(true);
    setError("");
    try {
      await preyApi.cancel(acc.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Não consegui sair da Prey.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-[3.25rem] flex-col items-start gap-1" onPointerDown={(e) => e.stopPropagation()}>
      <div className="flex h-7 w-full items-center gap-2">
        {t && !inSlot.topCatch && (
          <span className="inline-flex h-7 items-center gap-1.5 rounded-lg bg-[#e8883a] px-2.5 text-xs font-extrabold text-void" title={t.active ? "Top Catch em andamento (capturados/meta)" : `Espécies da semana já capturadas no Top Catch${t.wait ? `. Sem caçar agora: ${t.wait}.` : ""}`}>
            <Fish className="size-4 shrink-0" aria-hidden />
            Top Catch <span className="tnum">{count}</span>
            {t.wait && <span className="max-w-24 truncate font-semibold">· {t.wait}</span>}
          </span>
        )}
        {t && acc.prey && (
          <button type="button" className="btn ml-auto !h-7 !px-2.5 !py-0 !text-[11px]" disabled={busy} onClick={() => void cancel()}>
            Cancelar Prey
          </button>
        )}
        {error && <span role="alert" className="truncate text-[11px] text-poke-red" title={error}>{error}</span>}
      </div>
      {tower && (
        <span className="inline-flex h-5 items-center gap-1 rounded-md border border-line bg-tile px-1.5 text-[11px] text-mute" title={`Torre de hoje: ${done} de ${tower.target} andares`}>
          <Castle className="size-3 shrink-0 text-poke-gold" aria-hidden />
          Torre <b className={`tnum ${done >= tower.target ? "text-poke-green" : "text-fg"}`}>{done}/{tower.target}</b>
        </span>
      )}
    </div>
  );
}
