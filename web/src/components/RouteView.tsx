import { Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Switch } from "@/components/bossUi";
import { useHuntCatalog } from "@/lib/actions";
import { routeApi, validateSteps, type RouteData } from "@/lib/route";
import { useAccount, useAccountIds } from "@/lib/telemetry";
import { everyWhileVisible } from "@/lib/visible";

const errMsg = (e: unknown) => (e instanceof Error ? e.message : "Erro inesperado");
const prettySlug = (s: string) => s.replace(/[_-]+/g, " ").replace(/(^|\s)[a-z]/g, (c) => c.toUpperCase());

interface Draft {
  level: string;
  slug: string;
  done: boolean;
}
type Msg = { ok: boolean; text: string } | null;

const inputCls = "rounded-lg border border-line bg-tile px-2 py-1.5 text-sm text-fg outline-none focus:border-poke-gold";
const btnCls = "min-h-9 rounded-lg border border-line bg-tile px-3 py-1.5 text-sm font-bold hover:border-poke-gold disabled:opacity-50";

/** Poção por HP, Revive ao desmaiar e voltar à hunt: opções por conta, aplicadas na hora. */
function AutomationBox({ id, setMsg }: { id: string; setMsg: (m: Msg) => void }) {
  const acc = useAccount(id);
  const auto = acc?.automation;
  const [hp, setHp] = useState<number | null>(null); // % que o usuário está arrastando (null = vale o do jogo)
  const shown = hp ?? Math.round((auto?.hpLimiar ?? 0.4) * 100);

  // Só envia depois que o controle para de mexer (evita uma ordem por pixel arrastado).
  useEffect(() => {
    if (hp === null) return;
    const t = setTimeout(() => {
      routeApi
        .setAutomation(id, { hpLimiar: hp / 100 })
        .then(() => setHp(null))
        .catch((e) => {
          setHp(null);
          setMsg({ ok: false, text: errMsg(e) });
        });
    }, 600);
    return () => clearTimeout(t);
  }, [hp, id, setMsg]);

  const send = (patch: Parameters<typeof routeApi.setAutomation>[1]) =>
    routeApi.setAutomation(id, patch).catch((e) => setMsg({ ok: false, text: errMsg(e) }));

  return (
    <div className="space-y-2.5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-bold">Usar poção quando o HP estiver baixo</span>
        <Switch label="Usar poção por HP" on={!!auto?.autoPotion} onChange={(v) => void send({ autoPotion: v })} />
      </div>
      <label className="flex items-center gap-3 text-sm text-mute">
        <span className="w-24 shrink-0">HP até {shown}%</span>
        <input
          type="range"
          min={5}
          max={95}
          step={5}
          value={shown}
          aria-label="Limite de HP para usar poção"
          onChange={(e) => setHp(Number(e.target.value))}
          className="w-full accent-poke-gold"
        />
      </label>
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-bold">Usar Revive ao desmaiar</span>
        <Switch label="Revive ao desmaiar" on={!!auto?.autoRevive} onChange={(v) => void send({ autoRevive: v })} />
      </div>
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-bold">Voltar à hunt ao morrer ou resetar</span>
        <Switch
          label="Voltar à hunt"
          on={!!acc?.returnToHunt}
          onChange={(v) => void routeApi.setReturnToHunt(id, v).catch((e) => setMsg({ ok: false, text: errMsg(e) }))}
        />
      </div>
    </div>
  );
}

