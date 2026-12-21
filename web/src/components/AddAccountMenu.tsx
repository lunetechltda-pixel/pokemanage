import { Laptop, Network } from "lucide-react";
import { useState } from "react";
import { AddAccountDialog, Modal } from "@/components/SettingsView";

/** "+ Adicionar conta": primeiro a pessoa diz se a conta sai pelo IP do computador ou por um proxy. */
export function AddAccountFlow({ onClose }: { onClose: () => void }) {
  const [kind, setKind] = useState<"ask" | "local" | "proxy">("ask");
  if (kind === "local") return <AddAccountDialog local onClose={onClose} onDone={() => {}} />;
  if (kind === "proxy") return <AddAccountDialog withProxy onClose={onClose} onDone={() => {}} />;
  return (
    <Modal title="Adicionar conta" onClose={onClose}>
      <div className="grid gap-2.5 sm:grid-cols-2">
        <button type="button" className="tile flex flex-col items-start gap-1.5 border border-transparent p-4 text-left transition-colors hover:border-poke-gold" onClick={() => setKind("local")}>
          <Laptop className="size-6 text-poke-gold" aria-hidden />
          <span className="text-base font-extrabold">Conta local</span>
          <span className="text-sm text-mute">No meu IP, sem proxy.</span>
        </button>
        <button type="button" className="tile flex flex-col items-start gap-1.5 border border-transparent p-4 text-left transition-colors hover:border-poke-gold" onClick={() => setKind("proxy")}>
          <Network className="size-6 text-poke-gold" aria-hidden />
          <span className="text-base font-extrabold">Conta com proxy</span>
          <span className="text-sm text-mute">Sai por um proxy só dela, com sessão isolada.</span>
        </button>
      </div>
    </Modal>
  );
}
