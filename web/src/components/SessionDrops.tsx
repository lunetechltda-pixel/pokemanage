import { Gem } from "lucide-react";
import { useMemo } from "react";
import { ItemSprite } from "@/components/Sprites";
import { AnimatedNumber } from "@/components/ui";
import { useAccountsMap } from "@/lib/telemetry";
import type { SessionDrop } from "@/lib/types";

/** O drop num quadrado de 44px, com fundo claro o bastante para o desenho aparecer. `small`: 36px, dentro da célula do cartão. */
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

/** Boss Tokens e fragmentos que caíram de abate nesta sessão: dois quadrados por linha, cada um só com o ícone e o número
 *  (o nome fica na dica e no leitor de tela). Reserva duas linhas, para os cartões da mesma fila terem a mesma altura. */
export function DropGrid({ drops }: { drops: SessionDrop[] }) {
  return (
    <section aria-label="Drops da sessão">
      <h4 className="mb-2 text-xs text-mute" title="Só conta o que caiu de abate: compra e devolução do Market ficam de fora">Drops da sessão</h4>
      <ul className="grid grid-cols-2 gap-2.5">
        {drops.map((d) => (
          <li key={d.key} title={`${d.name}: ${d.qty}`} className="flex h-11 min-w-0 items-center justify-center gap-2.5 rounded-xl border border-line bg-tile px-2.5">
            <DropIcon drop={d} small />
            <span className="sr-only">{d.name}: </span>
            <b className={`tnum min-w-0 text-lg font-bold leading-none ${d.qty ? "text-poke-gold" : "text-mute"}`}>
              <AnimatedNumber value={d.qty} />
            </b>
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
