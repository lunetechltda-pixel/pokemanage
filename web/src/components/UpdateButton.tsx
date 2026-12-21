import { RefreshCw } from "lucide-react";

interface Props {
  /** Versão instalada, mostrada ao lado quando não há nada novo. */
  current: string;
  /** Versão esperando para ser instalada: o botão ganha cor e texto. */
  next?: string | null;
  busy: boolean;
  /** Texto no lugar de "Atualizar (vX)" enquanto baixa. */
  progress?: string;
  note?: { ok: boolean; text: string } | null;
  onClick: () => void;
}

/** Botão redondo das duas setas, no topo. Gira devagar e com curva suave (Bézier) enquanto trabalha. */
export function UpdateButton({ current, next, busy, progress, note, onClick }: Props) {
  const label = progress ?? (next ? `Atualizar (v${next})` : "Procurar atualização");
  return (
    <div className="relative flex items-center gap-2">
      {!next && <span className="tnum hidden text-xs font-medium text-mute xl:inline" title={`Versão ${current}`}>v{current}</span>}
      <button
        type="button"
        className={
          next
            ? "inline-flex h-9 shrink-0 items-center gap-2 rounded-full border border-teal-soft bg-teal-soft px-3 text-xs font-semibold text-void ring-2 ring-teal-soft/30 transition-[filter] hover:brightness-110 disabled:cursor-wait"
            : "icon-btn !size-9 disabled:cursor-wait"
        }
        disabled={busy}
        onClick={onClick}
        title={label}
        aria-label={label}
      >
        <RefreshCw className={`size-4 ${busy ? "spin-soft" : ""}`} aria-hidden />
        {next && (
          <span className="tnum">
            <span className="hidden sm:inline">{label}</span>
            <span className="sm:hidden">Atualizar</span>
          </span>
        )}
      </button>
      {note && (
        <p
          role="status"
          className={`absolute right-0 top-full z-50 mt-1 w-64 rounded-lg border border-line bg-void p-2 text-xs font-medium shadow-lg ${note.ok ? "text-poke-green" : "text-poke-red"}`}
        >
          {note.text}
        </p>
      )}
    </div>
  );
}
