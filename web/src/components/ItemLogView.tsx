/** Inventário > Histórico: quando o item caiu, foi anunciado, vendeu ou voltou da loja, com data, hora e motivo. */
import { RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import { KIND_STYLE, filterEntries, stamp, useItemLog, type ItemLogFilter, type ItemLogKind } from "@/lib/itemLog";
import { listedText, pickHolding, useHoldings } from "@/lib/holdings";

const FILTERS: { id: ItemLogFilter; label: string }[] = [
  { id: "all", label: "Tudo" },
  { id: "drop", label: "Drops" },
  { id: "anunciado", label: "Anunciados" },
  { id: "vendido", label: "Vendidos" },
  { id: "retornou", label: "Voltaram da loja" },
  { id: "comprado", label: "Comprados" },
  { id: "outro", label: "Sem abate" },
];

/** Boss Tokens da conta: total real = mochila + anunciados, e quantos dos anunciados a automação mantém guardados. */
function TokenTotals({ account }: { account: string }) {
  const { data, error } = useHoldings();
  if (!data) return error ? <p className="card p-3 text-xs text-poke-red">Não consegui somar os Boss Tokens: {error}</p> : null;
  const h = pickHolding(data, account);
  const cell = (label: string, value: string, hint?: string, tone = "") => (
    <div className="min-w-0 rounded-xl border border-line bg-tile px-3 py-2">
      <div className="truncate text-[11px] text-mute">{label}</div>
      <div className={`tnum text-lg font-semibold leading-tight ${tone}`}>{value}</div>
      {hint && <div className="truncate text-[11px] text-mute" title={hint}>{hint}</div>}
    </div>
  );
  return (
    <section aria-label={`Total de ${data.item.name}`} className="space-y-1.5">
      <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-3">
        {cell(`${data.item.name}: total na conta`, h.total.toLocaleString("pt-BR"), "no inventário + anunciados", "text-poke-gold")}
        {cell("No inventário", h.inventory.toLocaleString("pt-BR"), "na mochila agora")}
        {cell("Anunciados", h.known ? h.listed.toLocaleString("pt-BR") : "—", listedText(h.listed, h.guarded, h.known))}
      </div>
      {data.accounts
        .filter((a) => (account === "all" || a.id === Number(account.replace(/\D/g, ""))) && a.surplus > 0 && a.reason)
        .map((a) => (
          <p key={a.id} className="rounded-lg border border-poke-gold/40 bg-poke-gold/5 px-3 py-1.5 text-xs">
            <b className="text-poke-gold">{a.nick}: </b>
            {a.surplus} {a.surplus === 1 ? "sobra" : "sobram"} acima dos {a.guarded} guardados e {a.surplus === 1 ? "não foi anunciado" : "não foram anunciados"}: {a.reason}.
          </p>
        ))}
      {account === "all" && data.accounts.length > 1 && (
        <ul className="grid grid-cols-1 gap-1 text-xs text-mute sm:grid-cols-2">
          {data.accounts.map((a) => (
            <li key={a.id} className="flex min-w-0 items-baseline justify-between gap-2 rounded-lg border border-line px-2.5 py-1" title={`${a.inventory} no inventário + ${a.listed} anunciados`}>
              <span className="truncate">{a.nick}</span>
              <span className="tnum shrink-0 text-fg">
                <b>{a.total.toLocaleString("pt-BR")}</b> <span className="text-mute">= {a.inventory} + {listedText(a.listed, a.guarded, a.listedKnown)}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function ItemLogView({ account }: { account: string }) {
  const { data, error, refresh } = useItemLog(account);
  const [kind, setKind] = useState<ItemLogFilter>("all");
  const [search, setSearch] = useState("");
  const all = account === "all";
  const rows = useMemo(() => filterEntries(data?.entries ?? [], kind, search), [data, kind, search]);
  const count = (k: ItemLogKind) => (data?.entries ?? []).filter((e) => e.kind === k).length;

  return (
    <section className="space-y-3" aria-label="Histórico de itens">
      <TokenTotals account={account} />
      <div className="flex flex-wrap items-center gap-2">
        <div role="tablist" aria-label="Tipo de movimento" className="flex flex-wrap gap-1.5">
          {FILTERS.map((f) => (
            <button key={f.id} type="button" role="tab" aria-selected={kind === f.id} className="btn !py-1 text-xs" data-active={kind === f.id ? "true" : undefined} onClick={() => setKind(f.id)}>
              {f.label}
              {f.id !== "all" && <span className="tnum ml-1 text-mute">{count(f.id)}</span>}
            </button>
          ))}
        </div>
        <input className="field ml-auto w-44" type="search" placeholder="Buscar item" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Buscar item no histórico" />
        <button type="button" className="icon-btn" onClick={refresh} aria-label="Atualizar o histórico" title="Atualizar">
          <RefreshCw className="size-4" aria-hidden />
        </button>
      </div>

      <p className="text-xs text-mute">
        Mostra os itens que valem Gemas (Boss Token e fragmentos) e tudo o que a conta anunciou ou vendeu no Market. <b className="text-fg">Só o que caiu de abate</b> conta como drop da sessão: compra e
        devolução da loja aparecem aqui, mas não entram nos contadores do Dashboard.
      </p>

      {error && !data ? (
        <p className="card p-6 text-center text-sm text-poke-red">Não consegui ler o histórico: {error}</p>
      ) : !data ? (
        <p className="card p-6 text-center text-sm text-mute">Carregando o histórico…</p>
      ) : rows.length === 0 ? (
        <p className="card p-6 text-center text-sm text-mute">
          {data.entries.length === 0 ? "Ainda não há movimentos registrados. O histórico começa a ser gravado a partir de agora." : "Nada com esse filtro."}
        </p>
      ) : (
        <ul className="card divide-y divide-line overflow-hidden p-0" aria-live="polite">
          {rows.map((e) => {
            const style = KIND_STYLE[e.kind];
            return (
              <li key={e.id} className="grid grid-cols-[7.5rem_1fr] items-baseline gap-x-3 gap-y-0.5 px-3 py-2 text-sm sm:grid-cols-[8.5rem_8.5rem_1fr]">
                <time className="tnum text-xs text-mute" dateTime={new Date(e.ts * 1000).toISOString()}>
                  {stamp(e.ts)}
                </time>
                <b className={`text-xs font-semibold ${style.tone}`}>{data.labels[e.kind] ?? style.short}</b>
                <span className="col-span-2 min-w-0 sm:col-span-1">
                  <b className="tnum">{e.qty}×</b> {e.name}
                  {all && <span className="text-mute"> · {e.nick}</span>}
                  <span className="block text-xs text-mute">{e.text}</span>
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
