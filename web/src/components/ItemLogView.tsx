/** Inventário > Histórico: quando o item caiu, foi anunciado, vendeu ou voltou da loja, com data, hora e motivo. */
import { RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";
import { KIND_STYLE, filterEntries, stamp, useItemLog, type ItemLogFilter, type ItemLogKind } from "@/lib/itemLog";

const FILTERS: { id: ItemLogFilter; label: string }[] = [
  { id: "all", label: "Tudo" },
  { id: "drop", label: "Drops" },
  { id: "anunciado", label: "Anunciados" },
  { id: "vendido", label: "Vendidos" },
  { id: "retornou", label: "Voltaram da loja" },
  { id: "comprado", label: "Comprados" },
  { id: "outro", label: "Sem abate" },
];

export function ItemLogView({ account }: { account: string }) {
  const { data, error, refresh } = useItemLog(account);
  const [kind, setKind] = useState<ItemLogFilter>("all");
  const [search, setSearch] = useState("");
  const all = account === "all";
  const rows = useMemo(() => filterEntries(data?.entries ?? [], kind, search), [data, kind, search]);
  const count = (k: ItemLogKind) => (data?.entries ?? []).filter((e) => e.kind === k).length;

  return (
    <section className="space-y-3" aria-label="Histórico de itens">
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
