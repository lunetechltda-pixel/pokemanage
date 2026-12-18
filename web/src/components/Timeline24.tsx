/**
 * Linha do tempo de 24 h: cada atividade é uma barra que se arrasta (o meio move) e se estica (as pontas). A parte forte
 * da barra é a janela em que a atividade pode começar; a parte clara depois dela é o tempo que ela costuma ocupar. Onde
 * duas atividades da mesma conta se encontram aparece uma faixa vermelha, e arrastar para dentro dela é recusado.
 * O eixo começa em `origin` (minutos do relógio): 0 para o dia comum, 18:00 para o ciclo da Prey.
 */
import type { LucideIcon } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { DAY, STEP, clamp, drag, hhmm, overlapPieces, pieces, type Drag, type Span } from "@/lib/timeline";

export type BarTone = "tower" | "topcatch" | "prey";

export interface TimelineBar {
  id: string;
  /** Texto curto dentro da barra e nas dicas. */
  label: string;
  tone: BarTone;
  icon: LucideIcon;
  /** A janela em que a atividade pode começar, no eixo (0 a 1440 minutos desde `origin`). */
  span: Span;
  /** Tempo que ela ocupa depois da janela (a parte clara). */
  tail?: number;
  editable?: boolean;
  minLen?: number;
  maxLen?: number;
  /** Sem ponta para esticar: a barra só se move (o tamanho vem de outra regra). */
  moveOnly?: boolean;
  /** Só a ponta do fim estica (a Torre: o início é o horário, o fim é o atraso). */
  endOnly?: boolean;
  /** Dica de por que a barra não se mexe aqui. */
  lockedBecause?: string;
  onChange?: (span: Span) => void;
  onRemove?: () => void;
}

const TONE: Record<BarTone, { solid: string; soft: string; text: string }> = {
  tower: { solid: "bg-teal-mid", soft: "bg-teal-mid/25", text: "text-void" },
  topcatch: { solid: "bg-poke-yellow", soft: "bg-poke-yellow/25", text: "text-void" },
  prey: { solid: "bg-[#e8883a]", soft: "bg-[#e8883a]/25", text: "text-void" },
};

const pct = (minutes: number) => `${(clamp(minutes, 0, DAY) / DAY) * 100}%`;
const widthPct = (a: number, b: number) => `${(Math.max(0, b - a) / DAY) * 100}%`;
const occupied = (b: TimelineBar): Span => ({ start: b.span.start, len: b.span.len + (b.tail ?? 0) });

