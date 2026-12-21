/**
 * Ultra Economia: página à parte, sem o painel. Ao entrar, o navegador descarta a página do painel inteira (árvore
 * React, gráficos, imagens, chat, telemetria contínua) e fica só isto: uma tela parada e, uma vez por minuto, uma
 * foto das contas para o piloto automático de hunt. O bot, no servidor, não muda em nada.
 */
import { createAutopilot } from "./lib/autopilot";
import { wsUrl } from "./lib/api";
import { desktopBridge } from "./lib/desktop";
import type { AccountSnapshot } from "./lib/types";

const EVERY_MS = 60_000;

/** Uma única mensagem de telemetria, e a conexão é fechada em seguida (nada fica assinado). */
function snapshot(): Promise<AccountSnapshot[]> {
  return new Promise((resolve) => {
    let ws: WebSocket;
    try {
      ws = new WebSocket(wsUrl());
    } catch {
      return resolve([]);
    }
    const end = (accounts: AccountSnapshot[]) => {
      clearTimeout(timer);
      ws.onmessage = ws.onerror = ws.onclose = null;
      ws.close();
      resolve(accounts);
    };
    const timer = setTimeout(() => end([]), 10_000);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data as string) as { type?: string; accounts?: AccountSnapshot[] };
        if (msg.type === "snapshot" && Array.isArray(msg.accounts)) end(msg.accounts);
      } catch {
        end([]);
      }
    };
    ws.onerror = ws.onclose = () => end([]);
  });
}

const back = document.getElementById("voltar") as HTMLAnchorElement | null;
if (back) {
  back.href = `/${location.hash}`;              // volta para a aba em que a pessoa estava
  back.focus();
  back.addEventListener("click", (e) => {
    e.preventDefault();
    const app = desktopBridge()?.eco;
    if (app) void app.set(false, location.hash);  // no app instalado a janela é trocada por uma nova
    else location.replace(back.href);             // sem guardar esta página no histórico
  });
}

if (!import.meta.env.VITE_MOCK) {
  // A calculadora só é carregada se alguma conta estiver num modo automático.
  const tick = createAutopilot({
    accounts: snapshot,
    compute: async (id) => (await import("./lib/huntAdvisor")).computeLines(id),
    send: async (id, lines) => (await import("./lib/huntMode")).huntModeApi.ranking(id, lines),
    describe: async (e) => (await import("./lib/huntErrors")).describeHuntError(e),
  });
  setTimeout(() => void tick(), 4000);
  setInterval(() => void tick(), EVERY_MS);
}
