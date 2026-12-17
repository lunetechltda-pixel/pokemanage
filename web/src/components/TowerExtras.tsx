/** Partes da aba da Torre que cuidam de escolhas: o alvo das vantagens do chefe e o Top Catch. */
import { Target, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Labeled, NumberField, errorText } from "@/components/form";
import type { TopCatchCfg } from "@/lib/activities";
import { towerRaidApi, type TowerRaidData } from "@/lib/towerRaid";

/** Nomes que o jogo mostra no modal do chefe (andar 10, "Escolha uma vantagem"); o id exato só é conhecido quando o jogo o oferece. */
export const OPTION_LABEL: Record<string, string> = { dano: "Dano", cura: "Curar a equipe" };
const OPTION_HINT: Record<string, string> = {
  cura: "+15% da vida máxima em cada Pokémon de pé",
  reviver: "volta um Pokémon com 5% da vida",
  aoe: "os golpes acertam o alvo e os 8 quadrados em volta até o fim da subida",
};
const kindOf = (id: string): "reviver" | "aoe" | null => (/reviv/i.test(id) ? "reviver" : /aoe|3x3|area|área/i.test(id) ? "aoe" : null);

export function optionLabel(id: string): string {
  if (OPTION_LABEL[id]) return OPTION_LABEL[id];
  const k = kindOf(id);
  if (k === "reviver") return "Reviver um Pokémon";
  if (k === "aoe") return "AoE 3×3";
  return id.charAt(0).toUpperCase() + id.slice(1);
}

export function optionHint(id: string): string | undefined {
  return OPTION_HINT[id] ?? (kindOf(id) ? OPTION_HINT[kindOf(id)!] : undefined);
}

/** Vantagens que pedem um Pokémon (reviver e AoE 3×3): em qual Pokémon da equipe de cada conta aplicar. */
export function BossTargets({ accounts, nickOf }: { accounts: string[]; nickOf: (a: string) => string }) {
  const [cards, setCards] = useState<Record<string, TowerRaidData>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const load = useCallback(() => {
    for (const a of accounts) {
      towerRaidApi.get(a).then((c) => setCards((old) => ({ ...old, [a]: c })), () => undefined);
    }
  }, [accounts]);
  useEffect(load, [load]);

  const pick = async (a: string, opt: string, id: number | null) => {
    const card = cards[a];
    const targets = { ...(card?.targets ?? {}) };
    if (id == null) delete targets[opt];
    else targets[opt] = id;
    try {
      const next = await towerRaidApi.saveTargets(a, targets);
      setCards((old) => ({ ...old, [a]: { ...old[a], ...next } }));
      setMsg({ ok: true, text: "Alvo salvo." });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    }
  };

  const rows = accounts.map((a) => ({ a, card: cards[a] })).filter((r) => r.card);
  const withTarget = (c: TowerRaidData) => (c.options ?? []).map((o) => o.id).filter((id) => kindOf(id) || (c.frames ?? {})[id]);
  const any = rows.some((r) => withTarget(r.card).length > 0);
  return (
    <details className="rounded-xl border border-line bg-tile/40 p-3">
      <summary className="flex cursor-pointer items-center gap-1.5 text-sm font-medium">
        <Target className="size-4 text-poke-gold" aria-hidden /> Alvo das vantagens do chefe, por conta
      </summary>
      <div className="mt-3 space-y-3 text-sm">
        {!any && (
          <p className="text-xs text-mute">
            “Reviver um Pokémon” e “AoE 3×3” aparecem aqui depois que o jogo as oferecer pela primeira vez na conta (ao limpar o andar 10).
          </p>
        )}
        {rows.map(({ a, card }) =>
          withTarget(card).map((opt) => {
            const known = !!(card.frames ?? {})[opt];
            return (
              <div key={`${a}:${opt}`} className="space-y-1">
                <Labeled label={`${nickOf(a)} · ${optionLabel(opt)}`}>
                  <select className="field w-full" value={card.targets?.[opt] ?? ""} onChange={(e) => void pick(a, opt, e.target.value ? Number(e.target.value) : null)}>
                    <option value="">Não escolher Pokémon</option>
                    {(card.team ?? []).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} Nv. {p.level}
                        {p.hp <= 0 ? " (caído)" : ""}
                      </option>
                    ))}
                  </select>
                </Labeled>
                {!known && (
                  <p className="text-xs text-poke-yellow">
                    Ainda não sei como o jogo recebe esse alvo: escolha essa vantagem uma vez pela janela do jogo e eu aprendo o formato. Até lá o bot passa para a próxima marcada.
                  </p>
                )}
              </div>
            );
          }),
        )}
        {msg && <p role="status" className={`text-xs ${msg.ok ? "text-poke-green" : "text-poke-red"}`}>{msg.text}</p>}
      </div>
    </details>
  );
}

export function TopCatchFields({ cfg, onChange, conflicts }: { cfg: TopCatchCfg; onChange: (patch: Partial<TopCatchCfg>) => void; conflicts: string[] }) {
  const [text, setText] = useState(cfg.species.join("\n"));
  return (
    <div className="space-y-3 border-t border-line pt-3">
      <Labeled label="Espécies da semana (uma por linha, nome em inglês, na ordem)">
        <textarea
          className="field min-h-24 w-full resize-y"
          value={text}
          placeholder={"Pidgey\nRattata\nZubat"}
          onChange={(e) => {
            setText(e.target.value);
            onChange({ species: e.target.value.split(/[\n,;]+/).map((s) => s.trim()).filter(Boolean) });
          }}
        />
      </Labeled>
      <div className="grid grid-cols-2 gap-3">
        <Labeled label="Começa entre (a partir de)">
          <input type="time" className="field tnum w-full" value={cfg.start} onChange={(e) => e.target.value && onChange({ start: e.target.value })} />
        </Labeled>
        <Labeled label="Começa entre (até)">
          <input type="time" className="field tnum w-full" value={cfg.end} onChange={(e) => e.target.value && onChange({ end: e.target.value })} />
        </Labeled>
        <Labeled label="Duração mínima (min)">
          <NumberField className="w-full" min={1} value={cfg.durMin} onChange={(durMin) => onChange({ durMin })} />
        </Labeled>
        <Labeled label="Duração máxima (min)">
          <NumberField className="w-full" min={1} value={cfg.durMax} onChange={(durMax) => onChange({ durMax })} />
        </Labeled>
        <Labeled label="Capturas mínimas">
          <NumberField className="w-full" min={1} value={cfg.capMin} onChange={(capMin) => onChange({ capMin })} />
        </Labeled>
        <Labeled label="Capturas máximas">
          <NumberField className="w-full" min={1} value={cfg.capMax} onChange={(capMax) => onChange({ capMax })} />
        </Labeled>
      </div>
      <Labeled label="Mortes sem nenhuma captura para passar à próxima espécie">
        <NumberField className="w-28" min={1} value={cfg.maxDeaths} onChange={(maxDeaths) => onChange({ maxDeaths })} />
      </Labeled>
      <p className="text-xs text-mute">
        Todo dia a conta sorteia a hora, a duração e quantas capturas faz, dentro destes limites. Ordem de prioridade: Prey, depois Top Catch, depois a hunt do perfil. O horário não pode bater com o da Torre.
      </p>
      {conflicts.map((c) => (
        <p key={c} role="alert" className="flex items-start gap-1.5 text-xs text-poke-yellow">
          <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {c}
        </p>
      ))}
    </div>
  );
}