export function Timeline24({ label, bars, origin = 0, clashIds, hint }: {
  label: string;
  bars: TimelineBar[];
  /** Minuto do relógio em que o eixo começa. */
  origin?: number;
  /** Quais barras não podem se encontrar (o choque vira faixa vermelha e o arrasto para dentro dele é recusado). */
  clashIds?: string[];
  hint?: string;
}) {
  const track = useRef<HTMLDivElement>(null);
  const [refused, setRefused] = useState(false);
  useEffect(() => {
    if (!refused) return;
    const t = window.setTimeout(() => setRefused(false), 2500);
    return () => window.clearTimeout(t);
  }, [refused]);
  const live = useRef<{ id: string; mode: Drag; x0: number; from: Span; pointer: number } | null>(null);

  const reds = useMemo(() => {
    const group = bars.filter((b) => clashIds?.includes(b.id));
    const out: [number, number][] = [];
    for (let i = 0; i < group.length; i++) for (let j = i + 1; j < group.length; j++) out.push(...overlapPieces(occupied(group[i]), occupied(group[j])));
    return out;
  }, [bars, clashIds]);

  const wouldClash = (bar: TimelineBar, span: Span) => {
    if (!clashIds?.includes(bar.id)) return false;
    const now = { ...bar, span };
    return bars.some((o) => o.id !== bar.id && clashIds.includes(o.id) && overlapPieces(occupied(now), occupied(o)).length > 0);
  };

  const apply = (bar: TimelineBar, mode: Drag, from: Span, delta: number) => {
    const next = drag(mode, from, delta, { minLen: bar.minLen, maxLen: bar.maxLen });
    // Se a barra já está num choque, deixa mexer para sair dele; senão recusa o passo que a levaria para dentro de um.
    const stuck = wouldClash(bar, bar.span);
    if (next.start === bar.span.start && next.len === bar.span.len) return;
    if (!stuck && wouldClash(bar, next)) {
      setRefused(true);
      return;
    }
    bar.onChange?.(next);
  };

  const down = (e: React.PointerEvent, bar: TimelineBar, mode: Drag) => {
    if (!bar.editable || !bar.onChange) return;
    e.preventDefault();
    e.stopPropagation();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    live.current = { id: bar.id, mode, x0: e.clientX, from: bar.span, pointer: e.pointerId };
  };
  const move = (e: React.PointerEvent, bar: TimelineBar) => {
    const l = live.current;
    const w = track.current?.getBoundingClientRect().width;
    if (!l || l.id !== bar.id || l.pointer !== e.pointerId || !w) return;
    apply(bar, l.mode, l.from, ((e.clientX - l.x0) / w) * DAY);
  };
  const up = (e: React.PointerEvent) => {
    if (live.current?.pointer === e.pointerId) live.current = null;
  };

  const key = (e: React.KeyboardEvent, bar: TimelineBar) => {
    if (!bar.editable) return;
    if ((e.key === "Delete" || e.key === "Backspace") && bar.onRemove) {
      e.preventDefault();
      bar.onRemove();
      return;
    }
    const dir = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!dir) return;
    e.preventDefault();
    apply(bar, e.shiftKey && !bar.moveOnly ? "end" : "move", bar.span, dir * STEP);
  };

  const ticks = Array.from({ length: 9 }, (_, i) => i * 180);
  return (
    <div className="space-y-1.5">
      <div role="group" aria-label={label} className="relative">
        <div ref={track} className="relative h-20 select-none overflow-hidden rounded-xl border border-line bg-tile">
          {ticks.map((m) => (
            <span key={m} aria-hidden className="absolute inset-y-0 border-l border-line/70" style={{ left: pct(m) }} />
          ))}
          {reds.map(([a, b], i) => (
            <span key={`r${i}`} aria-hidden title="Horário ocupado por outra atividade desta conta" className="absolute inset-y-0 z-10 bg-poke-red/35 [background-image:repeating-linear-gradient(135deg,transparent_0_6px,rgba(217,128,128,.35)_6px_9px)]" style={{ left: pct(a), width: widthPct(a, b) }} />
          ))}
          {bars.map((bar, row) => {
            const t = TONE[bar.tone];
            const Icon = bar.icon;
            const win = pieces(bar.span);
            const tail = bar.tail ? pieces({ start: bar.span.start + bar.span.len, len: bar.tail }) : [];
            const lanes = bars.length > 1 ? 100 / Math.min(bars.length, 3) : 100;
            const top = bars.length > 1 ? `${(row % 3) * lanes}%` : "0%";
            const first = win[0];
            const narrow = bar.span.len < 90;
            const endAt = Math.min(DAY, bar.span.start + bar.span.len + (bar.tail ?? 0));
            const labelLeft = endAt > DAY * 0.72;
            return (
              <div key={bar.id} className="absolute inset-x-0" style={{ top, height: `${lanes}%` }}>
                {tail.map(([a, b], i) => (
                  <div
                    key={`t${i}`}
                    title={bar.lockedBecause ?? `${bar.label}: ocupa a conta até ${hhmm(origin + bar.span.start + bar.span.len + (bar.tail ?? 0))}`}
                    className={`absolute inset-y-1 flex items-center gap-1 overflow-hidden rounded-md px-1 text-[11px] font-semibold ${t.soft} ${bar.editable ? "cursor-grab touch-none active:cursor-grabbing" : ""}`}
                    style={{ left: pct(a), width: widthPct(a, b) }}
                    onPointerDown={(e) => down(e, bar, "move")}
                    onPointerMove={(e) => move(e, bar)}
                    onPointerUp={up}
                    onPointerCancel={up}
                  >
                  </div>
                ))}
                {narrow && first && (
                  <span
                    aria-hidden
                    className={`pointer-events-none absolute top-1/2 flex -translate-y-1/2 items-center gap-1 whitespace-nowrap text-[11px] font-semibold text-fg ${labelLeft ? "flex-row-reverse" : ""}`}
                    style={labelLeft ? { right: `calc(100% - ${pct(first[0])} + 10px)` } : { left: `calc(${pct(endAt)} + 6px)` }}
                  >
                    <Icon className="size-3.5 shrink-0" />
                    {bar.label}
                  </span>
                )}
                {win.map(([a, b], i) => (
                  <div
                    key={`w${i}`}
                    role={i === 0 ? "slider" : undefined}
                    tabIndex={i === 0 && bar.editable ? 0 : undefined}
                    aria-label={`${bar.label}, janela de início`}
                    aria-valuemin={0}
                    aria-valuemax={DAY}
                    aria-valuenow={bar.span.start}
                    aria-valuetext={`${hhmm(origin + bar.span.start)} a ${hhmm(origin + bar.span.start + bar.span.len)}`}
                    title={bar.lockedBecause ?? `${bar.label}: começa entre ${hhmm(origin + bar.span.start)} e ${hhmm(origin + bar.span.start + bar.span.len)}`}
                    className={`absolute inset-y-1 flex min-w-[14px] items-center gap-1 overflow-hidden rounded-md px-1 text-[11px] font-bold outline-none ${t.solid} ${t.text} ${bar.editable ? "cursor-grab touch-none focus-visible:ring-2 focus-visible:ring-fg active:cursor-grabbing" : "opacity-80"}`}
                    style={{ left: pct(a), width: widthPct(a, b) }}
                    onPointerDown={(e) => down(e, bar, "move")}
                    onPointerMove={(e) => move(e, bar)}
                    onPointerUp={up}
                    onPointerCancel={up}
                    onKeyDown={(e) => key(e, bar)}
                  >
                    {i === 0 && !narrow && <Icon className="size-3.5 shrink-0" aria-hidden />}
                    {i === 0 && !narrow && <span className="truncate">{bar.label}</span>}
                  </div>
                ))}
                {bar.editable && !bar.moveOnly && first && (
                  <>
                    {!bar.endOnly && <span
                      aria-hidden
                      className="absolute inset-y-0.5 z-20 w-2 cursor-ew-resize touch-none rounded-sm bg-fg/80"
                      style={{ left: `calc(${pct(first[0])} - 2px)` }}
                      onPointerDown={(e) => down(e, bar, "start")}
                      onPointerMove={(e) => move(e, bar)}
                      onPointerUp={up}
                      onPointerCancel={up}
                    />}
                    <span
                      aria-hidden
                      className="absolute inset-y-0.5 z-20 w-2 cursor-ew-resize touch-none rounded-sm bg-fg/80"
                      style={{ left: `calc(${pct(bar.span.start + bar.span.len)} - 6px)` }}
                      onPointerDown={(e) => down(e, bar, "end")}
                      onPointerMove={(e) => move(e, bar)}
                      onPointerUp={up}
                      onPointerCancel={up}
                    />
                  </>
                )}
              </div>
            );
          })}
        </div>
        <div aria-hidden className="relative mt-0.5 h-4 text-[10px] text-mute">
          {ticks.map((m, i) => (
            <span key={m} className="tnum absolute -translate-x-1/2" style={{ left: pct(m), ...(i === 0 ? { transform: "none" } : i === ticks.length - 1 ? { transform: "translateX(-100%)" } : {}) }}>
              {hhmm(origin + m)}
            </span>
          ))}
        </div>
      </div>
      {refused && (
        <p role="alert" className="text-xs font-semibold text-poke-red">
          Esse horário já está ocupado por outra atividade desta conta. Arraste para fora da faixa vermelha.
        </p>
      )}
      {hint && <p className="text-xs text-mute">{hint}</p>}
    </div>
  );
}
