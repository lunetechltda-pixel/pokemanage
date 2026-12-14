import { AnimatePresence, motion } from "framer-motion";
import { Check, Copy, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { PIX_KEY, SUPPORT_TEXT, pixPayload, qrMatrix } from "@/lib/pix";

/** Nota de dinheiro com asas, no estilo desenho animado. As asas batem quando o grupo recebe o mouse (classe .wing-fly). */
export function WingedBill({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 48" aria-hidden className={`wing-fly ${className}`}>
      <g className="wing wing-l" style={{ transformOrigin: "22px 24px" }}>
        <path d="M23 25C15 12 6 8 1 10c2 9 8 17 21 20z" fill="#fff8e1" stroke="#1d2224" strokeWidth="2" strokeLinejoin="round" />
        <path d="M18 22C13 16 9 14 6 14M19 27C13 23 9 21 5 20" fill="none" stroke="#e7c97a" strokeWidth="1.6" strokeLinecap="round" />
      </g>
      <g className="wing wing-r" style={{ transformOrigin: "42px 24px" }}>
        <path d="M41 25c8-13 17-17 22-15-2 9-8 17-21 20z" fill="#fff8e1" stroke="#1d2224" strokeWidth="2" strokeLinejoin="round" />
        <path d="M46 22c5-6 9-8 12-8M45 27c6-4 10-6 14-7" fill="none" stroke="#e7c97a" strokeWidth="1.6" strokeLinecap="round" />
      </g>
      <g className="bill">
        <rect x="19" y="13" width="26" height="20" rx="3.5" fill="#6fd08c" stroke="#1d2224" strokeWidth="2" />
        <rect x="22.500" y="16.500" width="19" height="13" rx="2" fill="none" stroke="#2f8f55" strokeWidth="1.400" />
        <circle cx="32" cy="23" r="4.800" fill="#bff0cf" stroke="#1d2224" strokeWidth="1.800" />
        <path d="M32 20.200v5.600M33.800 21.400c-.5-.7-3.600-.8-3.600.7 0 1.700 3.600 1 3.600 2.700 0 1.500-3.100 1.400-3.600.6" fill="none" stroke="#1d2224" strokeWidth="1.200" strokeLinecap="round" />
        <circle cx="25" cy="23" r="1.100" fill="#2f8f55" />
        <circle cx="39" cy="23" r="1.100" fill="#2f8f55" />
      </g>
    </svg>
  );
}

/** O QR do Pix, desenhado como um único traçado SVG (sem imagem nem HTML solto). */
function PixQr({ text }: { text: string }) {
  const rows = useMemo(() => qrMatrix(text), [text]);
  const d = useMemo(() => {
    const parts: string[] = [];
    rows.forEach((row, y) => {
      let x = 0;
      while (x < row.length) {
        if (!row[x]) {
          x++;
          continue;
        }
        let w = 1;
        while (x + w < row.length && row[x + w]) w++;
        parts.push(`M${x} ${y}h${w}v1h-${w}z`);
        x += w;
      }
    });
    return parts.join("");
  }, [rows]);
  const n = rows.length;
  return (
    <svg viewBox={`0 0 ${n} ${n}`} role="img" aria-label="QR Code do Pix" shapeRendering="crispEdges" className="aspect-square w-full rounded-xl bg-white">
      <path d={d} fill="#111" />
    </svg>
  );
}

function PixModal({ onClose }: { onClose: () => void }) {
  const payload = useMemo(() => pixPayload(), []);
  const [copied, setCopied] = useState<"key" | "code" | null>(null);
  const timer = useRef<number>();
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      window.clearTimeout(timer.current);
    };
  }, [onClose]);

  const copy = async (what: "key" | "code") => {
    const text = what === "key" ? PIX_KEY : payload;
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    setCopied(what);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(null), 2500);
  };

  return createPortal(
    <motion.div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/70 p-4" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0.15 } }} onClick={onClose} role="presentation">
      <motion.div
        role="dialog"
        aria-modal="true"
        aria-labelledby="pix-title"
        initial={{ opacity: 0, y: 12, scale: 0.96 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: 8, scale: 0.97, transition: { duration: 0.15 } }}
        transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
        onClick={(e) => e.stopPropagation()}
        className="card relative max-h-[92dvh] w-full max-w-sm overflow-y-auto p-5"
      >
        <button type="button" onClick={onClose} aria-label="Fechar" className="icon-btn absolute right-3 top-3">
          <X className="size-4" aria-hidden />
        </button>
        <div className="flex items-center gap-3 pr-8">
          <WingedBill className="size-14 shrink-0" />
          <h2 id="pix-title" className="text-lg font-extrabold leading-tight">
            Apoie o PokeIdle Manager
          </h2>
        </div>
        <p className="mt-3 text-sm leading-relaxed text-fg">{SUPPORT_TEXT}</p>
        <div className="mx-auto mt-4 w-56 max-w-full">
          <PixQr text={payload} />
        </div>
        <p className="mt-2 text-center text-xs text-mute">Aponte a câmera do celular ou o app do seu banco. Você escolhe o valor.</p>
        <div className="mt-4">
          <label htmlFor="pix-key" className="text-xs font-medium text-mute">
            Chave Pix (aleatória)
          </label>
          <div className="mt-1 flex flex-col gap-2">
            <input id="pix-key" readOnly value={PIX_KEY} onFocus={(e) => e.currentTarget.select()} className="field tnum w-full text-center text-[13px]" />
            <button type="button" onClick={() => void copy("key")} className={`btn w-full ${copied === "key" ? "border-poke-green text-poke-green" : ""}`} aria-live="polite">
              {copied === "key" ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}
              {copied === "key" ? "Chave Copiada!" : "Copiar Chave"}
            </button>
          </div>
          <button type="button" onClick={() => void copy("code")} className="mt-2 w-full text-center text-xs text-mute underline-offset-2 hover:text-fg hover:underline">
            {copied === "code" ? "Pix copia e cola copiado!" : "Copiar o Pix copia e cola"}
          </button>
        </div>
      </motion.div>
    </motion.div>,
    document.body,
  );
}

/** Botão de apoio: nota com asas + chamada. Abre o modal com o QR do Pix. */
export function SupportButton({ variant = "card", className = "" }: { variant?: "card" | "strip"; className?: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {variant === "card" ? (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="dialog"
          className={`wing-host group flex w-full items-center gap-3 rounded-xl border-2 border-poke-gold/60 bg-poke-gold/10 px-3 py-3 text-left text-fg transition-[background-color,border-color,transform] duration-200 hover:border-poke-gold hover:bg-poke-gold/20 active:scale-[0.98] ${className}`}
        >
          <WingedBill className="size-12 shrink-0" />
          <span className="min-w-0">
            <span className="block text-sm font-extrabold">Apoie o projeto</span>
            <span className="block text-xs text-mute">Me adianta uma coquinha gelada via Pix</span>
          </span>
        </button>
      ) : (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-haspopup="dialog"
          className={`wing-host flex w-full items-center justify-center gap-2 rounded-xl border border-poke-gold/60 bg-poke-gold/10 px-3 py-2 text-xs font-semibold text-fg transition-colors hover:border-poke-gold hover:bg-poke-gold/20 sm:text-sm ${className}`}
        >
          <WingedBill className="size-7 shrink-0" />
          <span className="truncate">Apoie com um Pix</span>
        </button>
      )}
      <AnimatePresence>{open && <PixModal onClose={() => setOpen(false)} />}</AnimatePresence>
    </>
  );
}
