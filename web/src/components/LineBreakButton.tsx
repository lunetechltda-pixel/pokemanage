import { CornerDownLeft } from "lucide-react";
import { useAccountIds } from "@/lib/telemetry";
import { justDragged, useCardOrder } from "@/lib/useCardOrder";

/** "Quebrar linha": o card passa a começar uma linha nova no Dashboard (ou volta para a de cima). */
export function LineBreakButton({ id, nick }: { id: string; nick: string }) {
  const ids = useAccountIds();
  const { order, breaks, toggle } = useCardOrder(ids);
  if (order.indexOf(id) <= 0) return null; // o primeiro card já começa a primeira linha
  const on = breaks.includes(id);
  const label = on ? "Juntar com a linha de cima" : "Quebrar linha: colocar abaixo";
  return (
    <button type="button" className="icon-btn" aria-pressed={on} aria-label={`${label} (${nick})`} title={label} onClick={() => !justDragged() && toggle(id)}>
      <CornerDownLeft className={`size-4 ${on ? "text-poke-gold" : ""}`} aria-hidden />
    </button>
  );
}
