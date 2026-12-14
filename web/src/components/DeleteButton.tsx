import gsap from "gsap";
import { useEffect, useRef, useState, type ButtonHTMLAttributes } from "react";
import { prefersReducedMotion } from "@/lib/motion";

/** Lixeira com um nível por dentro, que sobe conforme ela "come" as letras. */
function Bin() {
  return (
    <svg data-bin viewBox="0 0 20 20" className="size-4 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <rect data-level x="6" y="7" width="8" height="9.5" fill="currentColor" stroke="none" opacity="0.55" style={{ transform: "scaleY(0)", transformBox: "fill-box", transformOrigin: "bottom" }} />
      <path d="M3.5 5.5h13M8 5V3.5h4V5M5 5.5l.8 11a1.5 1.5 0 0 0 1.5 1.4h5.4a1.5 1.5 0 0 0 1.5-1.4l.8-11" />
    </svg>
  );
}

/** O botão vermelho-vinho com a lixeira, usado para abrir a confirmação. */
export function DeleteTrigger({ label = "Excluir", className = "", ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { label?: string }) {
  return (
    <button type="button" className={`btn-delete ${className}`} {...props}>
      <Bin />
      <span>{label}</span>
    </button>
  );
}

/**
 * O botão que confirma a exclusão: as letras voam uma a uma para dentro da lixeira, o botão encolhe até virar
 * um círculo e um anel gira enquanto a remoção termina. `onDelete` só é chamado depois da animação, então
 * fechar a janela no meio dela cancela a exclusão.
 */
export function DeleteButton({ onDelete, busy = false, label = "Excluir" }: { onDelete: () => void; busy?: boolean; label?: string }) {
  const button = useRef<HTMLButtonElement>(null);
  const timeline = useRef<gsap.core.Timeline | null>(null);
  const [phase, setPhase] = useState<"idle" | "eating" | "ring">("idle");
  useEffect(() => () => void timeline.current?.kill(), []);

  const start = () => {
    const el = button.current;
    if (!el || phase !== "idle") return;
    if (prefersReducedMotion()) {
      setPhase("ring");
      onDelete();
      return;
    }
    setPhase("eating");
    const bin = el.querySelector<SVGElement>("[data-bin]")!;
    const level = el.querySelector<SVGElement>("[data-level]")!;
    const letters = Array.from(el.querySelectorAll<HTMLElement>("[data-letter]"));
    const target = bin.getBoundingClientRect();
    const side = el.offsetHeight;
    const cut = Math.max(0, (el.offsetWidth - side) / 2);
    const box = el.getBoundingClientRect();
    const toCenter = box.left + box.width / 2 - (target.left + target.width / 2);

    const tl = gsap.timeline({
      onComplete: () => {
        setPhase("ring");
        onDelete();
      },
    });
    letters.forEach((letter, i) => {
      const r = letter.getBoundingClientRect();
      tl.to(letter, { x: target.left + target.width / 2 - (r.left + r.width / 2), y: target.top + 3 - (r.top + r.height / 2), rotate: -260, scale: 0.15, opacity: 0, duration: 0.32, ease: "power2.in" }, i * 0.04);
    });
    tl.to(level, { scaleY: 1, duration: letters.length * 0.04 + 0.28, ease: "power1.in" }, 0.1);
    tl.fromTo(el, { clipPath: "inset(0px 0px 0px 0px round 999px)" }, { clipPath: `inset(0px ${cut}px 0px ${cut}px round 999px)`, duration: 0.32, ease: "power3.inOut" });
    tl.to(bin, { x: toCenter, duration: 0.32, ease: "power3.inOut" }, "<");
    timeline.current = tl;
  };

  return (
    <button ref={button} type="button" className="btn-delete relative !px-5" disabled={phase !== "idle" || busy} onClick={start} aria-label={label} aria-busy={phase === "ring"}>
      <Bin />
      <span aria-hidden className="flex">
        {Array.from(label).map((c, i) => (
          <span key={i} data-letter className="inline-block whitespace-pre">
            {c}
          </span>
        ))}
      </span>
      {phase === "ring" && (
        <svg viewBox="0 0 36 36" className="bin-ring absolute left-1/2 top-1/2 size-9 -translate-x-1/2 -translate-y-1/2" aria-hidden>
          <circle cx="18" cy="18" r="15" fill="none" stroke="#fff" strokeWidth="2.5" strokeLinecap="round" strokeDasharray="94.25" />
        </svg>
      )}
    </button>
  );
}
