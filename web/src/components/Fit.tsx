import { type ReactNode, useLayoutEffect, useRef } from "react";

/** Texto que encolhe para caber: a caixa nunca muda de tamanho nem de lugar, só a letra diminui. */
export function Fit({ children, className = "", align = "left" }: { children: ReactNode; className?: string; align?: "left" | "right" }) {
  const box = useRef<HTMLSpanElement>(null);
  const text = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const o = box.current;
    const i = text.current;
    if (!o || !i) return;
    const fit = () => {
      const scale = Math.min(1, o.clientWidth / Math.max(1, i.offsetWidth));
      i.style.transform = scale < 1 ? `scale(${scale})` : "";
    };
    fit();
    const watch = new ResizeObserver(fit);
    watch.observe(o);
    watch.observe(i);
    return () => watch.disconnect();
  }, []);
  return (
    <span ref={box} className={`block min-w-0 overflow-hidden whitespace-nowrap ${className}`}>
      <span ref={text} className={`inline-block whitespace-nowrap ${align === "right" ? "float-right origin-right" : "origin-left"}`}>
        {children}
      </span>
    </span>
  );
}