function AccountRoute({ id, others }: { id: string; others: string[] }) {
  const acc = useAccount(id);
  const { data: cat } = useHuntCatalog(id);
  const hunts = [...(cat?.hunts ?? [])].sort((a, b) => a.nivel - b.nivel);
  const [server, setServer] = useState<RouteData | null>(null);
  const [steps, setSteps] = useState<Draft[]>([]);
  const [enabled, setEnabled] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  const [copyTo, setCopyTo] = useState<string[]>([]);
  const dirtyRef = useRef(false);
  dirtyRef.current = dirty;

  const load = useCallback(
    () =>
      routeApi
        .get(id)
        .then((d) => {
          setServer(d);
          if (!dirtyRef.current) {
            setSteps(d.steps.map((s) => ({ level: String(s.level), slug: s.slug, done: s.done })));
            setEnabled(d.enabled);
          }
        })
        .catch(() => undefined),
    [id],
  );
  useEffect(() => {
    void load();
    return everyWhileVisible(() => void load(), 5000);
  }, [load]);

  const edit = (fn: (s: Draft[]) => Draft[]) => {
    setSteps(fn);
    setDirty(true);
    setMsg(null);
  };
  const parsed = () => steps.map((s) => ({ level: Number(s.level), slug: s.slug }));

  const save = async () => {
    const err = validateSteps(parsed());
    if (err) return setMsg({ ok: false, text: err });
    setBusy(true);
    try {
      await routeApi.save(id, enabled, parsed());
      setDirty(false);
      dirtyRef.current = false;
      setMsg({ ok: true, text: "Rota salva." });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    setBusy(true);
    try {
      const r = await routeApi.copy(id, copyTo);
      setMsg({ ok: true, text: `Rota copiada para ${r.copied} conta(s).` });
      setCopyTo([]);
    } catch (e) {
      setMsg({ ok: false, text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  const status = server?.status ?? acc?.route ?? null;
  const next = status?.next;

  return (
    <section className="card space-y-3 p-3 sm:p-4" aria-label={`Rota de ${acc?.nick ?? id}`}>
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-base font-extrabold">{acc?.nick ?? id}</h2>
        <span className="text-xs text-mute">
          Pokémon Nv. {server?.pokemonLevel ?? "—"} · conta Nv. {acc?.level ?? "—"}
        </span>
      </header>

      <div className="space-y-2 rounded-xl border border-line bg-tile/40 p-3">
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-sm font-extrabold uppercase tracking-wide">Rota de evolução</h3>
          <Switch
            label="Rota ligada"
            on={enabled}
            onChange={(v) => {
              setEnabled(v);
              setDirty(true);
              setMsg(null);
            }}
          />
        </div>
        {next && enabled && (
          <p className="text-xs text-mute">
            Próxima troca: Nv. {next.level} · {prettySlug(next.slug)}
            {next.remaining !== null && ` (faltam ${next.remaining})`}
          </p>
        )}
        {status?.blocked && <p className="text-xs font-bold text-poke-red">{status.blocked}</p>}

        <ol className="space-y-1.5">
          {steps.map((s, i) => (
            <li key={i} className={`flex flex-wrap items-center gap-2 ${s.done && !dirty ? "opacity-60" : ""}`}>
              <span className="text-xs text-mute">Nv.</span>
              <input
                type="number"
                min={1}
                inputMode="numeric"
                aria-label={`Nível do degrau ${i + 1}`}
                value={s.level}
                onChange={(e) => edit((d) => d.map((x, j) => (j === i ? { ...x, level: e.target.value, done: false } : x)))}
                className={`${inputCls} w-20 ${s.done && !dirty ? "line-through" : ""}`}
              />
              <select
                aria-label={`Hunt do degrau ${i + 1}`}
                value={s.slug}
                onChange={(e) => edit((d) => d.map((x, j) => (j === i ? { ...x, slug: e.target.value, done: false } : x)))}
                className={`${inputCls} min-w-0 flex-1 ${s.done && !dirty ? "line-through" : ""}`}
              >
                {!hunts.some((h) => h.slug === s.slug) && <option value={s.slug}>{prettySlug(s.slug)}</option>}
                {hunts.map((h) => (
                  <option key={h.slug} value={h.slug}>
                    {h.nome} (nv {h.nivel})
                  </option>
                ))}
              </select>
              {s.done && !dirty && <span className="text-xs text-mute">feito</span>}
              <button type="button" aria-label={`Remover degrau ${i + 1}`} className={btnCls} onClick={() => edit((d) => d.filter((_, j) => j !== i))}>
                <Trash2 size={14} />
              </button>
            </li>
          ))}
          {steps.length === 0 && <li className="text-xs text-mute">Nenhum degrau ainda. Adicione o primeiro.</li>}
        </ol>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className={btnCls}
            disabled={hunts.length === 0}
            onClick={() => {
              const last = Number(steps[steps.length - 1]?.level) || 0;
              edit((d) => [...d, { level: String(last + 1), slug: hunts[0]?.slug ?? "", done: false }]);
            }}
          >
            <Plus size={14} className="mr-1 inline" />
            Adicionar degrau
          </button>
          <button type="button" className={`${btnCls} border-poke-gold`} disabled={busy || !dirty} onClick={() => void save()}>
            Salvar rota
          </button>
          {hunts.length === 0 && <span className="text-xs text-mute">Esperando o jogo mandar as hunts desta conta…</span>}
        </div>

        {others.length > 0 && steps.length > 0 && !dirty && (
          <div className="flex flex-wrap items-center gap-2 border-t border-line pt-2 text-xs text-mute">
            <span>Copiar esta rota para:</span>
            {others.map((o) => (
              <CopyTarget key={o} id={o} checked={copyTo.includes(o)} onToggle={() => setCopyTo((c) => (c.includes(o) ? c.filter((x) => x !== o) : [...c, o]))} />
            ))}
            <button type="button" className={btnCls} disabled={busy || copyTo.length === 0} onClick={() => void copy()}>
              Copiar
            </button>
          </div>
        )}
      </div>

      <div className="rounded-xl border border-line bg-tile/40 p-3">
        <AutomationBox id={id} setMsg={setMsg} />
      </div>

      {msg && (
        <p role="status" className={`text-xs font-bold ${msg.ok ? "text-poke-green" : "text-poke-red"}`}>
          {msg.text}
        </p>
      )}
    </section>
  );
}

function CopyTarget({ id, checked, onToggle }: { id: string; checked: boolean; onToggle: () => void }) {
  const a = useAccount(id);
  return (
    <label className="flex items-center gap-1">
      <input type="checkbox" checked={checked} onChange={onToggle} className="accent-poke-gold" />
      {a?.nick ?? id}
    </label>
  );
}

/** Aba "Rotas": rota de evolução, poção por HP, Revive e voltar à hunt, conta por conta. */
export function RouteView() {
  const ids = useAccountIds();
  if (ids.length === 0) return <p className="card p-10 text-center text-mute">Aguardando dados das contas…</p>;
  return (
    <div className="grid grid-cols-1 gap-2.5 sm:gap-3 xl:grid-cols-2">
      {ids.map((id) => (
        <AccountRoute key={id} id={id} others={ids.filter((o) => o !== id)} />
      ))}
    </div>
  );
}
