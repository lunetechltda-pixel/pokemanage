import { useEffect, useRef } from "react";
import { computeLines } from "@/lib/huntAdvisor";
import { setAutopilotError } from "@/lib/autopilotErrors";
import { describeHuntError } from "@/lib/huntErrors";
import { huntModeApi } from "@/lib/huntMode";
import { getAccountsNow, useAccountsSelect } from "@/lib/telemetry";
import type { AccountSnapshot } from "@/lib/types";

const TICK_MS = 15_000;
const MIN_GAP_MS = 60_000; // entre dois cálculos da mesma conta
const REFRESH_MS = 5 * 60_000; // sem mudança de nível, recalcula assim mesmo (preços e hunts mudam)
const SESSION_PAUSE_MS = 5 * 60_000; // sessão do painel caída: insistir só repete o 401 (e conta como tentativa de login errada)
const RELOAD_GUARD = "pokeidle-autopilot-reload";

/** Sessão caída: recarrega uma vez (a tela de login aparece); se já recarregou há pouco, só espera. */
function backToLogin() {
  try {
    const last = Number(sessionStorage.getItem(RELOAD_GUARD) ?? 0);
    if (Date.now() - last < 10 * 60_000) return;
    sessionStorage.setItem(RELOAD_GUARD, String(Date.now()));
    location.reload();
  } catch {
    /* sem sessionStorage: só a mensagem no cartão */
  }
}

/**
 * Motor dos modos automáticos de hunt: para cada conta online com um modo ligado, calcula o ranking
 * (mesma calculadora do "Melhor hunt") e manda para o servidor, que decide se troca. Não desenha nada;
 * continua rodando com a janela fechada na bandeja.
 */
export function HuntAutopilot() {
  const tickNow = useRef<(() => void) | null>(null);

  useEffect(() => {
    if (import.meta.env.VITE_MOCK) return; // a demonstração não tem o que trocar
    const done = new Map<string, { key: string; at: number; rev?: number }>();
    let busy = false;
    let pausedUntil = 0;
    const tick = async () => {
      if (busy || Date.now() < pausedUntil) return;
      busy = true;
      try {
        for (const a of Object.values(getAccountsNow() as Record<string, AccountSnapshot>)) {
          if (a.status !== "online" || !a.huntMode || a.huntMode === "off") continue;
          const key = `${a.huntMode}|${a.level}|${a.pokemon?.name}|${a.pokemon?.level}`;
          const prev = done.get(a.id);
          const age = prev ? Date.now() - prev.at : Infinity;
          // Troca de modo: recalcula já, sem esperar o intervalo. Reavaliação pendente (conta ocupada): tenta a cada minuto.
          const modeChanged = !!prev && prev.rev !== a.huntRev;
          const waiting = !!a.huntStatus?.transition && !a.huntStatus.target;
          if (!modeChanged && (age < MIN_GAP_MS || (prev?.key === key && age < REFRESH_MS && !waiting))) continue;
          done.set(a.id, { key, at: Date.now(), rev: a.huntRev });
          try {
            const lines = await computeLines(a.id);
            await huntModeApi.ranking(a.id, lines.filter((l) => l.liberada));
            setAutopilotError(a.id, null);
          } catch (e) {
            const failure = describeHuntError(e);
            setAutopilotError(a.id, failure);
            if (failure.session) {
              pausedUntil = Date.now() + SESSION_PAUSE_MS;
              backToLogin();
              break;
            }
          }
        }
      } finally {
        busy = false;
      }
    };
    tickNow.current = () => void tick();
    const first = setTimeout(() => void tick(), 4000);
    const t = setInterval(() => void tick(), TICK_MS);
    return () => {
      clearTimeout(first);
      clearInterval(t);
      tickNow.current = null;
    };
  }, []);

  // Trocou o modo de alguma conta: não espera os 15 s do relógio.
  const revs = useAccountsSelect((m) => Object.values(m).map((a) => `${a.id}:${(a as AccountSnapshot).huntRev ?? 0}`).join(","));
  useEffect(() => {
    tickNow.current?.();
  }, [revs]);

  return null;
}
