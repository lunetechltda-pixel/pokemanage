import { Castle, Fish } from "lucide-react";
import { useAutopilotError } from "@/lib/autopilotErrors";
import { MODE_NAME } from "@/lib/huntMode";
import type { AccountSnapshot } from "@/lib/types";

const clock = (ms: number) => new Date(ms).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
const dayWord = (ms: number) => {
  const days = Math.round((new Date(ms).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86_400_000);
  return days <= 0 ? "hoje" : days === 1 ? "amanhã" : new Date(ms).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
};

function towerText(t: NonNullable<AccountSnapshot["tower"]>) {
  if (t.state === "andamento") return t.floor ? `Torre ${t.floor}/${t.target}` : `Torre em andamento (andar-alvo ${t.target})`;
  if (t.state === "pendente") return `Torre ${t.target}: esperando para entrar`;
  if (!t.at) return null;
  const when = `${dayWord(t.at)} às ${clock(t.at)}`;
  return t.state === "feita" ? `Torre de hoje feita · próxima ${when}` : `Próxima Torre ${t.target}: ${when}`;
}

/** O que o modo automático de hunt está fazendo, para o rodapé do cartão (a hunt aparece só ali). */
export function autoHuntText(huntMode?: AccountSnapshot["huntMode"], huntStatus?: AccountSnapshot["huntStatus"]): { text: string; moving: boolean } | null {
  if (!huntMode || huntMode === "off") return null;
  // O texto vem do servidor, já ligado ao modo gravado e à troca de alvo em andamento.
  return { text: huntStatus?.text ?? MODE_NAME[huntMode], moving: !!huntStatus?.transition };
}

/** No card da conta: a situação da Torre diária e o aviso de falha do modo automático de hunt. */
export function TowerLine({ accId, tower, topCatch, huntMode }: { accId?: string; tower?: AccountSnapshot["tower"]; topCatch?: AccountSnapshot["topCatch"]; huntMode?: AccountSnapshot["huntMode"]; huntStatus?: AccountSnapshot["huntStatus"] }) {
  const text = tower && tower.state !== "off" ? towerText(tower) : null;
  const week = topCatch?.week;
  const failure = useAutopilotError(accId);
  const mode = huntMode && huntMode !== "off" ? MODE_NAME[huntMode] : null;
  if (!text && !week && !(mode && failure)) return null;
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-mute">
      {text && (
        <span className="flex items-center gap-1">
          <Castle size={12} className="text-poke-gold" aria-hidden /> {text}
        </span>
      )}
      {week && (
        <span className="flex items-center gap-1" title="Espécies da semana já capturadas no Top Catch">
          <Fish size={12} className="text-poke-yellow" aria-hidden /> Top Catch <b className="tnum text-fg">{week.done}/{week.total}</b>
        </span>
      )}
      {mode && failure && (
        <span className="min-w-0 max-w-[15rem] truncate text-poke-red" role="alert" title={failure.full}>
          Hunt automática parada: {failure.short}
        </span>
      )}
    </div>
  );
}
