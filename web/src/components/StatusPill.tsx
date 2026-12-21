import type { AccountStatus } from "@/lib/types";

const MAP: Record<AccountStatus, { label: string; text: string; dot: string; pulse: boolean }> = {
  online: { label: "Conectado", text: "text-poke-green", dot: "bg-poke-green", pulse: false },     // verde fixo: sem piscar
  paused_cooldown: { label: "Pausado", text: "text-poke-yellow", dot: "bg-poke-yellow", pulse: false },
  blocked: { label: "Ação necessária", text: "text-poke-red", dot: "bg-poke-red", pulse: true },
  offline: { label: "Offline", text: "text-poke-red", dot: "bg-poke-red", pulse: false },
};

/** Só a bolinha colorida (cartão compacto): o estado vai no balão e no leitor de tela. */
export function StatusDot({ status }: { status: AccountStatus }) {
  const s = MAP[status];
  return (
    <span role="img" title={s.label} aria-label={s.label} className="flex size-4 shrink-0 items-center justify-center">
      <span className={`size-3 rounded-full ${s.dot} ${s.pulse ? "animate-pulseDot" : ""}`} />
    </span>
  );
}

/** Celular: só a bolinha colorida. Desktop (sm+): bolinha e texto, sem caixa. */
export function StatusPill({ status }: { status: AccountStatus }) {
  const s = MAP[status];
  return (
    <span title={s.label} aria-label={s.label} className={`inline-flex shrink-0 items-center gap-1.5 text-xs font-medium sm:whitespace-nowrap ${s.text}`}>
      <span className={`size-2.5 rounded-full sm:size-2 ${s.dot} ${s.pulse ? "animate-pulseDot" : ""}`} />
      <span className="hidden sm:inline">{s.label}</span>
    </span>
  );
}
