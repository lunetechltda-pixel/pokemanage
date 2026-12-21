/** Agenda da Prey: linha do tempo do ciclo (18:00 a 18:00) e as duas regras de prioridade. O botão redondo de Lançar, o
 *  único da aba, é desenhado no topo dela (em `ballSlot`). */
import { Castle, Crosshair, Fish, Plus, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import { CopyToAll } from "@/components/CopyToAll";
import { Timeline24, type TimelineBar } from "@/components/Timeline24";
import { Notice, errorText } from "@/components/form";
import { topCatchApi, type TopCatchCard } from "@/lib/activities";
import { towerRaidApi, type TowerRaidData } from "@/lib/towerRaid";
import { useAccountIds } from "@/lib/telemetry";
import { preyApi, type PreyData, type PreyWindow } from "@/lib/prey";
import { PREY_ORIGIN, hhmm, lengthText, toPreyAxis, topCatchWindow, towerMinutes, towerWindow, type Span } from "@/lib/timeline";

interface Draft {
  windows: PreyWindow[];
  noTopCatch: boolean;
  noTower: boolean;
}

const same = (a: Draft, b: Draft) => JSON.stringify(a) === JSON.stringify(b);
const dayWord = (ms: number) => new Date(ms).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
const range = (w: PreyWindow) => `${hhmm(PREY_ORIGIN + w.from)} às ${hhmm(PREY_ORIGIN + w.to)}`;

/** O primeiro intervalo livre de 1 h (de meia em meia hora) no ciclo, ou null se não couber. */
function freeHour(windows: PreyWindow[]): PreyWindow | null {
  for (let from = 0; from + 60 <= 1440; from += 30) {
    if (!windows.some((w) => from < w.to && w.from < from + 60)) return { from, to: from + 60 };
  }
  return null;
}

/** O botão de lançamento: uma Pokébola grande. Lançar ativa; depois vira CANCELAR. */
function LaunchBall({ armed, busy, disabled, onClick }: { armed: boolean; busy: boolean; disabled: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={armed}
      aria-label={armed ? "Cancelar a Prey" : "Lançar a Prey"}
      disabled={busy || disabled}
      onClick={onClick}
      className="group relative size-24 shrink-0 rounded-full outline-none transition-transform enabled:hover:scale-105 enabled:active:scale-95 focus-visible:ring-4 focus-visible:ring-fg/60 disabled:cursor-not-allowed disabled:opacity-50"
    >
      <svg viewBox="0 0 100 100" className="size-full drop-shadow-[0_6px_14px_rgba(0,0,0,.45)]" aria-hidden>
        <defs>
          <clipPath id="ball-top"><rect x="0" y="0" width="100" height="50" /></clipPath>
          <clipPath id="ball-bottom"><rect x="0" y="50" width="100" height="50" /></clipPath>
        </defs>
        <circle cx="50" cy="50" r="47" fill={armed ? "#59666a" : "#e8883a"} clipPath="url(#ball-top)" />
        <circle cx="50" cy="50" r="47" fill="#eef3f2" clipPath="url(#ball-bottom)" />
        <circle cx="50" cy="50" r="47" fill="none" stroke="#10181a" strokeWidth="4" />
        <rect x="3" y="46" width="94" height="8" fill="#10181a" />
        <circle cx="50" cy="50" r="23" fill="#10181a" />
        <circle cx="50" cy="50" r="18.5" fill={armed ? "#fbe3e0" : "#ffffff"} />
        <text x="50" y="50" textAnchor="middle" dominantBaseline="central" fontSize={armed ? 6.2 : 11} fontWeight="800" fill="#10181a" fontFamily="Inter, Roboto, Arial, sans-serif">
          {armed ? "CANCELAR" : "PREY"}
        </text>
      </svg>
    </button>
  );
}

export function PreySchedule({ acc, data, onData, inTower, ballSlot }: { acc: string; data: PreyData; onData: (d: PreyData) => void; inTower: boolean; ballSlot: HTMLElement | null }) {
  const s = data.schedule;
  const others = useAccountIds().filter((id) => id !== acc);
  const [plans, setPlans] = useState<{ tower?: TowerRaidData; topCatch?: TopCatchCard }>({});
  useEffect(() => {
    setPlans({});
    towerRaidApi.get(acc).then((tower) => setPlans((p) => ({ ...p, tower })), () => {});
    topCatchApi.card(acc).then((topCatch) => setPlans((p) => ({ ...p, topCatch })), () => {});
  }, [acc]);
  const saved = useMemo<Draft>(() => ({ windows: s.windows, noTopCatch: s.noTopCatch, noTower: s.noTower }), [s.windows, s.noTopCatch, s.noTower]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    setDraft(null);
    setMsg(null);
  }, [acc]);
  const cur = draft ?? saved;
  const dirty = draft != null && !same(draft, saved);
  const edit = (patch: Partial<Draft>) => {
    setMsg(null);
    setDraft({ ...cur, ...patch });
  };
  const setWindow = (i: number, span: Span) => edit({ windows: cur.windows.map((w, k) => (k === i ? { from: span.start, to: span.start + span.len } : w)) });

  // A Torre e o Top Catch desta conta (configurados na aba Atividades).
  const bands = useMemo(() => {
    const out: TimelineBar[] = [];
    const { tower, topCatch } = plans;
    if (tower?.tower) {
      const w = towerWindow(tower);
      out.push({ id: "tower", label: "Torre", tone: "tower", icon: Castle, span: { start: toPreyAxis(w.start), len: w.len }, tail: towerMinutes(tower.target), lockedBecause: "Torre desta conta (muda na aba Atividades)" });
    }
    if (topCatch?.on && topCatch.scheduleMode !== "always") {
      const w = topCatchWindow(topCatch);
      out.push({ id: "topcatch", label: "Top Catch", tone: "topcatch", icon: Fish, span: { start: toPreyAxis(w.start), len: w.len }, tail: topCatch.durMax, lockedBecause: "Top Catch desta conta (muda na aba Atividades)" });
    }
    return out;
  }, [plans]);

  const bars: TimelineBar[] = [
    ...cur.windows.map((w, i): TimelineBar => ({
      id: `w${i}`, label: "Prey", tone: "prey", icon: Crosshair, span: { start: w.from, len: w.to - w.from },
      editable: true, minLen: 15, onChange: (sp) => setWindow(i, sp),
      onRemove: () => edit({ windows: cur.windows.filter((_, k) => k !== i) }),
    })),
    ...bands,
  ];

  const save = async (): Promise<PreyData | null> => {
    const r = await preyApi.saveSchedule(acc, { windows: cur.windows, noTopCatch: cur.noTopCatch, noTower: cur.noTower, card: s.card });
    onData(r.prey);
    setDraft(null);
    return r.prey;
  };
  const keepBack = async (back: boolean) => {
    const r = await preyApi.saveSchedule(acc, { windows: s.windows, noTopCatch: s.noTopCatch, noTower: s.noTower, card: s.card, back });
    onData(r.prey);
    return r.prey;
  };
  const run = async (action: () => Promise<PreyData | null>, done: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await action();
      setMsg({ ok: true, text: done });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const toggleBall = () =>
    run(async () => {
      if (active) {
        const r = await preyApi.cancel(acc);
        onData(r.prey);
        return r.prey;
      }
      if (dirty) await save();
      const r = await preyApi.launch(acc);
      onData(r.prey);
      return r.prey;
    }, active ? "Prey cancelada. A conta voltou à estratégia." : cur.windows.length ? "Prey lançada: a conta caça nos horários marcados." : "Prey lançada: a conta caça a Prey agora.");

  const start = new Date(s.cycleStart);
  const end = new Date(s.cycleStart + 86_400_000);
  const free = freeHour(cur.windows);
  // "Ativa": lançada pela agenda ou caçando agora (também quando foi ligada à mão numa cartela).
  const active = s.armed || !!data.hunting?.on;
  // Só há o que lançar depois de escolhido o Pokémon de uma cartela, numa hunt liberada para a conta.
  const hasTarget = data.cards.some((c, i) => i < data.unlocked && c?.pk != null && !!c.hunt?.allowed);
  const inside = active && (s.inWindow || !s.armed);

  return (
    <section aria-label="Agenda da Prey" className="card space-y-4 p-4 sm:p-5">
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold">Agenda da Prey</h2>
          <p className="text-sm text-mute">O ciclo da Prey vai das 18h de um dia às 18h do seguinte. Marque os horários em que a conta deve caçar; pode editar e salvar mesmo com a Prey desativada.</p>
        </div>
        <span className="tnum text-xs text-mute">18h dia {dayWord(start.getTime())} → 18h dia {dayWord(end.getTime())}</span>
      </header>

      <Timeline24 label="Linha do tempo da Prey, de 18:00 a 18:00" origin={PREY_ORIGIN} bars={bars} clashIds={cur.windows.map((_, i) => `w${i}`)} hint="Arraste uma barra de Prey para mover e as pontas para esticar. As faixas da Torre e do Top Catch desta conta aparecem aqui para você não marcar a Prey em cima delas." />

      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className="btn" disabled={!free || cur.windows.length >= 6} onClick={() => free && edit({ windows: [...cur.windows, free].sort((a, b) => a.from - b.from) })}>
          <Plus className="size-4" aria-hidden /> Adicionar horário
        </button>
        {cur.windows.length === 0 ? (
          <span className="text-xs text-mute">Sem horário marcado: ao lançar, a Prey roda o ciclo inteiro.</span>
        ) : (
          <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
            {cur.windows.map((w, i) => (
              <li key={`${w.from}-${i}`} className="tnum inline-flex items-center gap-1.5 rounded-full border border-[#e8883a]/60 bg-[#e8883a]/10 py-0.5 pl-3 pr-1 text-xs">
                {range(w)} <span className="text-mute">({lengthText(w.to - w.from)})</span>
                <button type="button" aria-label={`Remover o horário ${range(w)}`} className="flex size-5 items-center justify-center rounded-full hover:bg-poke-red hover:text-void" onClick={() => edit({ windows: cur.windows.filter((_, k) => k !== i) })}>
                  <X className="size-3" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="space-y-1.5">
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-[#e8883a]" checked={cur.noTopCatch} onChange={(e) => edit({ noTopCatch: e.target.checked })} />
          <span>Não fazer Top Catch enquanto Prey estiver ativo <span className="block text-xs text-mute">Desmarcado, o Top Catch passa na frente e a Prey espera a run acabar.</span></span>
        </label>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-[#e8883a]" checked={cur.noTower} onChange={(e) => edit({ noTower: e.target.checked })} />
          <span>Não fazer Torre enquanto Prey estiver ativo <span className="block text-xs text-mute">Marcado, a Torre espera a Prey acabar para entrar.</span></span>
        </label>
      </div>

      <div className="flex flex-wrap items-start gap-2 border-t border-line pt-4">
        <button type="button" className="btn-primary" disabled={busy || !dirty} onClick={() => void run(save, "Horários e regras salvos.")}>
          {dirty ? "Salvar horários e regras" : "Horários salvos"}
        </button>
        <CopyToAll
          others={others}
          what="os horários e as regras"
          run={async (other) => {
            // cada conta mantém a cartela que ela mesma escolheu
            const card = (await preyApi.view(other)).prey.schedule.card;
            await preyApi.saveSchedule(other, { windows: cur.windows, noTopCatch: cur.noTopCatch, noTower: cur.noTower, card, back: s.back });
          }}
        />
        {dirty && <span className="text-xs text-poke-yellow">Alterações não salvas</span>}
        {active && bands.length > 0 && <span className="text-xs text-poke-yellow">Para mudar horários da Torre ou do Top Catch desta conta sem conflito, cancele a Prey primeiro.</span>}
      </div>
      {ballSlot &&
        createPortal(
          <div className="card flex flex-col items-center gap-2 p-4 text-center text-sm">
            {active || hasTarget ? (
              <LaunchBall armed={active} busy={busy} disabled={inTower && !active} onClick={() => void toggleBall()} />
            ) : (
              <p className="rounded-xl border border-dashed border-line px-4 py-3 text-sm">Escolha o Pokémon numa cartela acima para liberar o botão de lançar.</p>
            )}
            <h2 className="text-base font-extrabold">Caçar Prey (Prioridade Máxima)</h2>
            <p className="font-semibold">{active ? (inside ? "Prey ativa: caçando agora" : "Prey lançada, esperando o próximo horário") : "Prey desativada"}</p>
            <p className="max-w-prose text-xs text-mute">
              {active ? "Aperte CANCELAR para soltar a conta e voltar à estratégia." : "Aperte para lançar: a conta caça a cartela marcada (sem marcar, a de mais estrelas) nos horários da agenda."}
            </p>
            {inTower && !active && <p className="text-xs text-poke-yellow">Pokémon na Torre: a Prey só lança quando ela acabar.</p>}
            <label className="flex items-center gap-2 text-xs text-mute">
              <input type="checkbox" className="size-4 shrink-0 accent-[#2EEBC8]" checked={s.back !== false} disabled={busy} onChange={(e) => void run(() => keepBack(e.target.checked), "Preferência salva.")} />
              Ao concluir ou trocar a Prey, voltar ao Perfil de Estratégia padrão
            </label>
            {msg && <Notice msg={msg} />}
          </div>,
          ballSlot,
        )}
    </section>
  );
}
