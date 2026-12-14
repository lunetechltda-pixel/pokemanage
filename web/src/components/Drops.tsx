import { ItemSprite } from "@/components/Sprites";
import { useCreatures, type Drop } from "@/lib/actions";
import { fmtChance } from "@/lib/drops";

/** Lista de drops: ícone num quadro, nome e a chance. */
export function DropList({ drops, mult = 1 }: { drops: Drop[]; mult?: number }) {
  return (
    <ul className="space-y-1">
      {drops.map((d) => (
        <li key={d.n} className="flex items-center gap-2 rounded-xl border border-line bg-tile py-1 pl-1 pr-3 text-sm">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-[#e6edec]/[0.08]">
            <ItemSprite icon={d.i} size={28} />
          </span>
          <span className="min-w-0 flex-1 truncate font-medium">{d.n}</span>
          <span className="tnum shrink-0 text-xs text-mute">{fmtChance(d.r ? d.p * mult : d.p)}</span>
        </li>
      ))}
    </ul>
  );
}

/** Os drops de uma espécie, para a ficha do Pokémon. */
export function SpeciesDrops({ pokeId }: { pokeId: number }) {
  const creatures = useCreatures();
  const drops = creatures?.[String(pokeId)]?.l;
  if (!creatures) return <p className="text-sm text-mute">Carregando…</p>;
  return drops?.length ? <DropList drops={drops} /> : <p className="text-sm text-mute">Não dropa itens.</p>;
}
