/** Linha do tempo de 24 h da Torre e do Top Catch: uma por conta (contas com os mesmos horários dividem a linha). */
import { Castle, Fish, TriangleAlert } from "lucide-react";
import { useMemo } from "react";
import { Timeline24, type TimelineBar } from "@/components/Timeline24";
import type { ActivityData } from "@/lib/activities";
import { hhmm, lengthText, overlapPieces, towerFromWindow, topCatchFromWindow, topCatchSpan, topCatchWindow, towerMinutes, towerSpan, towerWindow, TOWER_JITTER_MAX, type Span } from "@/lib/timeline";

type Own = { hour: number; minute: number };

interface Group {
  key: string;
  accounts: string[];
  /** Horário da Torre trocado só nessas contas; null = o do perfil. */
  own: Own | null;
}

/** Contas com o mesmo horário da Torre ficam juntas numa linha só. */
export function groupAccounts(accounts: string[], times: Record<string, Own>): Group[] {
  const by = new Map<string, Group>();
  for (const a of accounts) {
    const own = times[a] ?? null;
    const key = own ? `${own.hour}:${own.minute}` : "perfil";
    const g = by.get(key) ?? { key, accounts: [], own };
    g.accounts.push(a);
    by.set(key, g);
  }
  return [...by.values()];
}

const clock = (n: number) => hhmm(n);

export function ActivityTimeline({ d, set, accounts, times, nickOf, preyActive }: {
  d: ActivityData;
  set: <K extends keyof ActivityData>(key: K, patch: Partial<ActivityData[K]>) => void;
  accounts: string[];
  times: Record<string, Own>;
  nickOf: (a: string) => string;
  /** Contas em que a Prey está ativa agora. */
  preyActive: string[];
}) {
  const groups = useMemo(() => (accounts.length ? groupAccounts(accounts, times) : [{ key: "perfil", accounts: [], own: null } as Group]), [accounts, times]);
  // "sempre" não tem horário: nada a desenhar nem a chocar com a Torre
  const topTimed = d.topCatch.on && d.topCatch.scheduleMode !== "always";
  const anyOn = d.tower.on || topTimed;
  const topW = topCatchWindow(d.topCatch);

  if (!anyOn) {
    return <p className="card p-4 text-sm text-mute">Ligue a Torre Diária ou o Top Catch para marcar os horários na linha do tempo de 24 h.</p>;
  }

  return (
    <section aria-label="Horários do dia" className="card space-y-4 p-4 sm:p-5">
      <header>
        <h2 className="text-base font-semibold">Horários do dia (24 h)</h2>
        <p className="text-sm text-mute">
          Arraste a barra para mudar o horário e as pontas para mudar a janela em que a atividade pode começar. A parte clara é o tempo que ela costuma ocupar. A faixa vermelha mostra onde duas atividades da mesma conta se encontram.
        </p>
      </header>
      {preyActive.length > 0 && (
        <p role="status" className="flex items-start gap-2 rounded-xl border border-poke-yellow/50 bg-poke-yellow/10 p-2.5 text-sm text-poke-yellow">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          <span>A Prey está ativa em {preyActive.map(nickOf).join(", ")}. Para mudar horários da Torre ou do Top Catch sem conflito, cancele a Prey antes (aba Prey, botão CANCELAR).</span>
        </p>
      )}
      {groups.map((g) => {
        const tower = { hour: g.own?.hour ?? d.tower.hour, minute: g.own?.minute ?? d.tower.minute, jitter: d.tower.jitter, target: d.tower.target };
        const bars: TimelineBar[] = [];
        if (d.tower.on) {
          bars.push({
            id: "tower",
            label: "Torre",
            tone: "tower",
            icon: Castle,
            span: towerWindow(tower),
            tail: towerMinutes(d.tower.target),
            editable: !g.own,
            minLen: 0,
            maxLen: TOWER_JITTER_MAX,
            endOnly: true,
            lockedBecause: g.own ? "Esta conta tem horário próprio da Torre (veja “Horário diferente em alguma conta”)." : undefined,
            onChange: (s: Span) => set("tower", towerFromWindow(s.start, s.len)),
          });
        }
        if (topTimed) {
          bars.push({
            id: "topcatch",
            label: "Top Catch",
            tone: "topcatch",
            icon: Fish,
            span: topW,
            tail: d.topCatch.durMax,
            editable: true,
            minLen: 0,
            onChange: (s: Span) => set("topCatch", topCatchFromWindow(s.start, s.len)),
          });
        }
        const clash = d.tower.on && topTimed ? overlapPieces(towerSpan(tower), topCatchSpan(d.topCatch)) : [];
        const towerEnd = towerSpan(tower);
        return (
          <div key={g.key} className="space-y-1.5">
            <p className="text-sm font-medium">{g.accounts.length ? g.accounts.map(nickOf).join(", ") : "Perfil"}</p>
            <Timeline24 label={`Linha do tempo de 24 horas: ${g.accounts.map(nickOf).join(", ") || "perfil"}`} bars={bars} clashIds={["tower", "topcatch"]} />
            <ul className="space-y-0.5 text-xs text-mute">
              {d.tower.on && (
                <li className="flex items-center gap-1.5">
                  <Castle className="size-3.5 text-teal-soft" aria-hidden />
                  Torre: começa entre <b className="tnum text-fg">{clock(towerWindow(tower).start)}</b> e <b className="tnum text-fg">{clock(towerWindow(tower).start + towerWindow(tower).len)}</b>, sobe até o andar {d.tower.target} (cerca de {lengthText(towerMinutes(d.tower.target))}) e ocupa a conta até {clock(towerEnd.start + towerEnd.len)}.
                </li>
              )}
              {topTimed && (
                <li className="flex items-center gap-1.5">
                  <Fish className="size-3.5 text-poke-yellow" aria-hidden />
                  Top Catch: começa entre <b className="tnum text-fg">{clock(topW.start)}</b> e <b className="tnum text-fg">{clock(topW.start + topW.len)}</b> (janela de {lengthText(topW.len)}), roda de {lengthText(d.topCatch.durMin)} a {lengthText(d.topCatch.durMax)}.
                </li>
              )}
            </ul>
            {clash.length > 0 && (
              <p role="alert" className="flex items-start gap-1.5 text-xs text-poke-red">
                <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
                Torre e Top Catch se encontram entre {clock(clash[0][0])} e {clock(clash[0][1])}. Arraste uma das barras para fora da faixa vermelha: o perfil não salva assim.
              </p>
            )}
          </div>
        );
      })}
    </section>
  );
}
