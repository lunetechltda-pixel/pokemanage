import gsap from "gsap";
import { useLayoutEffect, useRef } from "react";
import { prefersReducedMotion } from "@/lib/motion";

/**
 * As abas principais sobre vidro. O indicador desliza até a aba clicada (0,45 s) levando uma onda que se
 * ergue acima dela e uma linha de luz verde-água embaixo.
 */
export function GlassNav<T extends string>({ options, value, onChange, flagged }: { options: { id: T; label: string }[]; value: T; onChange: (v: T) => void; /** Abas com um ponto de aviso (ex.: atualização pendente em Configurações). */ flagged?: Partial<Record<T, string>> }) {
  const box = useRef<HTMLDivElement>(null);
  const mark = useRef<HTMLSpanElement>(null);
  const wave = useRef<SVGSVGElement>(null);
  const placed = useRef(false);

  useLayoutEffect(() => {
    const el = box.current;
    const m = mark.current;
    if (!el || !m) return;
    const move = (animate: boolean) => {
      const active = el.querySelector<HTMLElement>('[aria-selected="true"]');
      if (!active) {
        gsap.set(m, { opacity: 0 });
        placed.current = false;
        return;
      }
      const to = { x: active.offsetLeft, width: active.offsetWidth, opacity: 1 };
      gsap.killTweensOf([m, wave.current]);
      if (!animate || !placed.current || prefersReducedMotion()) gsap.set(m, to);
      else {
        gsap.to(m, { ...to, duration: 0.45, ease: "power2.inOut" });
        gsap.fromTo(wave.current, { scaleY: 0.35, transformOrigin: "50% 100%" }, { scaleY: 1, duration: 0.45, ease: "back.out(2.5)" });
      }
      placed.current = true;
    };
    move(true);
    let width = el.clientWidth;
    const watch = new ResizeObserver(() => {
      if (el.clientWidth === width) return;
      width = el.clientWidth;
      move(false);
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, [value]);

  return (
    <div ref={box} role="tablist" aria-label="Abas principais" className="relative flex items-stretch">
      <span ref={mark} aria-hidden className="pointer-events-none absolute inset-y-0 left-0 opacity-0">
        <svg ref={wave} viewBox="0 0 100 40" preserveAspectRatio="none" className="absolute inset-x-0 -top-1.5 h-[calc(100%+0.375rem)] w-full">
          <path d="M0 40 C12 40 10 12 24 7 C34 3 40 0 50 0 C60 0 66 3 76 7 C90 12 88 40 100 40 Z" className="fill-[#2EEBC8]/20" />
        </svg>
        <span className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-[#2EEBC8] shadow-[0_0_10px_1px_#2EEBC8]" />
      </span>
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          role="tab"
          aria-selected={value === o.id}
          onClick={() => onChange(o.id)}
          className={`relative whitespace-nowrap rounded-full px-1.5 py-2 text-[13px] font-medium transition-[color,transform] duration-300 lg:px-2.5 lg:text-sm xl:px-4 ${value === o.id ? "-translate-y-px text-fg" : "text-mute hover:text-fg"}`}
        >
          {o.label}
          {flagged?.[o.id] && (
            <span className="absolute right-1 top-1 flex size-2" title={flagged[o.id]} role="img" aria-label={flagged[o.id]}>
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-poke-gold opacity-70 motion-reduce:animate-none" />
              <span className="relative inline-flex size-2 rounded-full bg-poke-gold" />
            </span>
          )}
        </button>
      ))}
    </div>
  );
}
