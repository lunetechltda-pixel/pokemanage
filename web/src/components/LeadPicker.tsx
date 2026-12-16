import { Check } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText } from "@/components/form";
import { Popover } from "@/components/Popover";
import { PokemonSprite, ShinyMark } from "@/components/Sprites";
import { teamApi, type TeamMember } from "@/lib/team";
import type { AccountSnapshot } from "@/lib/types";
import { justDragged } from "@/lib/useCardOrder";
import { fmtShort } from "@/lib/utils";
import { xpBonusLabel, xpBonusTitle } from "@/lib/xpBonus";

/** A foto do Pokémon líder, com o bônus de XP ativo da conta em cima (só a %; o XP por hora fica nas métricas). Clicar abre a equipe para trocar o líder. */
export function LeadPicker({ acc, small = false, big = false, dense = false, ring }: { acc: AccountSnapshot; small?: boolean; /** Sprite grande (cartão Padrão). */ big?: boolean; /** Cartão enxuto: foto pequena e o selo de XP por cima dela. */ dense?: boolean; /** Cor da borda de destaque em volta do Pokémon. */ ring?: string }) {
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [team, setTeam] = useState<TeamMember[] | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const pk = acc.pokemon;
  const online = acc.status === "online";
  const close = useCallback(() => setOpen(false), []);

  // Relê a equipe ao abrir e quando o líder muda.
  useEffect(() => {
    if (!open) return;
    let live = true;
    teamApi
      .list(acc.id)
      .then((r) => live && setTeam(r.team))
      .catch((e) => live && setMsg(errorText(e, "Não consegui ler a equipe.")));
    return () => {
      live = false;
    };
  }, [open, acc.id, pk?.name, pk?.level]);

  const pick = async (member: TeamMember) => {
    if (member.active) return close();
    setBusy(true);
    setMsg("");
    try {
      await teamApi.lead(acc.id, member.id);
      close();
    } catch (e) {
      setMsg(errorText(e, "Não consegui trocar."));
    } finally {
      setBusy(false);
    }
  };

  const size = dense ? 30 : small ? 40 : big ? 76 : 52;
  return (
    <div className={`flex shrink-0 flex-col items-center gap-1 ${dense ? "relative" : ""}`}>
      {/* Fora do jogo o selo só fica invisível: o cartão não muda de altura. */}
      <span aria-hidden={!online} className={`tnum whitespace-nowrap rounded-full px-1.5 py-0.5 text-[10px] font-bold leading-none ${dense ? "absolute -bottom-1.5 left-1/2 z-10 -translate-x-1/2 scale-90 shadow " : ""}${online ? "" : "invisible "}${acc.xpBonus && acc.xpBonus.trainerPct > 0 ? "bg-poke-green text-void" : "bg-raised text-mute"}`} title={xpBonusTitle(acc.xpBonus)}>
        {xpBonusLabel(acc.xpBonus)}
      </span>
      <button
        ref={anchor}
        type="button"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={`Trocar o Pokémon líder de ${acc.nick}`}
        title="Trocar o Pokémon líder"
        onClick={() => {
          if (justDragged()) return;
          setMsg("");
          setOpen(!open);
        }}
        style={ring ? { borderColor: ring, borderWidth: 3, boxShadow: `0 0 0 3px color-mix(in srgb, ${ring} 16%, transparent), 0 0 20px -4px ${ring}` } : undefined}
        className={`flex items-center justify-center rounded-full border bg-tile transition-colors ${ring ? "" : "border-line hover:border-edge"} ${dense ? "size-10" : small ? "size-11" : big ? "size-[5.75rem] sm:size-[6.5rem]" : "size-14"}`}
      >
        <PokemonSprite looktype={pk?.looktype} size={size} />
      </button>
      {open && (
        <Popover anchor={anchor} label="Equipe" onClose={close}>
          <p className="px-2 pb-1.5 pt-1 text-xs text-mute">Quem vai na frente</p>
          {team === null && !msg && <p className="px-2 py-3 text-sm text-mute">Carregando a equipe…</p>}
          {team?.length === 0 && <p className="px-2 py-3 text-sm text-mute">Nenhum Pokémon na equipe.</p>}
          <ul className="w-64">
            {team?.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  disabled={busy || !p.usable || !online}
                  onClick={() => void pick(p)}
                  className={`flex w-full items-center gap-2.5 rounded-xl px-2 py-1.5 text-left disabled:opacity-45 ${p.active ? "bg-edge/15" : "hover:bg-raised"}`}
                >
                  <PokemonSprite looktype={p.looktype} size={36} />
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-1 text-sm font-medium">
                      <span className="truncate">{p.name}</span>
                      {p.shiny && <ShinyMark />}
                    </span>
                    <span className="tnum block text-xs text-mute">
                      Nv. {fmtShort(p.level)}
                      {!p.usable ? ", nível alto demais" : p.hp <= 0 ? ", desmaiado" : ""}
                    </span>
                  </span>
                  {p.active && <Check className="size-4 shrink-0 text-poke-gold" aria-label="Líder atual" />}
                </button>
              </li>
            ))}
          </ul>
          {msg && <p role="alert" className="w-64 px-2 py-1.5 text-xs text-poke-red">{msg}</p>}
        </Popover>
      )}
    </div>
  );
}
