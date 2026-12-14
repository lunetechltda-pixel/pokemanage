import { ScrollText } from "lucide-react";
import { useEffect, useState } from "react";
import { logsApi, type LogEvent } from "@/lib/logs";
import { everyWhileVisible } from "@/lib/visible";

const when = (ts: number) => new Date(ts).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** Log de execução ao vivo: tudo que as automações de todas as contas fizeram, do mais novo ao mais antigo. */
export function LogsBox() {
  const [events, setEvents] = useState<LogEvent[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [account, setAccount] = useState("all");
  const [source, setSource] = useState("all");

  useEffect(() => {
    let alive = true;
    const load = () =>
      logsApi.get().then(
        (r) => alive && (setEvents(r.events), setErr(null)),
        (e) => alive && setErr(e instanceof Error ? e.message : "Erro"),
      );
    void load();
    const stop = everyWhileVisible(() => void load(), 3000);
    return () => {
      alive = false;
      stop();
    };
  }, []);

  const all = events ?? [];
  const accounts = [...new Map(all.map((e) => [e.account, e.nick]))];
  const sources = [...new Set(all.map((e) => e.source))].sort();
  const shown = all.filter((e) => (account === "all" || e.account === account) && (source === "all" || e.source === source));
  const sel = "rounded-lg border border-line bg-tile px-2 py-1 text-xs text-fg";

  return (
    <section className="card space-y-2 p-3 sm:p-4" aria-label="Log de execução">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-1.5 text-base font-extrabold">
          <ScrollText size={16} className="text-poke-gold" aria-hidden /> Log de execução
        </h2>
        <div className="flex gap-2">
          <select aria-label="Filtrar por conta" value={account} onChange={(e) => setAccount(e.target.value)} className={sel}>
            <option value="all">Todas as contas</option>
            {accounts.map(([id, nick]) => (
              <option key={id} value={id}>{nick}</option>
            ))}
          </select>
          <select aria-label="Filtrar por automação" value={source} onChange={(e) => setSource(e.target.value)} className={sel}>
            <option value="all">Todas as automações</option>
            {sources.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </div>
      </div>
      {shown.length === 0 ? (
        <p className="text-xs text-mute">{events === null ? "Carregando…" : "Nada registrado desde que o app abriu."}</p>
      ) : (
        <ol className="max-h-64 space-y-1 overflow-y-auto text-xs">
          {shown.map((e, i) => (
            <li key={`${e.ts}-${e.account}-${i}`} className="flex flex-wrap gap-x-2">
              <span className="tnum text-mute">{when(e.ts)}</span>
              <b>{e.nick}</b>
              <span className="text-poke-gold">{e.source}</span>
              <span className="min-w-0 flex-1 basis-full sm:basis-0">{e.text}</span>
            </li>
          ))}
        </ol>
      )}
      {err && <p className="text-xs font-bold text-poke-red">{err}</p>}
    </section>
  );
}
