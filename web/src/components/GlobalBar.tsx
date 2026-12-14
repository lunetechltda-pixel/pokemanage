import { useMemo, type ReactNode } from "react";
import { Package, Star } from "lucide-react";
import { AnimatedNumber, Coin } from "@/components/ui";
import { fmtRate, RATE_UNITS, useRateUnit } from "@/lib/rateUnit";
import { useAccountIds, useAccountsMap } from "@/lib/telemetry";
import { fmtUsd, gemsToUsd, inventoryGems, useValuation } from "@/lib/valuation";

function Stat({ icon, label, value, sub, color = "text-fg" }: { icon: ReactNode; label: string; value: ReactNode; sub: ReactNode; color?: string }) {
  return (
    <div className="tile flex min-w-0 items-center gap-2.5 px-2.5 py-1.5 sm:px-3.5 sm:py-2">
      <span aria-hidden className="hidden size-8 shrink-0 items-center justify-center md:flex">{icon}</span>
      <div className="min-w-0">
        <p className="truncate text-[11px] leading-tight text-mute sm:text-xs">{label}</p>
        <p className={`tnum truncate text-base font-bold leading-tight sm:text-xl ${color}`}>{value}</p>
        <p className="tnum truncate text-[11px] leading-tight text-mute">{sub}</p>
      </div>
    </div>
  );
}

/** Totais somados de todas as contas. Fica no topo fixo, visível em qualquer aba. */
export function GlobalBar() {
  const accounts = useAccountsMap();
  const ids = useAccountIds();
  const unit = RATE_UNITS[useRateUnit()];
  const { data: valuation } = useValuation(ids.length > 0);

  const t = useMemo(() => {
    const list = Object.values(accounts);
    const online = list.filter((a) => a.status === "online");
    const sum = (rows: typeof list, f: (a: (typeof list)[number]) => number) => rows.reduce((s, a) => s + f(a), 0);
    return {
      gold: sum(list, (a) => a.gold),
      gems: sum(list, (a) => a.gems),
      xph: sum(online, (a) => a.xpPerHour),
      goldh: sum(online, (a) => a.goldPerHour),
      online: online.length,
      // Todas as contas ligadas ainda no primeiro minuto: não há taxa para somar.
      measuring: online.length > 0 && online.every((a) => a.ratesReady === false),
    };
  }, [accounts]);

  const worth = useMemo(() => (valuation ? inventoryGems(valuation, accounts) : null), [valuation, accounts]);
  const usd = worth == null ? null : gemsToUsd(worth, valuation);

  return (
    <section aria-label="Totais de todas as contas" className="grid grid-cols-2 gap-1.5 sm:grid-cols-4 sm:gap-2.5">
      <Stat
        icon={<Coin kind="gold" size={26} />}
        label="Ouro total"
        value={<AnimatedNumber value={t.gold} />}
        sub={t.measuring ? "medindo ganhos…" : `+${fmtRate(t.goldh * unit.fromHour)}${unit.suffix}`}
      />
      <Stat
        icon={<Star className="size-6 fill-poke-gold text-poke-gold" />}
        label={`XP total${unit.suffix}`}
        color="text-poke-green"
        value={t.measuring ? <span className="font-normal text-mute">medindo…</span> : <>+<AnimatedNumber value={t.xph * unit.fromHour} format={fmtRate} precise /></>}
        sub={`${t.online} ${t.online === 1 ? "conta caçando" : "contas caçando"}`}
      />
      <Stat icon={<Coin kind="gem" size={26} />} label="Gemas totais" value={<AnimatedNumber value={t.gems} />} sub="nas contas" />
      <Stat
        icon={<Package className="size-6 text-poke-gold" />}
        label="Valor do inventário"
        value={worth == null ? <span className="font-normal text-mute">calculando…</span> : <><AnimatedNumber value={worth} /> <span className="text-xs font-medium text-mute">gemas</span></>}
        sub={usd == null ? "itens raros e shinies" : `≈ ${fmtUsd(usd)} em raros e shinies`}
      />
    </section>
  );
}
