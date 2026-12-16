import { AccountBar, AccountPanel } from "@/components/AccountBar";
import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { EvolveBox } from "@/components/EvolveBox";
import { FocusBox } from "@/components/FocusBox";
import { AccountRoute } from "@/components/RouteView";
import { useAccount, useAccountIds } from "@/lib/telemetry";

function Boxes({ id, others }: { id: string; others: string[] }) {
  const nick = useAccount(id)?.nick ?? id;
  return (
    <div className="space-y-3">
      <FocusBox accId={id} nick={nick} />
      <EvolveBox accId={id} applyTo={[id]} nick={nick} />
      <AccountRoute id={id} others={others} />
    </div>
  );
}

/** O que é de cada conta e não cabe num perfil: o Pokémon principal, a auto-evolução e a rota por nível. */
export function AccountExtras() {
  const ids = useAccountIds();
  const [open, setOpen] = useState(false);
  const [pick, setPick] = useState("");
  if (ids.length === 0) return null;
  const id = ids.includes(pick) ? pick : ids[0];

  return (
    <section className="card p-4 sm:p-5">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center justify-between gap-3 text-left">
        <span>
          <span className="section-title block">Pokémon principal de cada conta</span>
          <span className="mt-0.5 block text-sm text-mute">Qual deles a proteção defende, auto-evolução e rota por nível.</span>
        </span>
        <ChevronDown className={`size-5 shrink-0 text-mute transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      {open && (
        <div className="mt-4">
          <AccountBar value={id!} onChange={setPick} label="Conta" />
          <AccountPanel account={id!}>
            <Boxes key={id} id={id} others={ids.filter((o) => o !== id)} />
          </AccountPanel>
        </div>
      )}
    </section>
  );
}
