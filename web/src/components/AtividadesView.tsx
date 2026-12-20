/** Aba Atividades: a Torre diária e o Top Catch de cada conta, cada um com os seus horários. */
import { Castle, Copy, Fish, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountBar, AccountPanel } from "@/components/AccountBar";
import { ActivityTimeline } from "@/components/ActivityTimeline";
import { Switch } from "@/components/bossUi";
import { Labeled, Notice, NumberField, errorText } from "@/components/form";
import { SlidePill } from "@/components/SlidePill";
import { PokemonSprite } from "@/components/Sprites";
import { TopCatchFields, TopCatchSchedule } from "@/components/TowerExtras";
import { TowerAccount, useTower } from "@/components/TowerView";
import { topCatchApi, type TopCatchCard, type TopCatchCfg } from "@/lib/activities";
import { useAccountIds, useAccountsMap } from "@/lib/telemetry";
import { towerRaidApi, type Shortage, type TowerFloorsPatch, type TowerRaidData } from "@/lib/towerRaid";
import { everyWhileVisible } from "@/lib/visible";

type Page = "torre" | "topcatch";
const readPage = (): Page => (location.hash.startsWith("#atividades/topcatch") ? "topcatch" : "torre");
const SAVE_DELAY_MS = 600;

const SHORTAGES: { id: Shortage; label: string }[] = [
  { id: "max", label: "Fazer o maior andar que os tokens pagarem" },
  { id: "buy", label: "Comprar o token mais barato no Market (ouro)" },
  { id: "skip", label: "Não entrar na Torre" },
];

/** O Top Catch de uma conta: lê, deixa editar na hora e grava logo depois. */
function useTopCatch(acc: string) {
  const [data, setData] = useState<TopCatchCard | null>(null);
  const [error, setError] = useState("");
  const pending = useRef<{ patch: Partial<TopCatchCfg>; timer: number } | null>(null);

  const flush = useCallback(() => {
    const p = pending.current;
    if (!p) return;
    pending.current = null;
    window.clearTimeout(p.timer);
    topCatchApi.patch(acc, p.patch).then(
      (r) => {
        setError("");
        if (!pending.current) setData(r);
      },
      (e) => {
        setError(errorText(e, "Não consegui salvar o Top Catch."));
        topCatchApi.card(acc).then(setData, () => {});
      },
    );
  }, [acc]);

  const load = useCallback(() => {
    topCatchApi.card(acc).then(
      (r) => {
        if (!pending.current) setData(r);
      },
      (e) => setError(errorText(e, "Não consegui ler o Top Catch.")),
    );
  }, [acc]);

  useEffect(() => {
    load();
    const stop = everyWhileVisible(load, 5000);
    return () => {
      stop();
      flush();
    };
  }, [load, flush]);

  const save = useCallback(
    (patch: Partial<TopCatchCfg>) => {
      if (pending.current) window.clearTimeout(pending.current.timer);
      pending.current = { patch: { ...pending.current?.patch, ...patch }, timer: window.setTimeout(flush, SAVE_DELAY_MS) };
      setData((d) => (d ? { ...d, ...patch } : d));
    },
    [flush],
  );
  return { data, error, save };
}

/** "Usar em todas as contas": repete nas outras o que está marcado nesta. */
function CopyToAll({ others, label, run }: { others: string[]; label: string; run: (accId: string) => Promise<unknown> }) {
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
      <button type="button" className="btn" disabled={busy} onClick={() => void go()}>
        <Copy className="size-4" aria-hidden /> {busy ? "Aplicando…" : label}
      </button>
      <Notice msg={msg} />
    </div>
  );
}

const towerSchedule = (d: TowerRaidData) => ({ tower: d.tower, target: d.target, hour: d.hour, minute: d.minute, jitter: d.jitter, onShortage: d.onShortage, maxTokenPrice: d.maxTokenPrice });

