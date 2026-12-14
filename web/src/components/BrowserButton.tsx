import { ExternalLink, EyeOff, Loader2 } from "lucide-react";
import { useState } from "react";
import { admin } from "@/lib/admin";
import { useAccount } from "@/lib/telemetry";

/**
 * Abre o jogo numa janela já logada nesta conta. Com a janela aberta, vira "Voltar ao Background":
 * fecha a janela e devolve a conta ao bot.
 */
export function BrowserButton({ accId, nick, className = "" }: { accId: number; nick: string; className?: string }) {
  const open = useAccount(`acc${accId}`)?.browserOpen ?? false;
  const [busy, setBusy] = useState(false);
  const label = open ? "Voltar ao Background" : "Abrir Navegador";
  const Icon = busy ? Loader2 : open ? EyeOff : ExternalLink;

  const run = async () => {
    setBusy(true);
    try {
      await (open ? admin.closeGame(accId) : admin.openGame(accId));
    } catch (e) {
      window.alert(e instanceof Error ? e.message : "Não foi possível.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <button
      type="button"
      className={`btn ${open ? "btn-close" : "btn-open"} ${className}`}
      disabled={busy}
      onClick={() => void run()}
      title={open ? "Fechar a janela e deixar a conta rodando só no bot" : "Abrir o jogo numa janela, já logado nesta conta"}
      aria-label={`${label}: ${nick}`}
    >
      <Icon className={`size-4 shrink-0 ${busy ? "animate-spin" : ""}`} aria-hidden />
      <span className="hidden sm:inline">{label}</span>
    </button>
  );
}
