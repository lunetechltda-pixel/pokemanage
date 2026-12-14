import { Shield } from "lucide-react";
import { PokemonSprite } from "@/components/Sprites";
import type { FocusCard } from "@/lib/focus";

const MODE_LABEL = { off: "proteção desligada", revive: "proteção: Revive", center: "proteção: Center" } as const;
const STATE_LABEL = { idle: "", waiting: "esperando o Revive", going: "voltando ao Center", healing: "curando" } as const;

/** Quadrado do Pokémon Foco no card da conta: sprite, nível, HP e o que a proteção está fazendo. */
export function FocusSquare({ focus }: { focus?: FocusCard | null }) {
  if (!focus) return null;
  const pct = focus.maxHp > 0 ? Math.max(0, Math.min(100, (focus.hp / focus.maxHp) * 100)) : 0;
  const dead = focus.inTeam && focus.hp <= 0;
  return (
    <div
      className={`mt-1.5 flex items-center gap-2 rounded-lg border px-2 py-1.5 ${dead ? "border-poke-red/70" : "border-line/60"}`}
      title={`Pokémon Foco · ${MODE_LABEL[focus.mode]}`}
    >
      <PokemonSprite looktype={focus.looktype} size={36} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between gap-2 text-xs">
          <span className="truncate font-bold">
            <Shield size={11} className="mr-1 inline text-poke-gold" aria-hidden />
            {focus.inTeam ? `${focus.name} · Nv. ${focus.level}` : "Foco fora da equipe"}
          </span>
          <span className="tnum shrink-0 text-mute">{focus.inTeam ? `${focus.hp}/${focus.maxHp}` : ""}</span>
        </div>
        <div className="mt-0.5 h-1.5 overflow-hidden rounded bg-line/50" role="progressbar" aria-label="HP do Foco" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
          <div className={`h-full ${dead ? "bg-poke-red" : "bg-poke-green"}`} style={{ width: `${pct}%` }} />
        </div>
        <div className="mt-0.5 truncate text-[11px] text-mute">
          {MODE_LABEL[focus.mode]}
          {STATE_LABEL[focus.state] && <b className="text-poke-gold"> · {STATE_LABEL[focus.state]}</b>}
        </div>
      </div>
    </div>
  );
}
