import { Shield } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { PokemonSprite } from "@/components/Sprites";
import { focusApi, type AntiWipeMode, type FocusData } from "@/lib/focus";
import { everyWhileVisible } from "@/lib/visible";

const MODES: { id: AntiWipeMode; label: string; hint: string }[] = [
  { id: "off", label: "Desligada", hint: "Não faz nada quando o Foco morre." },
  { id: "revive", label: "Revive", hint: "Usa o Revive automático do jogo. Se o Foco não voltar, recua ao Center." },
  { id: "center", label: "Center", hint: "Ao morrer o Foco, volta ao Center, cura o time e retorna à mesma hunt." },
];
const fmtTime = (ts: number) => new Date(ts * 1000).toLocaleTimeString("pt-BR");

/** Pokémon Foco + proteção anti-wipe de UMA conta (o Foco é daquela conta), com o log de execução. */
export function FocusBox({ accId, nick }: { accId: string; nick: string }) {
  const [data, setData] = useState<FocusData | null>(null);
  const [focus, setFocus] = useState<number | null>(null);
  const [mode, setMode] = useState<AntiWipeMode>("off");
  const [dirty, setDirty] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(
    () =>
      focusApi
        .get(accId)
        .then((d) => {
          setData(d);
          setDirty((was) => {
            if (!was) {
              setFocus(d.focusId);
              setMode(d.mode);
            }
            return was;
          });
        })
        .catch(() => undefined),
    [accId],
  );
  useEffect(() => {
    setDirty(false);
    void load();
    return everyWhileVisible(() => void load(), 3000);
  }, [load]);

  const save = async () => {
    setMsg(null);
    try {
      await focusApi.save(accId, focus, mode);
      setDirty(false);
      setMsg({ ok: true, text: "Salvo." });
      await load();
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Não consegui salvar." });
    }
  };

  const team = data?.team ?? [];
  return (
    <section className="card space-y-3 p-3 sm:p-4" aria-label={`Pokémon Foco de ${nick}`}>
      <div className="flex items-center gap-2">
        <Shield size={16} className="text-poke-gold" aria-hidden />
        <h2 className="text-base font-extrabold">Pokémon Foco e proteção anti-wipe · {nick}</h2>
      </div>
      <p className="text-xs text-mute">
        O Foco é o Pokémon principal que está upando. Quando ele morre, a proteção evita que o time fraco entre e morra um por um.
      </p>

      {team.length === 0 ? (
        <p className="text-xs text-mute">Esperando o jogo mandar a equipe desta conta…</p>
      ) : (
        <div role="radiogroup" aria-label="Pokémon Foco" className="grid grid-cols-2 gap-1.5 sm:grid-cols-3 lg:grid-cols-6">
          {team.map((p) => {
            const on = p.id === focus;
            return (
              <button
                key={p.id}
                type="button"
                role="radio"
                aria-checked={on}
                onClick={() => {
                  setFocus(on ? null : p.id);
                  if (on) setMode("off");
                  setDirty(true);
                  setMsg(null);
                }}
                className={`flex flex-col items-center gap-0.5 rounded-lg border-2 px-1 py-1.5 text-center ${on ? "border-poke-gold bg-poke-gold/10" : "border-line bg-tile hover:border-poke-gold/60"}`}
              >
                <PokemonSprite looktype={p.looktype} size={40} />
                <span className="w-full truncate text-[11px] font-bold">{p.name}</span>
                <span className="tnum text-[11px] text-mute">Nv. {p.level}</span>
              </button>
            );
          })}
        </div>
      )}

      <fieldset className="space-y-1.5">
        <legend className="mb-1 text-xs font-extrabold uppercase tracking-wide text-mute">Quando o Foco morrer</legend>
        {MODES.map((m) => (
          <label key={m.id} className="flex items-start gap-2 text-sm">
            <input
              type="radio"
              name={`aw-${accId}`}
              checked={mode === m.id}
              disabled={m.id !== "off" && focus === null}
              onChange={() => {
                setMode(m.id);
                setDirty(true);
                setMsg(null);
              }}
              className="mt-1 accent-poke-gold"
            />
            <span>
              <b>{m.label}</b> <span className="text-xs text-mute">{m.hint}</span>
            </span>
          </label>
        ))}
        {focus === null && <p className="text-xs text-mute">Escolha o Pokémon Foco para ligar a proteção.</p>}
      </fieldset>

      <div className="flex flex-wrap items-center gap-2">
        <button type="button" disabled={!dirty} onClick={() => void save()} className="min-h-9 rounded-lg border border-poke-gold bg-tile px-3 py-1.5 text-sm font-bold disabled:opacity-50">
          Salvar proteção
        </button>
        {msg && (
          <span role="status" className={`text-xs font-bold ${msg.ok ? "text-poke-green" : "text-poke-red"}`}>
            {msg.text}
          </span>
        )}
      </div>

      <div>
        <h3 className="mb-1 text-xs font-extrabold uppercase tracking-wide text-mute">Log de execução</h3>
        {(data?.log.length ?? 0) === 0 ? (
          <p className="text-xs text-mute">Nada aconteceu ainda.</p>
        ) : (
          <ul className="max-h-40 space-y-0.5 overflow-y-auto rounded-lg border border-line bg-tile/40 p-2 text-xs" aria-label="Log da proteção">
            {[...(data?.log ?? [])].reverse().map((e, i) => (
              <li key={i}>
                <span className="tnum text-mute">{fmtTime(e.ts)}</span> {e.text}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