function Plans({ acc, page, others }: { acc: string; page: Page; others: string[] }) {
  const info = useAccountsMap()[acc];
  const nick = info?.nick ?? acc;
  const tower = useTower(acc);
  const top = useTopCatch(acc);
  const t = tower.data;
  const c = top.data;
  const error = tower.error || top.error;

  if (!t || !c) return <p className="p-6 text-center text-sm text-mute">{error ? `A conta precisa estar ligada. ${error}` : "Carregando…"}</p>;

  const timeline = (
    <ActivityTimeline
      nick={nick}
      preyActive={!!info?.prey}
      d={{ tower: { on: t.tower, target: t.target, hour: t.hour, minute: t.minute, jitter: t.jitter }, topCatch: c }}
      set={(key, patch) => (key === "tower" ? tower.save(patch as TowerFloorsPatch) : top.save(patch as Partial<TopCatchCfg>))}
    />
  );

  return (
    <>
      <Notice msg={error ? { ok: false, text: error } : null} />
      {page === "torre" ? (
        <>
          <TowerAccount acc={acc} data={t} save={tower.save}>
            {timeline}
            <div className="card grid gap-3 p-3 sm:grid-cols-2 sm:p-4">
              <Labeled label="Se faltar Boss Token">
                <select className="field w-full" value={t.onShortage} onChange={(e) => tower.save({ onShortage: e.target.value as Shortage, ...(e.target.value === "buy" && t.maxTokenPrice < 1 ? { maxTokenPrice: 1000 } : {}) })}>
                  {SHORTAGES.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </Labeled>
              {t.onShortage === "buy" && (
                <Labeled label="Máximo em ouro por token">
                  <NumberField className="w-full" value={t.maxTokenPrice} step={1000} onChange={(maxTokenPrice) => tower.save({ maxTokenPrice })} />
                </Labeled>
              )}
            </div>
          </TowerAccount>
          <CopyToAll others={others} label="Usar horário, andar e liga/desliga em todas as contas" run={(a) => towerRaidApi.patch(a, towerSchedule(t))} />
        </>
      ) : (
        <>
          <div className="card space-y-3 p-3 sm:p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-sm font-semibold">Fazer o Top Catch sozinho</p>
                <p className="text-xs text-mute">
                  {c.running ? "Run em andamento." : c.on ? "Ligado." : "Desligado."}
                  {c.week ? <span className="tnum"> Semana: {c.week.done}/{c.week.total} espécies capturadas.</span> : null}
                </p>
              </div>
              <Switch label={`Top Catch de ${nick}`} on={c.on} onChange={(on) => top.save({ on })} />
            </div>
            {c.conflict && (
              <p role="alert" className="flex items-start gap-1.5 text-xs text-poke-yellow">
                <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {c.conflict}
              </p>
            )}
            <TopCatchSchedule cfg={c} onChange={top.save} />
          </div>
          {timeline}
          <details className="card p-3 sm:p-4" open={!!c.missing}>
            <summary className="cursor-pointer text-sm font-semibold">
              Faltam nesta semana: <span className="tnum">{c.pending?.length ?? 0}</span> espécies
            </summary>
            <p className="mt-1 text-xs text-mute">Contam as capturas que o app viu desde domingo.</p>
            <ul className="m-0 mt-2 grid max-h-72 list-none grid-cols-[repeat(auto-fill,minmax(4.5rem,1fr))] gap-1.5 overflow-y-auto p-0.5">
              {c.pending?.map((s) => (
                <li key={s.name} className="flex flex-col items-center rounded-lg border border-line bg-tile px-1 py-1" title={s.name}>
                  <PokemonSprite species={s.id} size={40} />
                  <span className="w-full truncate text-center text-[11px]">{s.name}</span>
                </li>
              ))}
            </ul>
          </details>
          <div className="card p-3 sm:p-4">
            <TopCatchFields cfg={c} onChange={top.save} accounts={[acc]} nickOf={() => nick} />
          </div>
          <CopyToAll others={others} label="Usar esta lista e este horário em todas as contas" run={(a) => topCatchApi.patch(a, topConfig(c))} />
          {!!c.log?.length && (
            <details className="card p-3">
              <summary className="cursor-pointer text-sm font-medium">Registro do Top Catch</summary>
              <ul className="mt-2 space-y-1 text-xs text-mute">
                {[...c.log].reverse().map((l, i) => (
                  <li key={`${l.ts}:${i}`}>
                    <span className="tnum">{new Date(l.ts).toLocaleTimeString("pt-BR")}</span> {l.text}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </>
      )}
    </>
  );
}

/** Só a configuração (o que vai para outra conta), sem o estado da run. */
const topConfig = ({ conflict: _c, running: _r, week: _w, log: _l, pending: _n, ...cfg }: TopCatchCard): Partial<TopCatchCfg> => {
  const { plan: _p, rates: _rt, ...rest } = cfg as typeof cfg & { plan?: unknown; rates?: unknown };
  return rest;
};

export function AtividadesView() {
  const [page, setPage] = useState<Page>(readPage);
  useEffect(() => {
    const on = () => setPage(readPage());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const ids = useAccountIds();
  const [picked, setPicked] = useState("");
  const acc = ids.includes(picked) ? picked : (ids[0] ?? "");

  if (!acc) return <p className="card p-10 text-center text-mute">Aguardando as contas… Para adicionar uma, abra Configurações.</p>;
  return (
    <div className="space-y-2">
      <SlidePill
        label="Atividade"
        options={[
          { id: "torre", name: "Torre", label: <span className="flex items-center gap-1.5"><Castle className="size-4" aria-hidden /> Torre</span> },
          { id: "topcatch", name: "Top Catch", label: <span className="flex items-center gap-1.5"><Fish className="size-4" aria-hidden /> Top Catch</span> },
        ]}
        value={page}
        onChange={(v) => {
          location.hash = v === "topcatch" ? "atividades/topcatch" : "atividades";
          setPage(v);
        }}
        layout="flex w-fit gap-1"
        item="rounded-full px-4 py-1.5 text-sm font-semibold"
      />
      <div>
        <AccountBar value={acc} onChange={setPicked} label="Conta" className="acc-tabs-top" />
        <AccountPanel account={acc} className="space-y-3">
          <Plans key={acc} acc={acc} page={page} others={ids.filter((i) => i !== acc)} />
        </AccountPanel>
      </div>
    </div>
  );
}
