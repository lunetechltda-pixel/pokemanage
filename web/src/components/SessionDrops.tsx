import { Gem } from "lucide-react";
import { useMemo } from "react";
import { ItemSprite } from "@/components/Sprites";
import { AnimatedNumber } from "@/components/ui";
import { useAccountsMap } from "@/lib/telemetry";
import type { SessionDrop } from "@/lib/types";

/** O drop num quadrado de 44px, com fundo claro o bastante para o desenho aparecer. */
export function DropIcon({ drop, small = false }: { drop: Pick<SessionDrop, "icon">; small?: boolean }) {
  return (
    <span className={`flex shrink-0 items-center justify-center border border-[#46575a] bg-[#e6edec]/[0.1] ${small ? "size-8 rounded-lg" : "size-11 rounded-xl"}`} aria-hidden>
      {drop.icon ? (
        <ItemSprite icon={drop.icon} size={small ? 26 : 34} alt="" />
      ) : (
        <Gem className={small ? "size-4 text-mute" : "size-6 text-mute"} />
      )}
    </span>
  );
}

const shortName = (name: string) => name.replace("Fragmento de ", "Frag. ").replace(/^Bronze /, "");

/** Boss Tokens e fragmentos que caíram de abate nesta sessão: células pequenas (ícone, número e nome curto).
 *  `lead` é uma célula extra no começo, do mesmo tamanho (a Pokébola das capturas). */
export function DropGrid({ drops, lead }: { drops: SessionDrop[]; lead?: React.ReactNode }) {
  return (
    <section aria-label="Drops da sessão">
      <h4 className="mb-1 text-xs text-mute">Drops da sessão (só o que caiu de abate)</h4>
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(7.5rem,1fr))] gap-1.5">
        {lead && <li className="min-w-0">{lead}</li>}
        {drops.map((d) => (
          <li key={d.key} title={`${d.name}: ${d.qty}`} className="flex h-11 min-w-0 items-center gap-1.5 rounded-xl border border-line bg-tile pl-1 pr-2">
            <DropIcon drop={d} small />
            <span className="min-w-0 flex-1 leading-none">
              <span className={`tnum block text-base font-semibold ${d.qty ? "text-poke-gold" : "text-mute"}`}>
                <AnimatedNumber value={d.qty} />
              </span>
              <span className="mt-0.5 block truncate text-[10px] text-mute">{shortName(d.name)}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A soma de todas as contas, no resumo geral do Dashboard. */
export function TotalDrops() {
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
    <section aria-label="Drops da sessão, todas as contas" className="tile flex flex-wrap items-center gap-2 px-3 py-2 sm:px-4">
      <h2 className="mr-2 text-sm text-mute">Drops da sessão</h2>
      {total.map((d) => (
        <span key={d.key} className="flex items-center gap-2 rounded-2xl border border-line bg-surface py-1 pl-1 pr-3 text-sm" title={d.name}>
          <DropIcon drop={d} />
          <span className={d.qty ? "" : "text-mute"}>{d.name.replace("Fragmento de ", "Frag. ")}</span>
          <b className={`tnum font-semibold ${d.qty ? "text-poke-gold" : "text-mute"}`}>
            <AnimatedNumber value={d.qty} />
          </b>
        </span>
      ))}
    </section>
  );
}
