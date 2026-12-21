/**
 * Escolha de conta em abas, como as do Google Chrome: cada aba na cor do cartão da conta no Dashboard.
 * A aba escolhida se funde ao painel de baixo, e o painel desce em degradê da cor dela até o fundo,
 * para ficar claro em qual conta você está mexendo.
 */
import { useEffect, useRef } from "react";
import { useCardColor } from "@/lib/cardPrefs";
import { useAccountIds, useAccountsSelect } from "@/lib/telemetry";

const DEFAULT_TINT = "#76b5ae";

/** Cores de uma conta: a aba, a borda e o degradê do painel. Sem cor escolhida usa o verde-água do app. */
export function tintVars(color: string | null | undefined): React.CSSProperties {
  const c = color ?? DEFAULT_TINT;
  return {
    "--tab-top": `color-mix(in srgb, ${c} 62%, #1d2224)`,
    "--tab-mid": `color-mix(in srgb, ${c} 20%, #1b2022)`,
    "--tab-end": `color-mix(in srgb, ${c} 4%, #161a1c)`,
    "--tab-idle": `color-mix(in srgb, ${c} 16%, #1d2224)`,
    "--tab-line": `color-mix(in srgb, ${c} 55%, #2d3639)`,
    "--tab-dot": c,
  } as React.CSSProperties;
}

/** O botão de uma conta na cor do cartão dela: cheia quando é a escolhida, um banho leve quando não é. (BossView e PassView) */
export function accountStyle(color: string | null | undefined, on: boolean): React.CSSProperties | undefined {
  if (on) return { backgroundColor: color ?? "#76b5ae", borderColor: color ?? "#76b5ae", color: "#0f1214" };
  return color ? { backgroundColor: `color-mix(in srgb, ${color} 18%, #1d2224)`, borderColor: `color-mix(in srgb, ${color} 65%, #2d3639)` } : undefined;
}

function AccountTab({ id, nick, online, on, onPick }: { id: string; nick: string; online: boolean; on: boolean; onPick: (id: string) => void }) {
  const color = useCardColor(id);
  const ref = useRef<HTMLButtonElement>(null);
  // Com muitas contas a fileira rola: a escolhida nunca fica escondida.
  useEffect(() => {
    if (on) ref.current?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [on]);
  return (
    <button ref={ref} type="button" role="tab" aria-selected={on} style={tintVars(color)} onClick={() => onPick(id)} className="acc-tab" title={nick}>
      <span aria-hidden className="acc-dot" style={{ backgroundColor: online ? "#8fdc8f" : "#6b7478" }} />
      <span className="min-w-0 flex-1 truncate">{nick}</span>
      <span className="sr-only">{online ? " (online)" : " (offline)"}</span>
    </button>
  );
}

/** Só a fileira de abas. Com `all`, a primeira aba é "Todas as contas". */
export function AccountBar({ value, onChange, label, all, only, className = "" }: { value: string; onChange: (id: string) => void; label: string; all?: boolean; only?: string[]; className?: string }) {
  const every = useAccountIds();
  const ids = only ? every.filter((i) => only.includes(i)) : every;
  // Só o que a aba mostra: a barra não redesenha a cada número que chega.
  const rows = useAccountsSelect((m) => ids.map((i) => `${m[i]?.status === "online" ? 1 : 0}${m[i]?.nick ?? i}`).join("\n")).split("\n");
  const color = useCardColor(value === "all" ? "" : value);
  const sticky = className.includes("acc-tabs-top");
  const list = (
    <div role="tablist" aria-label={label} className={`acc-tabs ${sticky ? "" : className}`}>
      {all && (
        <button type="button" role="tab" aria-selected={value === "all"} style={tintVars(null)} onClick={() => onChange("all")} className="acc-tab">
          <span className="min-w-0 flex-1 truncate">Todas as contas</span>
        </button>
      )}
      {ids.map((id, i) => (
        <AccountTab key={id} id={id} nick={rows[i]?.slice(1) ?? id} online={rows[i]?.startsWith("1") ?? false} on={value === id} onPick={onChange} />
      ))}
    </div>
  );
  if (!sticky) return list;
  // Presa no topo: as abas descansam numa base da cor da conta, que desbota para baixo (nada de corte seco ao rolar).
  return (
    <div className={className} style={tintVars(value === "all" ? null : color)}>
      {list}
      <div aria-hidden className="acc-base" />
    </div>
  );
}

/** O painel debaixo das abas: degradê da cor da conta, de cima para baixo. `account` é "all" ou o id da conta. */
export function AccountPanel({ account, children, className = "" }: { account: string; children: React.ReactNode; className?: string }) {
  const color = useCardColor(account === "all" ? "" : account);
  return (
    <div role="tabpanel" style={tintVars(account === "all" ? null : color)} className={`acc-panel ${className}`}>
      {children}
    </div>
  );
}

/** Abas e painel juntos: o jeito normal de usar. */
export function AccountTabs({ value, onChange, label, all, children }: { value: string; onChange: (id: string) => void; label: string; all?: boolean; children: React.ReactNode }) {
  return (
    <div>
      <AccountBar value={value} onChange={onChange} label={label} all={all} />
      <AccountPanel account={value}>{children}</AccountPanel>
    </div>
  );
}
