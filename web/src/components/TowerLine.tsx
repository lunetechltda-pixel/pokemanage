import { Castle, Compass } from "lucide-react";
import { useAutopilotError } from "@/lib/autopilotErrors";
import { MODE_NAME } from "@/lib/huntMode";
import type { AccountSnapshot } from "@/lib/types";

const clock = (ms: number) => new Date(ms).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
const dayWord = (ms: number) => {
  const days = Math.round((new Date(ms).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86_400_000);
  return days <= 0 ? "hoje" : days === 1 ? "amanhã" : new Date(ms).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
};

function towerText(t: NonNullable<AccountSnapshot["tower"]>) {
  if (t.state === "andamento") return `Torre em andamento (andar-alvo ${t.target})`;
  if (t.state === "pendente") return `Torre ${t.target}: esperando para entrar`;
  if (!t.at) return null;
  const when = `${dayWord(t.at)} às ${clock(t.at)}`;
  return t.state === "feita" ? `Torre de hoje feita · próxima ${when}` : `Próxima Torre ${t.target}: ${when}`;
}

/** No card da conta: o modo automático de hunt ligado e a situação da Torre diária. */
export function TowerLine({ accId, tower, huntMode, huntStatus }: { accId?: string; tower?: AccountSnapshot["tower"]; huntMode?: AccountSnapshot["huntMode"]; huntStatus?: AccountSnapshot["huntStatus"] }) {
  const text = tower && tower.state !== "off" ? towerText(tower) : null;
  const failure = useAutopilotError(accId);
  const mode = huntMode && huntMode !== "off" ? MODE_NAME[huntMode] : null;
  // O texto vem do servidor, já ligado ao modo gravado e à troca de alvo em andamento.
  const status = huntMode && huntMode !== "off" ? huntStatus : null;
  if (!text && !mode) return null;
  return (
    <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-mute">
      {text && (
        <span className="flex items-center gap-1">
          <Castle size={12} className="text-poke-gold" aria-hidden /> {text}
        </span>
      )}
      {mode && (
        <span className="flex items-center gap-1">
          <Compass size={12} className={`text-poke-gold ${status?.transition ? "animate-pulse" : ""}`} aria-hidden />
          Hunt automática:{" "}
          {status ? (
            <b className="text-fg" role="status" aria-live="polite">{status.text}</b>
          ) : (
            <b className="text-fg">{mode}</b>
          )}
        </span>
      )}
      {mode && failure && (
        <span className="text-poke-red" role="alert" title="O cálculo da melhor hunt falhou; a conta fica onde está e tenta de novo.">
          Não consegui calcular a melhor hunt: {failure}
        </span>
      )}
    </div>
  );
}
