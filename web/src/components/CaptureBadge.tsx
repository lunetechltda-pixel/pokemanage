/** Contador de capturas do cartão, com a janelinha de ajuste no estilo do Auto-Coleção do jogo. */
import { useCallback, useRef, useState } from "react";
import { Settings2 } from "lucide-react";
import { Fit } from "@/components/Fit";
import { Popover } from "@/components/Popover";
import { BALLS, type BallColor, captureCount } from "@/lib/captureView";
import { setCaptureChoice, useCaptureChoice } from "@/lib/cardPrefs";
import { justDragged } from "@/lib/useCardOrder";
import type { AccountSnapshot } from "@/lib/types";

export function Ball({ color, className = "size-5" }: { color: BallColor; className?: string }) {
  const ball = BALLS.find((b) => b.id === color) ?? BALLS[0]!;
  return (
    <svg viewBox="0 0 24 24" aria-hidden className={`shrink-0 ${className}`}>
      <circle cx="12" cy="12" r="10" fill="#f4f6f6" stroke="#111" strokeWidth="2" />
      <path d="M2 12a10 10 0 0 1 20 0z" fill={ball.top} stroke="#111" strokeWidth="2" strokeLinejoin="round" />
      {color === "master" && <path d="M7 7.5l2.2 3 2.8-3 2.8 3 2.2-3" fill="none" stroke="#f4f6f6" strokeWidth="1.3" />}
      {color === "ultra" && <path d="M7.5 4.5v7M16.5 4.5v7" stroke={ball.band} strokeWidth="2.2" />}
      {color === "great" && <path d="M5 6l3 5M19 6l-3 5" stroke={ball.band} strokeWidth="2.2" />}
      <path d="M2 12h20" stroke={color === "shiny" ? ball.band : "#111"} strokeWidth="2" />
      <circle cx="12" cy="12" r="3.4" fill="#f4f6f6" stroke="#111" strokeWidth="2" />
    </svg>
  );
}

export function CaptureBadge({ acc, compact = false }: { acc: AccountSnapshot; compact?: boolean }) {
  const choice = useCaptureChoice(acc.id);
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const count = captureCount(acc.captured, "alerts");
  const label = `${count} capturas avisadas nesta sessão (as regras de Captura e avisos). Ver como funciona`;

  return (
    <>
      <button
        ref={anchor}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={label}
        title={label}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={() => !justDragged() && setOpen(!open)}
        className={`flex w-full min-w-0 items-center gap-2 border border-line bg-tile text-left transition-colors hover:border-poke-gold ${compact ? "h-7 rounded-full px-2" : "h-11 rounded-xl px-3"}`}
      >
        <Ball color={choice.ball} className={compact ? "size-4" : "size-6"} />
        {!compact && <span className="min-w-0 flex-1 truncate text-sm text-mute">Capturados na sessão: Meus avisos</span>}
        <b className={`tnum ${compact ? "min-w-0 flex-1 text-xs" : "w-20 rounded-full bg-poke-gold px-2 text-base font-extrabold leading-snug text-void"}`}>
          <Fit align="right">{count.toLocaleString("pt-BR")}</Fit>
        </b>
        {!compact && <Settings2 className="size-4 shrink-0 text-mute" aria-hidden />}
      </button>
      {open && (
        <Popover anchor={anchor} label="Contador de capturas" onClose={close}>
          <div className="w-72 p-1">
            <p className="mb-1.5 text-sm font-semibold">Contador de {acc.nick}</p>
            <p className="rounded-xl border border-line bg-tile px-3 py-2 text-xs text-mute">
              Conta só o que bate com as regras de <b className="text-fg">Automação, Captura e avisos</b> (espécie, P4+, Shiny e nota mínima): o mesmo que dispara o aviso no Discord.
              Total de capturas da sessão: <b className="tnum text-fg">{(acc.captured?.session ?? 0).toLocaleString("pt-BR")}</b>.
            </p>
            <a href="#automacao/captura" onClick={close} className="mt-2 block text-xs text-edge underline-offset-2 hover:underline">
              Mudar o que conta
            </a>
            <p className="mb-1.5 mt-3 text-sm font-semibold">Cor da pokébola</p>
            <div className="flex justify-between gap-1">
              {BALLS.map((b) => (
                <button
                  key={b.id}
                  type="button"
                  aria-label={b.label}
                  aria-pressed={choice.ball === b.id}
                  title={b.label}
                  onClick={() => setCaptureChoice(acc.id, { ...choice, ball: b.id })}
                  className={`flex size-11 items-center justify-center rounded-xl border-2 ${choice.ball === b.id ? "border-poke-gold bg-poke-gold/10" : "border-transparent bg-tile"}`}
                >
                  <Ball color={b.id} className="size-7" />
                </button>
              ))}
            </div>
          </div>
        </Popover>
      )}
    </>
  );
}
