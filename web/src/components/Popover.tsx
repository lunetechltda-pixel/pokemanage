import { useEffect, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";

const GAP = 6;
const EDGE = 8;

/** Caixinha flutuante presa a um botão. Vai para o <body> para não brigar com o arrasto nem com os outros cartões. */
export function Popover({ anchor, label, onClose, up = false, children }: { anchor: RefObject<HTMLElement | null>; label: string; onClose: () => void; /** Abre para cima quando couber. */ up?: boolean; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState({ left: -9999, top: 0 });

  useLayoutEffect(() => {
    const a = anchor.current?.getBoundingClientRect();
    const b = box.current;
    if (!a || !b) return;
    const left = Math.max(EDGE, Math.min(a.left, window.innerWidth - b.offsetWidth - EDGE));
    const below = a.bottom + GAP;
    const above = a.top - b.offsetHeight - GAP;
    const top = (up && above >= EDGE) || below + b.offsetHeight > window.innerHeight - EDGE ? Math.max(EDGE, above) : below;
    setPos((old) => (old.left === left && old.top === top ? old : { left, top }));
  });

  useEffect(() => {
    const outside = (e: Event) => {
      const t = e.target as Node;
      if (!box.current?.contains(t) && !anchor.current?.contains(t)) onClose();
    };
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    const area = document.getElementById("area-rolagem");
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", key);
    area?.addEventListener("scroll", onClose);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", key);
      area?.removeEventListener("scroll", onClose);
    };
  }, [anchor, onClose]);

  return createPortal(
    <div ref={box} role="dialog" aria-label={label} data-popover onPointerDown={(e) => e.stopPropagation()} style={pos} className="fixed z-[60] max-h-[70dvh] overflow-y-auto rounded-2xl border border-line bg-surface p-2 shadow-2xl">
      {children}
    </div>,
    document.body,
  );
}
