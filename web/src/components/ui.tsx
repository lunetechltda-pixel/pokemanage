import { DeleteButton } from "@/components/DeleteButton";
import { AnimatePresence, animate, motion, useMotionValue, useTransform } from "framer-motion";
import { Component, useEffect } from "react";
import { fmtShort } from "@/lib/utils";

const EASE = [0.22, 1, 0.36, 1] as const;

/** Número que "rola" até o novo valor (ease-out exponencial), sem re-render do React por frame. */
export function AnimatedNumber({ value, format = fmtShort, precise = false }: { value: number; format?: (n: number) => string; precise?: boolean }) {
  const mv = useMotionValue(value);
  const text = useTransform(mv, (v) => format(precise ? v : Math.round(v)));
  useEffect(() => {
    const c = animate(mv, value, { duration: 0.8, ease: [0.22, 1, 0.36, 1] });
    return () => c.stop();
  }, [value, mv]);
  return <motion.span className="tnum">{text}</motion.span>;
}

/** Moldura do painel: borda fina fria e marcas de canto em "L", no estilo central de comando. */
export function Frame({ children }: { children: React.ReactNode }) {
  return <div className="w-full px-1 pb-4 pt-2 sm:px-2 sm:pt-4">{children}</div>;
}

/**
 * Diálogo de confirmação para ações irreversíveis (ex.: vender o Depot).
 * Fecha com Esc, clique no fundo, ou os botões; `busy` desativa os botões
 * e troca o texto de confirmação por um aviso de execução em andamento.
 */
export function ConfirmDialog({
  open,
  title,
  message,
  confirmLabel = "Confirmar",
  cancelLabel = "Cancelar",
  busy = false,
  busyLabel = "Enviando…",
  danger = true,
  bin = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  message: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  busy?: boolean;
  busyLabel?: string;
  danger?: boolean;
  /** Confirmar uma exclusão: o botão vermelho com a lixeira que "come" o texto. */
  bin?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && !busy && onCancel();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, busy, onCancel]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.15 } }}
          transition={{ duration: 0.2 }}
          onClick={() => !busy && onCancel()}
          role="presentation"
        >
          <motion.div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirm-title"
            initial={{ opacity: 0, y: 12, scale: 0.96 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8, scale: 0.97, transition: { duration: 0.15 } }}
            transition={{ duration: 0.25, ease: EASE }}
            onClick={(e) => e.stopPropagation()}
            className="card w-full max-w-sm p-4 sm:p-5"
          >
            <h2 id="confirm-title" className="text-lg font-extrabold leading-tight sm:text-xl">
              {title}
            </h2>
            <div className="mt-2 text-sm leading-relaxed text-mute sm:text-base">{message}</div>
            <div className="mt-4 flex justify-end gap-2 sm:mt-5">
              <button className="btn" onClick={onCancel} disabled={busy}>
                {cancelLabel}
              </button>
              {bin ? (
                <DeleteButton onDelete={onConfirm} busy={busy} />
              ) : (
                <button
                  className={`btn border-0 font-bold text-void ${danger ? "bg-poke-red hover:bg-[#f4806f]" : "bg-poke-gold hover:bg-[#a6d3ce]"}`}
                  onClick={onConfirm}
                  disabled={busy}
                >
                  {busy ? busyLabel : confirmLabel}
                </button>
              )}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** Ícones de moeda do próprio jogo (pixel art). */
const SITE = "https://pokeidle.io";
export function Coin({ kind, size = 28 }: { kind: "gold" | "gem"; size?: number }) {
  return (
    <img
      src={`${SITE}/midia/${kind === "gold" ? "moeda-ouro" : "moeda-gema"}.png`}
      alt={kind === "gold" ? "Gold" : "Gemas"}
      width={size}
      height={size}
      style={{ width: size, height: size, maxWidth: "100%", maxHeight: "100%", imageRendering: "pixelated", objectFit: "contain" }}
    />
  );
}

/** Moeda de ouro com seta verde: ganho de ouro por hora. */
export function GoldPerHourIcon({ size }: { size?: number }) {
  return (
    <span className="relative flex size-full items-center justify-center">
      <Coin kind="gold" size={size} />
      <span className="absolute -right-0.5 -top-1 rounded-full bg-poke-green px-0.5 text-[8px] font-black leading-none text-void sm:-right-1 sm:text-[10px]">▲</span>
    </span>
  );
}

/** Entrada padrão dos blocos de cada aba: sobe e aparece, escalonada por `index` (o resto da lista entra junto). */
export function Reveal({
  index = 0,
  step = 0.05,
  max = 9,
  as = "div",
  className,
  children,
}: {
  index?: number;
  step?: number;
  max?: number;
  as?: "div" | "li" | "section";
  className?: string;
  children: React.ReactNode;
}) {
  const Tag = motion[as];
  return (
    <Tag
      className={className}
      initial={{ opacity: 0, y: 12 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease: EASE, delay: Math.min(index, max) * step }}
    >
      {children}
    </Tag>
  );
}

/** Se uma aba quebrar ao desenhar, mostra o erro nela (em vez de uma tela vazia) e deixa tentar de novo. */
export class TabBoundary extends Component<{ children: React.ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: Error) {
    return { error };
  }
  componentDidCatch(error: Error) {
    console.error("Aba quebrou:", error);
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="card p-4 text-sm" role="alert">
        <b className="text-poke-red">Esta aba não conseguiu abrir.</b>
        <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words text-xs text-mute">{this.state.error.message}</pre>
        <button type="button" className="btn mt-3" onClick={() => this.setState({ error: null })}>Tentar de novo</button>
      </div>
    );
  }
}
