import { Copy } from "lucide-react";
import { useState } from "react";
import { Notice, errorText } from "@/components/form";
import { useAccountsMap } from "@/lib/telemetry";

/** "Aplicar em todas as contas": repete nas outras o que está marcado nesta. */
export function CopyToAll({ others, what, run }: { others: string[]; what: string; run: (accId: string) => Promise<unknown> }) {
  const accounts = useAccountsMap();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (!others.length) return null;
  const go = async () => {
    setBusy(true);
    setMsg(null);
    const failed: string[] = [];
    for (const a of others) {
      try {
        await run(a);
      } catch (e) {
        failed.push(`${accounts[a]?.nick ?? a}: ${errorText(e)}`);
      }
    }
    setMsg(failed.length ? { ok: false, text: `Não apliquei em ${failed.join("; ")}` } : { ok: true, text: `Aplicado em ${others.length} conta(s).` });
    setBusy(false);
  };
  return (
    <div className="space-y-2">
      <button type="button" className="btn" disabled={busy} title={`Copia ${what} desta conta para as outras`} onClick={() => void go()}>
        <Copy className="size-4" aria-hidden /> {busy ? "Aplicando…" : "Aplicar em todas as contas"}
      </button>
      <Notice msg={msg} />
    </div>
  );
}
