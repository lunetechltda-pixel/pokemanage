import { ExternalLink, EyeOff, Loader2 } from "lucide-react";
import { useState } from "react";
import { admin } from "@/lib/admin";
import { useAccount } from "@/lib/telemetry";

/**
 * Abre o jogo numa janela já logada nesta conta. Com a janela aberta, vira "Voltar ao Background":
 * fecha a janela e devolve a conta ao bot.
 */
export function BrowserButton({ accId, nick, className = "", iconOnly = false }: { accId: number; nick: string; className?: string; iconOnly?: boolean }) {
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
      className={iconOnly ? `icon-btn ${open ? "!border-[#b85c5c] !bg-[#9e4747] !text-white hover:!bg-[#b85c5c]" : "!border-teal-mid !bg-teal-deep !text-fg hover:!border-teal-soft hover:!bg-[#376f6a]"} ${className}` : `btn ${open ? "btn-close" : "btn-open"} ${className}`}
      disabled={busy}
      onClick={() => void run()}
      title={open ? "Voltar ao Background: fecha a janela e deixa a conta rodando só no bot" : "Abrir Navegador: abre o jogo numa janela, já logado nesta conta (o bot segue rodando)"}
      aria-label={`${label}: ${nick}`}
    >
      <Icon className={`size-4 shrink-0 ${busy ? "animate-spin" : ""}`} aria-hidden />
      {!iconOnly && <span className="hidden sm:inline">{label}</span>}
    </button>
  );
}
