/** Contador de capturas do cartão: uma célula pequena, do tamanho das de Boss Token / Chave / Shiny Stone.
 *  Clicar leva para Automação > Captura e avisos (onde se escolhe o que conta). A cor da pokébola muda na engrenagem. */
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

/** Abre Automação > Captura e avisos. */
export const goToCaptureRules = () => {
  location.hash = "automacao/captura";
};

/** `tile`: célula da grade de drops (ícone, número e nome curto). `compact`: faixa fina do cartão minimizado.
 *  Sem nenhum dos dois: a linha do cartão expandido, com a engrenagem da cor. */
export function CaptureBadge({ acc, compact = false, tile = false }: { acc: AccountSnapshot; compact?: boolean; tile?: boolean }) {
  const choice = useCaptureChoice(acc.id);
  const gear = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const count = captureCount(acc.captured, "alerts");
  const label = `${count} capturas avisadas nesta sessão, pelas regras de Captura e avisos. Abrir Captura e avisos`;
  const go = () => {
    if (!justDragged()) goToCaptureRules();
  };

  if (tile) {
    return (
      <button
        type="button"
        aria-label={label}
        title={label}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={go}
        className="flex h-11 w-full min-w-0 items-center gap-1.5 rounded-xl border border-line bg-tile pl-1 pr-2 text-left transition-colors hover:border-poke-gold"
      >
        <span className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-[#46575a] bg-[#e6edec]/[0.1]" aria-hidden>
          <Ball color={choice.ball} className="size-5" />
        </span>
        <span className="min-w-0 flex-1 leading-none">
          <span className="tnum block text-base font-semibold text-poke-gold">{count.toLocaleString("pt-BR")}</span>
          <span className="mt-0.5 block truncate text-[10px] text-mute">Capturas</span>
        </span>
      </button>
    );
  }

  return (
    <>
      <div className={`flex w-full min-w-0 items-center border border-line bg-tile transition-colors hover:border-poke-gold ${compact ? "h-7 rounded-full" : "h-9 rounded-xl"}`}>
        <button
          type="button"
          aria-label={label}
          title={label}
          onPointerDown={(e) => e.stopPropagation()}
          onClick={go}
          className={`flex h-full min-w-0 flex-1 items-center gap-2 text-left ${compact ? "px-2" : "px-2.5"}`}
        >
          <Ball color={choice.ball} className={compact ? "size-4" : "size-5"} />
          {!compact && <span className="min-w-0 flex-1 truncate text-xs text-mute">Capturas avisadas na sessão</span>}
          <b className={`tnum ${compact ? "min-w-0 flex-1 text-xs" : "w-16 rounded-full bg-poke-gold px-2 text-sm font-extrabold leading-snug text-void"}`}>
            <Fit align="right">{count.toLocaleString("pt-BR")}</Fit>
          </b>
        </button>
        {!compact && (
          <button
            ref={gear}
            type="button"
            aria-haspopup="dialog"
            aria-expanded={open}
            aria-label="Cor da pokébola"
            title="Cor da pokébola"
            onPointerDown={(e) => e.stopPropagation()}
            onClick={() => !justDragged() && setOpen(!open)}
            className="flex h-full w-8 shrink-0 items-center justify-center text-mute hover:text-fg"
          >
            <Settings2 className="size-4" aria-hidden />
          </button>
        )}
      </div>
      {open && (
        <Popover anchor={gear} label="Cor da pokébola" onClose={close}>
          <div className="w-64 p-1">
            <p className="mb-1 text-sm font-semibold">Cor da pokébola de {acc.nick}</p>
            <p className="mb-2 text-xs text-mute">
              O número conta só o que bate com as regras de <b className="text-fg">Captura e avisos</b>. Total de capturas da sessão:{" "}
              <b className="tnum text-fg">{(acc.captured?.session ?? 0).toLocaleString("pt-BR")}</b>.
            </p>
            <div className="flex justify-between gap-1">
              {BALLS.map((b) => (
                <button
                  key={b.id}
                  type="button"
                  aria-label={b.label}
                  aria-pressed={choice.ball === b.id}
                  title={b.label}
                  onClick={() => setCaptureChoice(acc.id, { ...choice, ball: b.id })}
                  className={`flex size-10 items-center justify-center rounded-xl border-2 ${choice.ball === b.id ? "border-poke-gold bg-poke-gold/10" : "border-transparent bg-tile"}`}
                >
                  <Ball color={b.id} className="size-6" />
                </button>
              ))}
            </div>
          </div>
        </Popover>
      )}
    </>
  );
}
