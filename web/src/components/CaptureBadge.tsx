/** Contador de capturas: um quadrado compacto (pokébola e número) na aba Resumo do cartão.
 *  Clicar abre as capturas da sessão e, em outra aba da caixinha, os avisos (o que conta) e a cor da pokébola. */
import { useCallback, useEffect, useRef, useState } from "react";
import { AlertsMenu } from "@/components/AlertsMenu";
import { Fit } from "@/components/Fit";
import { errorText } from "@/components/form";
import { PokemonSprite } from "@/components/Sprites";
import { captureApi, type ListedCapture } from "@/lib/captureApi";
import { Popover } from "@/components/Popover";
import { BALLS, type BallColor, captureCount } from "@/lib/captureView";
import { setCaptureChoice, useCaptureChoice } from "@/lib/cardPrefs";
import { accountNumber, useSheet } from "@/lib/sheet";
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

/** Abre os perfis de Hunt já com Captura e avisos aberto. */
export const goToCaptureRules = () => {
  location.hash = "automacao/captura";
};

/** O mini-inventário: o que foi capturado nesta sessão e bateu nas marcações de aviso. */
function ListedCaptures({ acc, onOpen }: { acc: AccountSnapshot; /** Chamado ao abrir a ficha de um Pokémon capturado. */ onOpen: () => void }) {
  const openSheet = useSheet();
  const [items, setItems] = useState<ListedCapture[] | null>(null);
  const [error, setError] = useState("");
  const count = captureCount(acc.captured, "alerts");
  useEffect(() => {
    captureApi.listed(acc.id).then(
      (r) => setItems(r.items),
      (e) => setError(errorText(e, "Não consegui ler as capturas.")),
    );
  }, [acc.id, count]);
  if (error) return <p className="text-sm text-poke-red">{error}</p>;
  if (!items) return <p className="text-sm text-mute">Carregando…</p>;
  if (!items.length) return <p className="py-3 text-center text-sm text-mute">Nada por aqui ainda. O que for capturado e bater nos avisos aparece neste espaço.</p>;
  return (
    <ul className="m-0 grid list-none grid-cols-3 gap-1.5 p-0">
      {items.map((p, i) => (
        <li key={`${p.id}:${i}`} className="min-w-0">
          <button
            type="button"
            title={`Abrir a ficha de ${p.name}`}
            aria-label={`Abrir a ficha de ${p.name}, nota ${p.grade.toLocaleString("pt-BR")}${p.shiny ? ", shiny" : ""}`}
            onClick={(e) => {
              openSheet({ kind: "own", account: accountNumber(acc.id), id: p.id }, e.currentTarget);
              onOpen();                                     // a ficha abre por cima; o balão sai da frente
            }}
            className="flex size-full min-w-0 flex-col items-center rounded-xl border border-line bg-tile p-1.5 text-center transition-colors hover:border-poke-gold focus-visible:border-poke-gold"
          >
            <PokemonSprite looktype={p.looktype} species={p.speciesId} size={44} />
            <span className="w-full truncate text-xs">{p.name}</span>
            <span className="tnum text-[11px] text-mute">
              nota {p.grade.toLocaleString("pt-BR")}
              {p.shiny && <b className="ml-1 text-poke-gold">✨ Shiny</b>}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

/** `compact`: faixa fina do cartão minimizado. Sem ele: o quadrado do cartão expandido (só na aba Resumo). */
export function CaptureBadge({ acc, compact = false, wide = false }: { acc: AccountSnapshot; compact?: boolean; /** Quadrado do tamanho dos outros números do cartão (grade 2 colunas). */ wide?: boolean }) {
  const choice = useCaptureChoice(acc.id);
  const anchor = useRef<HTMLDivElement>(null);
  const [tab, setTab] = useState<"items" | "alerts" | null>(null);
  const close = useCallback(() => setTab(null), []);
  const count = captureCount(acc.captured, "alerts");
  const label = `${count} capturas avisadas nesta sessão. Ver as capturas e os avisos`;
  const press = {
    "aria-label": label,
    title: label,
    "aria-haspopup": "dialog" as const,
    "aria-expanded": tab !== null,
    onPointerDown: (e: React.PointerEvent) => e.stopPropagation(),
    onClick: () => !justDragged() && setTab(tab ? null : "items"),
  };

  return (
    <>
      {compact ? (
        <div ref={anchor} className="min-w-0">
          <button type="button" {...press} className="flex h-7 w-full min-w-0 items-center gap-1 rounded-full border border-line bg-tile px-1.5 text-left transition-colors hover:border-poke-gold">
            <Ball color={choice.ball} className="size-5 drop-shadow-[0_0_3px_rgba(244,175,37,.55)]" />
            <b className="tnum min-w-0 flex-1 text-xs">
              <Fit align="right">{count.toLocaleString("pt-BR")}</Fit>
            </b>
          </button>
        </div>
      ) : wide ? (
        <div ref={anchor} className="min-w-0">
          <button type="button" {...press} className="flex size-full flex-col items-stretch rounded-xl border border-line bg-tile px-3 py-2 text-left transition-colors hover:border-poke-gold">
            <span className="truncate text-[11px] leading-tight text-mute">Capturas</span>
            <span className="mt-1 flex h-7 items-center gap-2.5">
              <Ball color={choice.ball} className="size-7 drop-shadow-[0_0_4px_rgba(244,175,37,.55)]" />
              <b className="tnum min-w-0 flex-1 text-xl font-semibold leading-7 text-poke-gold">
                <Fit>{count.toLocaleString("pt-BR")}</Fit>
              </b>
            </span>
          </button>
        </div>
      ) : (
        <div ref={anchor} className="h-10 w-12 shrink-0">
          <button type="button" {...press} className="flex size-full flex-col items-center justify-center gap-0.5 rounded-xl border border-line bg-tile px-1 transition-colors hover:border-poke-gold">
            <Ball color={choice.ball} className="size-5" />
            <b className="tnum block h-4 w-full text-sm font-extrabold leading-none text-poke-gold">
              <Fit>{count.toLocaleString("pt-BR")}</Fit>
            </b>
          </button>
        </div>
      )}
      {tab && (
        <Popover anchor={anchor} label={`Capturas e avisos de ${acc.nick}`} onClose={close}>
          <div className="w-72 space-y-2 p-1">
            <div role="tablist" aria-label="Capturas e avisos" className="grid grid-cols-2 gap-1">
              {(
                [
                  ["items", "Capturados"],
                  ["alerts", "Avisos"],
                ] as const
              ).map(([id, text]) => (
                <button key={id} type="button" role="tab" aria-selected={tab === id} data-active={tab === id} className="btn" onClick={() => setTab(id)}>
                  {text}
                </button>
              ))}
            </div>
            {tab === "items" ? (
              <>
                <p className="text-xs text-mute">
                  Total de capturas da sessão: <b className="tnum text-fg">{(acc.captured?.session ?? 0).toLocaleString("pt-BR")}</b>
                </p>
                <ListedCaptures acc={acc} onOpen={close} />
              </>
            ) : (
              <>
                <AlertsMenu acc={acc.id} />
                <div className="flex items-center justify-between gap-1 border-t border-line pt-2">
                  {BALLS.map((b) => (
                    <button key={b.id} type="button" aria-label={`Cor da pokébola: ${b.label}`} aria-pressed={choice.ball === b.id} title={b.label} onClick={() => setCaptureChoice(acc.id, { ...choice, ball: b.id })} className={`flex size-9 items-center justify-center rounded-xl border-2 ${choice.ball === b.id ? "border-poke-gold bg-poke-gold/10" : "border-transparent bg-tile"}`}>
                      <Ball color={b.id} className="size-5" />
                    </button>
                  ))}
                </div>
                <button type="button" className="text-xs text-poke-gold underline" onClick={goToCaptureRules}>
                  Escolher também em quais espécies jogar a bola
                </button>
              </>
            )}
          </div>
        </Popover>
      )}
    </>
  );
}
