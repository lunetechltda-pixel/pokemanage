import { useEffect, useState } from "react";
import { UpdateButton } from "@/components/UpdateButton";
import { setPendingUpdate } from "@/lib/pendingUpdate";
import type { DesktopBridge, DesktopUpdateState } from "@/lib/desktop";

/** No app de Windows: procura, baixa e instala a versão nova (electron-updater). */
export function DesktopUpdate({ bridge }: { bridge: DesktopBridge }) {
  const [state, setState] = useState<DesktopUpdateState | null>(null);
  const [asked, setAsked] = useState(false); // a busca automática não abre avisos na tela

  useEffect(() => {
    const off = bridge.update.onChange(setState);
    void bridge.update.state().then((s) => s && setState(s));
    return off;
  }, [bridge]);

  useEffect(() => {
    const waiting = state && (state.status === "available" || state.status === "downloading" || state.status === "ready");
    setPendingUpdate("desktop", waiting && state.version ? state.version : null);
  }, [state]);

  useEffect(() => {
    if (!asked || (state?.status !== "none" && state?.status !== "unconfigured")) return;
    const id = setTimeout(() => setAsked(false), 6000);
    return () => clearTimeout(id);
  }, [asked, state?.status]);

  if (!state) return null;
  const { status, current, version, percent, message } = state;
  const next = status === "none" || status === "unconfigured" ? null : version;
  const busy = status === "checking" || status === "downloading" || status === "ready";

  const note = !asked
    ? null
    : status === "none"
      ? { ok: true, text: `Você já está na versão mais recente (v${current}).` }
      : status === "unconfigured" || status === "error"
        ? { ok: false, text: message ?? "Não consegui procurar." }
        : status === "ready"
          ? { ok: true, text: "Instalando. O app fecha e abre de novo sozinho; suas contas continuam salvas." }
          : null;

  return (
    <UpdateButton
      current={current}
      next={next}
      busy={busy}
      progress={status === "downloading" ? `Baixando ${percent ?? 0}%` : status === "ready" ? "Instalando…" : undefined}
      note={note}
      onClick={() => {
        setAsked(true);
        void (next ? bridge.update.install() : bridge.update.check());
      }}
    />
  );
}
