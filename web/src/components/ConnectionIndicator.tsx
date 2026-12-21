import { useLink, useAccountIds, useAccountsSelect } from "@/lib/telemetry";
import { useClockTick } from "@/lib/clock";

/** Saúde do link com a VPS, compacta: bolinha + "4/4 on". Os estados ruins trocam o texto (Atrasado, Sem dados…);
 *  o detalhe completo fica no balão ao passar o mouse. */
export function ConnectionIndicator() {
  const link = useLink();
  const ids = useAccountIds();
  const online = useAccountsSelect((m) => ids.filter((i) => m[i]?.status === "online").length);
  useClockTick();
  const now = Date.now();

  const age = link.lastMessageAt ? (now - link.lastMessageAt) / 1000 : null;
  const counts = `${online}/${ids.length} ON`;
  let dot = "bg-poke-green";
  let text = counts;
  let detail = `Ao vivo: ${online} de ${ids.length} contas online`;
  if (link.state === "connecting") [dot, text, detail] = ["bg-mute animate-pulse", "Conectando", "Conectando ao bot"];
  else if (link.state === "reconnecting") {
    text = `Reconectando${link.attempts > 1 ? ` #${link.attempts}` : ""}`;
    [dot, detail] = ["bg-poke-red animate-pulse", "Sem conexão com o bot: tentando de novo"];
  } else if (age === null || age > 15) [dot, text, detail] = ["bg-poke-red", "Sem dados", "O bot não envia dados há mais de 15 s"];
  else if (age > 5) [dot, text, detail] = ["bg-poke-yellow", `Atrasado ${Math.floor(age)}s`, `Dados atrasados (${Math.floor(age)} s). ${counts}`];

  return (
    <span
      className="tnum inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-line bg-tile px-2 py-1.5 text-xs font-semibold text-fg"
      title={detail}
      aria-label={detail}
      role="status"
    >
      <span className={`size-2.5 shrink-0 rounded-full ${dot}`} />
      <span>{text}</span>
    </span>
  );
}
