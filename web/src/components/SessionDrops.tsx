import { Gem } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { ItemSprite } from "@/components/Sprites";
import { AnimatedNumber } from "@/components/ui";
import { useAccountsMap } from "@/lib/telemetry";
import type { SessionDrop } from "@/lib/types";

/** O drop num quadrado de 36px, com fundo claro o bastante para o desenho aparecer. */
export function DropIcon({ drop }: { drop: Pick<SessionDrop, "icon"> }) {
  return (
    <span className="flex size-11 shrink-0 items-center justify-center rounded-lg border border-[#46575a] bg-[#e6edec]/[0.1]" aria-hidden>
      {drop.icon ? (
        <ItemSprite icon={drop.icon} size={34} alt="" />
      ) : (
        <Gem className="size-6 text-mute" />
      )}
    </span>
  );
}

/** Um drop: ícone grande, nome embaixo e a quantidade. O mesmo no cartão (Resumo e Sessão) e no total de cima. */
function DropTile({ drop: d, className = "min-w-0" }: { drop: SessionDrop; className?: string }) {
  return (
    <li title={`${d.name}: ${d.qty}`} className={`flex flex-col items-center gap-1 rounded-xl border border-line bg-tile px-1 py-1.5 text-center ${className}`}>
      <DropIcon drop={d} />
      <span className="w-full truncate text-[11px] leading-tight text-mute">{d.name.replace("Fragmento de ", "Frag. ")}</span>
      <b className={`tnum text-lg font-bold leading-none ${d.qty ? "text-poke-gold" : "text-mute"}`}>
        <AnimatedNumber value={d.qty} />
      </b>
    </li>
  );
}

/** Boss Tokens e fragmentos que caíram de abate nesta sessão, igual no Resumo e na Sessão: ícone grande, nome pequeno
 *  embaixo e a quantidade. Quatro por linha, com altura fixa para os cartões da mesma fila ficarem alinhados. */
export function DropGrid({ drops }: { drops: SessionDrop[] }) {
  return (
    <section aria-label="Drops da sessão">
      <h4 className="mb-2 text-xs text-mute" title="Só conta o que caiu de abate: compra e devolução do Market ficam de fora">Drops da sessão</h4>
      <ul className="grid min-h-[7.5rem] grid-cols-4 gap-2">
        {drops.map((d) => (
          <DropTile key={d.key} drop={d} />
        ))}
      </ul>
    </section>
  );
}

/** A soma de todas as contas, no resumo geral do Dashboard. `action` fica na ponta direita da barra (ex.: Zerar sessão). */
export function TotalDrops({ action }: { action?: ReactNode }) {
  const accounts = useAccountsMap();
  const total = useMemo(() => {
    const byKey = new Map<string, SessionDrop>();
    for (const a of Object.values(accounts))
      for (const d of a.session?.drops ?? []) {
        const seen = byKey.get(d.key);
        byKey.set(d.key, seen ? { ...seen, qty: seen.qty + d.qty, icon: seen.icon ?? d.icon } : d);
      }
    return [...byKey.values()];
  }, [accounts]);

  if (total.length === 0 && !action) return null;
  return (
    <section aria-label="Drops da sessão, todas as contas" className="tile flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2 sm:px-4">
      <h2 className="text-sm text-mute">Drops da sessão</h2>
      <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
        {total.map((d) => (
          <DropTile key={d.key} drop={d} className="w-[5.75rem]" />
        ))}
      </ul>
      {action && <div className="ml-auto">{action}</div>}
    </section>
  );
}
