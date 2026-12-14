import { AccountBar } from "@/components/AccountBar";
import { useState } from "react";
import { GlobalHighlights } from "@/components/GlobalHighlights";
import { Reveal } from "@/components/ui";
import { ItemsView } from "@/components/ItemsView";
import { PokemonsView } from "@/components/PokemonsView";
import { ValueCard } from "@/components/ValueCard";
import { useValuation } from "@/lib/valuation";
import { useAccountIds } from "@/lib/telemetry";

/** Seletor de conta (controlado pelo App, fica no cabeçalho) + abas Itens / Pokémon. */
export function InventoryView({ account }: { account: string }) {
  const ids = useAccountIds();
  const [sub, setSub] = useState<"items" | "pokemons">("items");
  const selected = account === "all" || ids.includes(account) ? account : "all";
  const val = useValuation();

  return (
    <div className="space-y-2.5 sm:space-y-4">
      <Reveal index={0}>
        <ValueCard account={selected} valuation={val.data} error={val.error} />
      </Reveal>
      {selected === "all" && <GlobalHighlights />}
      <Reveal index={1}>
      <div className="flex gap-1.5 sm:gap-2" role="tablist" aria-label="Seção">
        <button role="tab" aria-selected={sub === "items"} className="btn" data-active={sub === "items"} onClick={() => setSub("items")}>
          Itens
        </button>
        <button role="tab" aria-selected={sub === "pokemons"} className="btn" data-active={sub === "pokemons"} onClick={() => setSub("pokemons")}>
          Pokémon
        </button>
      </div>
      </Reveal>
      <Reveal key={sub} index={2}>
        {sub === "items" ? <ItemsView account={selected} valuation={val.data} /> : <PokemonsView account={selected} valuation={val.data} />}
      </Reveal>
    </div>
  );
}

/** Filtro de conta no topo do Inventário: todas juntas (visão consolidada) ou uma conta só. */
export function AccountSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const ids = useAccountIds();
  const current = value === "all" || ids.includes(value) ? value : "all";
  return <AccountBar all value={current} onChange={onChange} label="Ver itens e Pokémon de" />;
}
