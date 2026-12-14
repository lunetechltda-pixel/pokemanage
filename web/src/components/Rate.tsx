import { AnimatedNumber } from "@/components/ui";
import { fmtRate, RATE_UNITS, useRateUnit } from "@/lib/rateUnit";

/** Ganho de XP ou ouro na unidade escolhida nas Configurações. `perHour` é o que o servidor mede. */
export function Rate({ perHour, measuring = false }: { perHour: number; measuring?: boolean }) {
  const unit = RATE_UNITS[useRateUnit()];
  if (measuring)
    return (
      <span className="text-sm font-normal text-mute" title="A taxa aparece depois do primeiro minuto de hunt">
        medindo…
      </span>
    );
  return (
    <>
      +<AnimatedNumber value={perHour * unit.fromHour} format={fmtRate} precise />
    </>
  );
}
