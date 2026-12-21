/**
 * Motor dos modos automáticos de hunt, sem React: para cada conta online com um modo ligado, calcula o ranking
 * (mesma calculadora do "Melhor hunt") e manda para o servidor, que decide se troca. Usado pelo painel
 * (HuntAutopilot) e pela página da Ultra Economia, que não carrega o painel.
 */
import type { HuntLine } from "./huntAdvisor";
import type { HuntFailure } from "./huntErrors";
import type { AccountSnapshot } from "./types";

export const TICK_MS = 15_000;
const MIN_GAP_MS = 60_000; // entre dois cálculos da mesma conta
const REFRESH_MS = 5 * 60_000; // sem mudança de nível, recalcula assim mesmo (preços e hunts mudam)
const SESSION_PAUSE_MS = 5 * 60_000; // sessão do painel caída: insistir só repete o 401 (e conta como tentativa de login errada)

export const wantsAutopilot = (a: AccountSnapshot) => a.status === "online" && !!a.huntMode && a.huntMode !== "off";

export interface AutopilotDeps {
  accounts: () => AccountSnapshot[] | Promise<AccountSnapshot[]>;
  compute: (id: string) => Promise<HuntLine[]>;
  send: (id: string, lines: HuntLine[]) => Promise<unknown>;
  describe: (e: unknown) => HuntFailure | Promise<HuntFailure>;
  report?: (id: string, failure: HuntFailure | null) => void;
  onSessionLost?: () => void;
  now?: () => number;
}

/** Devolve o "tique": pode ser chamado a qualquer hora, ele mesmo respeita os intervalos. */
export function createAutopilot(deps: AutopilotDeps) {
  const now = deps.now ?? Date.now;
  const done = new Map<string, { key: string; at: number; rev?: number }>();
  let busy = false;
  let pausedUntil = 0;
  return async function tick(): Promise<void> {
    if (busy || now() < pausedUntil) return;
    busy = true;
    try {
      for (const a of await deps.accounts()) {
        if (!wantsAutopilot(a)) continue;
        const key = `${a.huntMode}|${a.level}|${a.pokemon?.name}|${a.pokemon?.level}`;
        const prev = done.get(a.id);
        const age = prev ? now() - prev.at : Infinity;
        // Troca de modo: recalcula já, sem esperar o intervalo. Reavaliação pendente (conta ocupada): tenta a cada minuto.
        const modeChanged = !!prev && prev.rev !== a.huntRev;
        const waiting = !!a.huntStatus?.transition && !a.huntStatus.target;
        if (!modeChanged && (age < MIN_GAP_MS || (prev?.key === key && age < REFRESH_MS && !waiting))) continue;
        done.set(a.id, { key, at: now(), rev: a.huntRev });
        try {
          const lines = await deps.compute(a.id);
          await deps.send(a.id, lines.filter((l) => l.liberada));
          deps.report?.(a.id, null);
        } catch (e) {
          const failure = await deps.describe(e);
          deps.report?.(a.id, failure);
          if (failure.session) {
            pausedUntil = now() + SESSION_PAUSE_MS;
            deps.onSessionLost?.();
            break;
          }
        }
      }
    } finally {
      busy = false;
    }
  };
}
