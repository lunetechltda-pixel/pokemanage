import { Gem } from "lucide-react";
import { useMemo } from "react";
import { ItemSprite } from "@/components/Sprites";
import { AnimatedNumber } from "@/components/ui";
import { useAccountsMap } from "@/lib/telemetry";
import type { SessionDrop } from "@/lib/types";

/** O drop num quadrado de 44px, com fundo claro o bastante para o desenho aparecer. */
export function DropIcon({ drop }: { drop: Pick<SessionDrop, "icon"> }) {
  return (
    <span className="flex size-11 shrink-0 items-center justify-center rounded-xl border border-[#46575a] bg-[#e6edec]/[0.1]" aria-hidden>
      {drop.icon ? (
        <ItemSprite icon={drop.icon} size={34} alt="" />
      ) : (
        <Gem className="size-6 text-mute" />
      )}
    </span>
  );
}

/** Boss Tokens e fragmentos que caíram na sessão desta conta. */
export function DropGrid({ drops }: { drops: SessionDrop[] }) {
  return (
    <section aria-label="Drops da sessão">
      <h4 className="mb-1.5 text-sm text-mute">Drops da sessão</h4>
      <ul className="grid grid-cols-1 gap-1.5 min-[420px]:grid-cols-2">
        {drops.map((d) => (
          <li key={d.key} className="flex min-w-0 items-center gap-2.5 rounded-2xl border border-line bg-tile py-1.5 pl-1.5 pr-3">
            <DropIcon drop={d} />
            <span className={`min-w-0 flex-1 text-xs leading-tight ${d.qty ? "" : "text-mute"}`} title={d.name}>
              {d.name}
            </span>
            <span className={`tnum text-lg font-semibold ${d.qty ? "text-poke-gold" : "text-mute"}`}>
              <AnimatedNumber value={d.qty} />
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
