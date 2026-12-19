import { AccountBar, AccountPanel } from "@/components/AccountBar";
import { useState } from "react";
import { GlobalHighlights } from "@/components/GlobalHighlights";
import { Reveal } from "@/components/ui";
import { ItemsView } from "@/components/ItemsView";
import { ItemLogView } from "@/components/ItemLogView";
import { PokemonsView } from "@/components/PokemonsView";
import { ValueCard } from "@/components/ValueCard";
import { useValuation } from "@/lib/valuation";
import { useAccountIds } from "@/lib/telemetry";

/** Seletor de conta (controlado pelo App, fica no cabeçalho) + abas Itens / Pokémon. */
export function InventoryView({ account, onAccount }: { account: string; onAccount: (v: string) => void }) {
  const ids = useAccountIds();
  const [sub, setSub] = useState<"items" | "pokemons" | "history">("items");
  const selected = account === "all" || ids.includes(account) ? account : "all";
  const val = useValuation();

  return (
    <div>
    <AccountBar all value={selected} onChange={onAccount} label="Ver itens e Pokémon de" className="acc-tabs-top" />
    <AccountPanel account={selected} className="space-y-2.5 sm:space-y-4">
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
        <button role="tab" aria-selected={sub === "history"} className="btn" data-active={sub === "history"} onClick={() => setSub("history")}>
          Histórico
        </button>
      </div>
      </Reveal>
      <Reveal key={sub} index={2}>
        {sub === "items" ? <ItemsView account={selected} valuation={val.data} /> : sub === "pokemons" ? <PokemonsView account={selected} valuation={val.data} /> : <ItemLogView account={selected} />}
      </Reveal>
    </AccountPanel>
    </div>
  );
}
