import { useEffect, useRef } from "react";
import { createAutopilot, TICK_MS } from "@/lib/autopilot";
import { computeLines } from "@/lib/huntAdvisor";
import { setAutopilotError } from "@/lib/autopilotErrors";
import { describeHuntError } from "@/lib/huntErrors";
import { huntModeApi } from "@/lib/huntMode";
import { getAccountsNow, useAccountsSelect } from "@/lib/telemetry";
import type { AccountSnapshot } from "@/lib/types";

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
 * Liga o motor dos modos automáticos de hunt (lib/autopilot). Não desenha nada; continua rodando com a janela
 * fechada na bandeja.
 */
export function HuntAutopilot() {
  const tickNow = useRef<(() => void) | null>(null);

  useEffect(() => {
    if (import.meta.env.VITE_MOCK) return; // a demonstração não tem o que trocar
    const tick = createAutopilot({
      accounts: () => Object.values(getAccountsNow() as Record<string, AccountSnapshot>),
      compute: computeLines,
      send: (id, lines) => huntModeApi.ranking(id, lines),
      describe: describeHuntError,
      report: setAutopilotError,
      onSessionLost: backToLogin,
    });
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
