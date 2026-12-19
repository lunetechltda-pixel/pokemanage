import { Gem } from "lucide-react";
import { useMemo } from "react";
import { ItemSprite } from "@/components/Sprites";
import { AnimatedNumber } from "@/components/ui";
import { useAccountsMap } from "@/lib/telemetry";
import type { SessionDrop } from "@/lib/types";

/** O drop num quadrado de 36px, com fundo claro o bastante para o desenho aparecer. `small`: 28px, na barra compacta. */
export function DropIcon({ drop, small = false }: { drop: Pick<SessionDrop, "icon">; small?: boolean }) {
  return (
    <span className={`flex shrink-0 items-center justify-center border border-[#46575a] bg-[#e6edec]/[0.1] ${small ? "size-7 rounded-md" : "size-9 rounded-lg"}`} aria-hidden>
      {drop.icon ? (
        <ItemSprite icon={drop.icon} size={small ? 22 : 28} alt="" />
      ) : (
        <Gem className={small ? "size-3.5 text-mute" : "size-5 text-mute"} />
      )}
    </span>
  );
}

/** Boss Tokens e fragmentos que caíram de abate nesta sessão, igual no Resumo e na Sessão: ícone grande, nome pequeno
 *  embaixo e a quantidade. Quatro por linha, com altura fixa para os cartões da mesma fila ficarem alinhados. */
export function DropGrid({ drops }: { drops: SessionDrop[] }) {
  return (
    <section aria-label="Drops da sessão">
      <h4 className="mb-2 text-xs text-mute" title="Só conta o que caiu de abate: compra e devolução do Market ficam de fora">Drops da sessão</h4>
      <ul className="grid min-h-[6.25rem] grid-cols-4 gap-2">
        {drops.map((d) => (
          <li key={d.key} title={`${d.name}: ${d.qty}`} className="flex min-w-0 flex-col items-center gap-1 rounded-xl border border-line bg-tile px-1 py-1.5 text-center">
            <DropIcon drop={d} />
            <span className="w-full truncate text-[10px] leading-tight text-mute">{d.name.replace("Fragmento de ", "Frag. ")}</span>
            <b className={`tnum text-base font-bold leading-none ${d.qty ? "text-poke-gold" : "text-mute"}`}>
              <AnimatedNumber value={d.qty} />
            </b>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A soma de todas as contas, no resumo geral do Dashboard. */
export function TotalDrops({ compact = false }: { compact?: boolean }) {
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

  if (total.length === 0) return null;
  return (
    <section aria-label="Drops da sessão, todas as contas" className={`tile flex flex-wrap items-center gap-1.5 px-3 sm:px-4 ${compact ? "py-1" : "py-1.5"}`}>
      <h2 className="mr-2 text-sm text-mute">Drops da sessão</h2>
      {total.map((d) => (
        <span key={d.key} className="flex items-center gap-1.5 rounded-2xl border border-line bg-surface py-0.5 pl-0.5 pr-2.5 text-sm" title={d.name}>
          <DropIcon drop={d} small={compact} />
          <span className={`${d.qty ? "" : "text-mute"} ${compact ? "sr-only" : ""}`}>{d.name.replace("Fragmento de ", "Frag. ")}</span>
          <b className={`tnum font-semibold ${d.qty ? "text-poke-gold" : "text-mute"}`}>
            <AnimatedNumber value={d.qty} />
          </b>
        </span>
      ))}
    </section>
  );
}
