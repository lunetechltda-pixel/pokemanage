import gsap from "gsap";
import { useLayoutEffect, useRef, type ReactNode } from "react";
import { prefersReducedMotion } from "@/lib/motion";

type Edges = { left: number; right: number; top: number; bottom: number };

/**
 * Seletor em que a pílula ativa estica até a opção clicada: a borda da frente chega primeiro (0,36 s) e a de
 * trás vem depois (0,55 s). A pílula é uma segunda cópia das opções, em verde-água, recortada com `clip-path`,
 * então o texto muda de cor exatamente por onde ela passa.
 */
export function SlidePill<T extends string>({
  options,
  value,
  onChange,
  label,
  kind = "tab",
  className = "",
  layout,
  item,
}: {
  options: { id: T; label: ReactNode; title?: string; name?: string }[];
  value: T;
  onChange: (v: T) => void;
  /** Nome do grupo para leitores de tela. */
  label: string;
  kind?: "tab" | "radio";
  className?: string;
  /** Como as opções se arrumam (flex/grid, espaços). Vale para as duas cópias. */
  layout: string;
  /** Tamanho e fonte de cada opção. Vale para as duas cópias. */
  item: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const pill = useRef<HTMLDivElement>(null);
  const edges = useRef<Edges | null>(null);

  useLayoutEffect(() => {
    const el = box.current;
    const top = pill.current;
    if (!el || !top) return;
    const draw = () => {
      const e = edges.current;
      if (e) top.style.clipPath = `inset(${e.top}px ${el.clientWidth - e.right}px ${e.bottom}px ${e.left}px round 999px)`;
    };
    const move = (animate: boolean) => {
      const active = el.querySelector<HTMLElement>('[data-on="true"]');
      if (!active) {
        edges.current = null;
        top.style.clipPath = "inset(0 100% 0 0)";
        return;
      }
      const to: Edges = {
        left: active.offsetLeft,
        right: active.offsetLeft + active.offsetWidth,
        top: active.offsetTop,
        bottom: el.clientHeight - active.offsetTop - active.offsetHeight,
      };
      const from = edges.current;
      if (from) gsap.killTweensOf(from);
      if (!from || !animate || prefersReducedMotion()) {
        edges.current = to;
        draw();
        return;
      }
      const forward = to.left >= from.left;
      from.top = to.top;
      from.bottom = to.bottom;
      gsap.to(from, { [forward ? "right" : "left"]: forward ? to.right : to.left, duration: 0.36, ease: "power3.out", onUpdate: draw });
      gsap.to(from, { [forward ? "left" : "right"]: forward ? to.left : to.right, duration: 0.55, ease: "power3.inOut", onUpdate: draw });
    };
    move(true);
    // Mudou o tamanho (janela, fonte que carregou): reposiciona sem animar.
    let size = `${el.clientWidth}x${el.clientHeight}`;
    const watch = new ResizeObserver(() => {
      const now = `${el.clientWidth}x${el.clientHeight}`;
      if (now === size) return;
      size = now;
      move(false);
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, [value, options.length]);

  return (
    <div ref={box} role={kind === "tab" ? "tablist" : "radiogroup"} aria-label={label} className={`relative rounded-full border border-line bg-tile ${layout} ${className}`}>
      {options.map((o) => {
        const on = o.id === value;
        return (
          <button
            key={o.id}
            type="button"
            role={kind}
            aria-selected={kind === "tab" ? on : undefined}
            aria-checked={kind === "radio" ? on : undefined}
            aria-label={o.name}
            title={o.title}
            data-on={on}
            onClick={() => onChange(o.id)}
            className={`min-w-0 whitespace-nowrap rounded-full text-mute transition-colors hover:text-fg ${item}`}
          >
            {o.label}
          </button>
        );
      })}
      <div ref={pill} aria-hidden className={`slide-pill pointer-events-none absolute inset-0 ${layout}`}>
        {options.map((o) => (
          <span key={o.id} className={`min-w-0 whitespace-nowrap rounded-full text-center ${item}`}>
            {o.label}
          </span>
        ))}
      </div>
    </div>
  );
}
