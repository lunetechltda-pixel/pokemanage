/** Contas em botões grandes, cada um na cor do cartão dela no Dashboard: dá para ver qual está sendo editada. */
import { useCardColor } from "@/lib/cardPrefs";
import { useAccountIds, useAccountsSelect } from "@/lib/telemetry";

/** O botão de uma conta na cor do cartão dela: cheia quando é a escolhida, um banho leve quando não é. */
export function accountStyle(color: string | null | undefined, on: boolean): React.CSSProperties | undefined {
  if (on) return { backgroundColor: color ?? "#76b5ae", borderColor: color ?? "#76b5ae", color: "#0f1214" };
  return color ? { backgroundColor: `color-mix(in srgb, ${color} 18%, #1d2224)`, borderColor: `color-mix(in srgb, ${color} 65%, #2d3639)` } : undefined;
}

function AccountButton({ id, nick, online, on, onPick }: { id: string; nick: string; online: boolean; on: boolean; onPick: (id: string) => void }) {
  const color = useCardColor(id);
  const style = accountStyle(color, on);
  return (
    <button type="button" role="radio" aria-checked={on} style={style} onClick={() => onPick(id)} className={`flex h-12 w-40 min-w-0 items-center gap-2 rounded-2xl border-2 px-3 text-left text-sm font-semibold transition-colors ${on ? "" : "border-line bg-tile text-fg hover:border-edge"}`}>
      <span aria-hidden className="size-3 shrink-0 rounded-full border border-black/40" style={{ backgroundColor: online ? "#8fdc8f" : "#6b7478" }} />
      <span className="min-w-0 flex-1 truncate">{nick}</span>
      <span className="sr-only">{online ? " (online)" : " (offline)"}</span>
    </button>
  );
}

export function AccountBar({ value, onChange, label, all, className = "" }: { value: string; onChange: (id: string) => void; label: string; all?: boolean; className?: string }) {
  const ids = useAccountIds();
  // Só o que o botão mostra: a barra não redesenha a cada número que chega.
  const rows = useAccountsSelect((m) => ids.map((i) => `${m[i]?.status === "online" ? 1 : 0}${m[i]?.nick ?? i}`).join("\n")).split("\n");
  return (
    <div role="radiogroup" aria-label={label} className={`flex max-w-full flex-wrap items-center gap-2 ${className}`}>
      {all && (
        <button type="button" role="radio" aria-checked={value === "all"} onClick={() => onChange("all")} className={`h-12 w-40 rounded-2xl border-2 px-3 text-sm font-semibold ${value === "all" ? "border-edge bg-teal-deep text-fg" : "border-line bg-tile text-fg hover:border-edge"}`}>
          Todas as contas
        </button>
      )}
      {ids.map((id, i) => (
        <AccountButton key={id} id={id} nick={rows[i]?.slice(1) ?? id} online={rows[i]?.startsWith("1") ?? false} on={value === id} onPick={onChange} />
      ))}
    </div>
  );
}
