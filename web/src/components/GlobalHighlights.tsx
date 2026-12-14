import { Sparkles, Star } from "lucide-react";
import { useMemo } from "react";
import { PokemonSprite } from "@/components/Sprites";
import { usePokemons } from "@/lib/api";
import { useAccountsMap } from "@/lib/telemetry";
import type { PokemonRow } from "@/lib/types";

const MAX = 8;
const when = (ts: number | null) => (ts ? new Date(ts).toLocaleDateString("pt-BR") : "");

/** Faixa de destaques do Inventário Global: Shiny e Pokémon de potência máxima, de qualquer conta. */
export function GlobalHighlights() {
  const { rows } = usePokemons("all", 0);
  const accounts = useAccountsMap();
  const picks = useMemo(() => {
    const all = rows ?? [];
    const shinies = all.filter((p) => p.shiny).sort((a, b) => (b.caughtAt ?? 0) - (a.caughtAt ?? 0));
    const high = all.filter((p) => !p.shiny && (p.potency ?? 0) >= 5).sort((a, b) => (b.power ?? 0) - (a.power ?? 0));
    return { shinies, high };
  }, [rows]);

  if (!rows || (picks.shinies.length === 0 && picks.high.length === 0)) return null;

  const chip = (p: PokemonRow, shiny: boolean) => (
    <li
      key={`${p.account}-${p.id}`}
      className={`flex items-center gap-2 rounded-lg border px-2 py-1 ${shiny ? "border-poke-gold bg-poke-gold/10" : "border-line bg-tile"}`}
      title={`${p.name} Nv. ${p.level} · ${accounts[p.account]?.nick ?? p.account}${p.caughtAt ? ` · capturado em ${when(p.caughtAt)}` : ""}`}
    >
      <PokemonSprite looktype={p.looktype} size={32} />
      <span className="min-w-0 text-xs leading-tight">
        <b className="block truncate">
          {shiny ? "✨ " : ""}
          {p.name} · Nv. {p.level}
        </b>
        <span className="text-mute">{accounts[p.account]?.nick ?? p.account}</span>
      </span>
    </li>
  );

  return (
    <section className="card space-y-2 p-2.5 sm:p-4" aria-label="Destaques das contas">
      {picks.shinies.length > 0 && (
        <div className="space-y-1.5">
          <h2 className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-widest text-poke-gold">
            <Sparkles size={13} aria-hidden /> Shiny nas contas ({picks.shinies.length})
          </h2>
          <ul className="flex flex-wrap gap-1.5">{picks.shinies.slice(0, MAX).map((p) => chip(p, true))}</ul>
        </div>
      )}
      {picks.high.length > 0 && (
        <div className="space-y-1.5">
          <h2 className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-widest text-mute">
            <Star size={13} aria-hidden /> Potência máxima ({picks.high.length})
          </h2>
          <ul className="flex flex-wrap gap-1.5">{picks.high.slice(0, MAX).map((p) => chip(p, false))}</ul>
        </div>
      )}
    </section>
  );
}
