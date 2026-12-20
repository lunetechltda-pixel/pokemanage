/** Partes da aba da Torre e do Top Catch: prioridade do chefe por slot, alvo das vantagens e a lista visual de espécies. */
import { Reorder, useDragControls } from "framer-motion";
import { Check, GripVertical, HeartPulse, Search, Sparkles, Swords, Target, Zap } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { PokemonSprite } from "@/components/Sprites";
import { Switch } from "@/components/bossUi";
import { Labeled, NumberField, errorText } from "@/components/form";
import { SLOTS, topCatchApi, type TopCatchRate, type BossBlock, type CapturableSpecies, type TopCatchCfg, type TowerBoss } from "@/lib/activities";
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

// ---------------------------------------------------------------- prioridade do chefe, por slot
const BLOCK: Record<BossBlock, { title: string; hint: string; icon: typeof Swords }> = {
  reviver: { title: "Reviver um Pokémon", hint: "Volta um Pokémon caído com 5% da vida.", icon: Zap },
  curar: { title: "Curar a equipe (+15% da vida)", hint: "Cura todos os Pokémon de pé em 15% da vida máxima.", icon: HeartPulse },
  aoe: { title: "Buff de dano · AoE 3×3", hint: "Os golpes do Pokémon acertam o alvo e os 8 quadrados em volta até o fim da subida.", icon: Sparkles },
};

type TeamSlot = NonNullable<TowerRaidData["team"]>[number];

/** Os cinco slots da equipe de uma conta: quem está em cada um (para ligar o número ao Pokémon). */
function SlotStrip({ team }: { team: TeamSlot[] }) {
  return (
    <ol className="grid grid-cols-5 gap-1.5" aria-label="Equipe nos slots de 1 a 5">
      {SLOTS.map((n) => {
        const p = team.find((t) => t.slot === n);
        const pct = p && p.maxHp ? Math.max(0, Math.min(100, Math.round((p.hp * 100) / p.maxHp))) : p && p.hp > 0 ? 100 : 0;
        return (
          <li key={n} className={`flex min-w-0 flex-col items-center gap-0.5 rounded-xl border px-1 py-1.5 text-center ${p ? "border-line bg-tile" : "border-dashed border-line/60 opacity-60"}`}>
            <span className="tnum text-[11px] font-bold text-mute">Slot {n}</span>
            {p ? <PokemonSprite species={p.speciesId ?? undefined} size={40} /> : <span className="size-10" aria-hidden />}
            <span className="w-full truncate text-[11px]" title={p ? `${p.name}, nível ${p.level}` : "vazio"}>{p ? p.name : "vazio"}</span>
            {p && (
              <span className="h-1 w-full overflow-hidden rounded-full bg-void" role="img" aria-label={`Vida ${pct}%`}>
                <span className={`block h-full ${pct > 0 ? "bg-poke-green" : "bg-poke-red"}`} style={{ width: `${pct}%` }} />
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** Marcar quais slots (1 a 5) entram na regra. */
function SlotChecks({ label, slots, onChange }: { label: string; slots: number[]; onChange: (s: number[]) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={label}>
      {SLOTS.map((n) => {
        const on = slots.includes(n);
        return (
          <button
            key={n}
            type="button"
            role="checkbox"
            aria-checked={on}
            onClick={() => onChange(on ? slots.filter((s) => s !== n) : [...slots, n].sort())}
            className={`tnum inline-flex size-9 items-center justify-center gap-0.5 rounded-lg border text-sm font-bold transition-colors ${on ? "border-edge bg-edge/15 text-fg" : "border-line text-mute hover:text-fg"}`}
          >
            {on && <Check className="size-3" aria-hidden />}
            {n}
          </button>
        );
      })}
    </div>
  );
}

/** A ordem de prioridade dos slots: arrastar os números muda quem vem primeiro. Slot desmarcado fica apagado e é ignorado. */
function SlotOrder({ label, order, enabled, onChange, names }: { label: string; order: number[]; enabled: number[]; onChange: (o: number[]) => void; names: Record<number, string> }) {
  const used = order.filter((n) => enabled.includes(n));
  return (
    <div className="space-y-1">
      <p className="text-xs text-mute">{label}</p>
      <Reorder.Group axis="x" values={order} onReorder={onChange} className="m-0 flex list-none flex-wrap gap-1.5 p-0" aria-label={label}>
        {order.map((n, i) => (
          <Reorder.Item
            key={n}
            value={n}
            title={names[n] ? `Slot ${n}: ${names[n]}` : `Slot ${n}`}
            className={`tnum flex h-9 min-w-9 cursor-grab touch-none select-none items-center justify-center gap-1 rounded-lg border px-2 text-sm font-bold active:cursor-grabbing ${enabled.includes(n) ? "border-edge bg-edge/15 text-fg" : "border-line text-mute opacity-50"}`}
          >
            <GripVertical className="size-3 opacity-60" aria-hidden />
            {n}
            {i < order.length - 1 && <span className="sr-only">, depois</span>}
          </Reorder.Item>
        ))}
      </Reorder.Group>
      <p className="text-xs text-mute">
        {used.length ? <>Ordem: <b className="tnum text-fg">{used.join(" → ")}</b>{used.length < SLOTS.length ? ` (os demais ficam de fora)` : ""}</> : "Nenhum slot marcado: este bloco não age."}
      </p>
    </div>
  );
}

function BlockCard({ block, index, boss, onChange, names }: { block: BossBlock; index: number; boss: TowerBoss; onChange: (b: TowerBoss) => void; names: Record<number, string> }) {
  const controls = useDragControls();
  const { title, hint, icon: Icon } = BLOCK[block];
  return (
    <Reorder.Item value={block} dragListener={false} dragControls={controls} className="list-none rounded-xl border border-line bg-surface p-3" aria-label={`${index + 1}º: ${title}`}>
      <div className="flex items-start gap-2">
        <button type="button" className="mt-0.5 flex size-8 shrink-0 cursor-grab touch-none items-center justify-center rounded-lg border border-line text-mute hover:text-fg active:cursor-grabbing" aria-label={`Arrastar para mudar a prioridade de ${title}`} onPointerDown={(e) => controls.start(e)}>
          <GripVertical className="size-4" aria-hidden />
        </button>
        <span className="tnum mt-1 flex size-6 shrink-0 items-center justify-center rounded-full bg-teal-deep text-xs font-bold" aria-hidden>{index + 1}</span>
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-1.5 text-sm font-semibold">
            <Icon className="size-4 text-poke-gold" aria-hidden /> {title}
          </p>
          <p className="text-xs text-mute">{hint}</p>
        </div>
      </div>
      <div className="mt-3 space-y-3 pl-0 sm:pl-10">
        {block === "reviver" && (
          <>
            <Labeled label="Slots que podem receber o revive">
              <SlotChecks label="Slots que podem receber o revive" slots={boss.revive.slots} onChange={(slots) => onChange({ ...boss, revive: { ...boss.revive, slots } })} />
            </Labeled>
            <SlotOrder label="Quem revive primeiro (arraste os números)" order={boss.revive.order} enabled={boss.revive.slots} names={names} onChange={(order) => onChange({ ...boss, revive: { ...boss.revive, order } })} />
            <p className="text-xs text-mute">Se os slots marcados caírem, o revive segue exatamente essa ordem. Slot desmarcado nunca gasta revive.</p>
          </>
        )}
        {block === "curar" && (
          <>
            <div className="flex flex-wrap items-center gap-3">
              <Labeled label="Curar quando a vida estiver em (ou abaixo de)">
                <span className="flex items-center gap-2">
                  <input type="range" min={1} max={100} value={boss.heal.pct} aria-label="Porcentagem de vida para curar" className="w-40 accent-[#2EEBC8]" onChange={(e) => onChange({ ...boss, heal: { ...boss.heal, pct: Number(e.target.value) } })} />
                  <NumberField className="w-20" min={1} value={boss.heal.pct} label="Porcentagem de vida" onChange={(pct) => onChange({ ...boss, heal: { ...boss.heal, pct: Math.min(100, Math.max(1, Math.round(pct))) } })} />
                  <span className="text-sm text-mute">%</span>
                </span>
              </Labeled>
            </div>
            <Labeled label="Slots que ativam a regra">
              <SlotChecks label="Slots que ativam a cura" slots={boss.heal.slots} onChange={(slots) => onChange({ ...boss, heal: { ...boss.heal, slots } })} />
            </Labeled>
            <p className="text-xs text-mute">Só cura se algum slot marcado estiver vivo e com a vida em {boss.heal.pct}% ou menos. Com 100%, cura sempre.</p>
          </>
        )}
        {block === "aoe" && (
          <>
            <Labeled label="Slots que podem receber o buff">
              <SlotChecks label="Slots que podem receber o AoE" slots={boss.aoe.slots} onChange={(slots) => onChange({ ...boss, aoe: { ...boss.aoe, slots } })} />
            </Labeled>
            <SlotOrder label="Quem recebe primeiro (arraste os números)" order={boss.aoe.order} enabled={boss.aoe.slots} names={names} onChange={(order) => onChange({ ...boss, aoe: { ...boss.aoe, order } })} />
            <Labeled label="Quantos Pokémon podem receber o buff na subida">
              <NumberField className="w-24" min={1} value={boss.aoe.limit} label="Limite do AoE" onChange={(limit) => onChange({ ...boss, aoe: { ...boss.aoe, limit: Math.min(5, Math.max(1, Math.round(limit))) } })} />
            </Labeled>
            <p className="text-xs text-mute">Se o jogo não deixar pôr o buff de novo no mesmo Pokémon, ou o limite já foi atingido, passa para o próximo da ordem; sem nenhum possível, cura a equipe.</p>
          </>
        )}
      </div>
    </Reorder.Item>
  );
}

/** "No andar de chefe, o que fazer primeiro": três blocos que se arrastam, cada um olhando a equipe por slot. */
export function BossPriority({ boss, onChange, accounts, nickOf, title = "Andar de chefe (10, 20, 30…): o que fazer primeiro", team: given }: {
  boss: TowerBoss;
  onChange: (b: TowerBoss) => void;
  accounts: string[];
  nickOf: (a: string) => string;
  title?: string;
  /** Equipe já carregada por quem chama (a aba Torre tem vários blocos e busca uma vez só). */
  team?: TeamSlot[];
}) {
  const [acc, setAcc] = useState("");
  const [loaded, setTeam] = useState<TeamSlot[]>([]);
  const team = given ?? loaded;
  const current = accounts.includes(acc) ? acc : (accounts[0] ?? "");
  useEffect(() => {
    if (!current || given) return;
    let alive = true;
    towerRaidApi.get(current).then((c) => alive && setTeam(c.team ?? []), () => alive && setTeam([]));
    return () => {
      alive = false;
    };
  }, [current, given]);
  const names = useMemo(() => Object.fromEntries(team.filter((t) => t.slot).map((t) => [t.slot as number, t.name])), [team]);

  return (
    <fieldset className="space-y-3 rounded-xl border border-line bg-tile/40 p-3">
      <legend className="px-1 text-sm font-medium">{title}</legend>
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs text-mute">
          O jogo oferece curar a equipe, reviver um Pokémon ou AoE 3×3 (o padrão do jogo é curar). Com a prioridade ligada, o bot avalia os três blocos na ordem abaixo, olhando a equipe por slot; se nada servir, cura a equipe.
        </p>
        <Switch label="Usar a prioridade por slot no andar de chefe" on={boss.on} onChange={(on) => onChange({ ...boss, on })} />
      </div>
      {boss.on && (
        <>
          <div className="space-y-2">
            {accounts.length > 1 && (
              <div className="flex flex-wrap items-center gap-1.5" role="radiogroup" aria-label="Conta da equipe">
                {accounts.map((a) => (
                  <button key={a} type="button" role="radio" aria-checked={a === current} onClick={() => setAcc(a)} className={`rounded-full border px-3 py-1 text-sm ${a === current ? "border-edge bg-edge/15 text-fg" : "border-line text-mute hover:text-fg"}`}>
                    {nickOf(a)}
                  </button>
                ))}
              </div>
            )}
            {current ? <SlotStrip team={team} /> : <p className="text-xs text-poke-yellow">Marque uma conta no perfil para ver quem está em cada slot.</p>}
            <p className="text-xs text-mute">O número do slot é a posição na equipe do jogo. Para trocar a posição, arrume a equipe no jogo.</p>
          </div>
          <Reorder.Group axis="y" values={boss.order} onReorder={(order) => onChange({ ...boss, order: order as BossBlock[] })} className="m-0 space-y-2 p-0" aria-label="Ordem de prioridade dos blocos">
            {boss.order.map((b, i) => (
              <BlockCard key={b} block={b} index={i} boss={boss} onChange={onChange} names={names} />
            ))}
          </Reorder.Group>
          <p className="text-xs text-mute">
            Ordem atual: {boss.order.map((b) => BLOCK[b].title.split(" (")[0]).join(" → ")}. Se uma opção falhar ou o tempo do jogo (cerca de 17 s) estiver acabando, o bot escolhe “Curar a equipe” sozinho.
          </p>
          <p className="text-xs text-poke-yellow">
            Reviver e AoE só aparecem para o bot depois que o jogo as oferecer pela primeira vez na conta, e o alvo só é enviado no formato que a janela do jogo já mostrou: escolha cada uma uma vez pela janela do jogo para o bot aprender. Até lá, ele passa para a próxima prioridade.
          </p>
        </>
      )}
    </fieldset>
  );
}

/** Alvo fixo das vantagens do chefe, por conta (usado quando a prioridade por slot está desligada). */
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
        <Target className="size-4 text-poke-gold" aria-hidden /> Alvo fixo das vantagens do chefe, por conta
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

// ---------------------------------------------------------------- Top Catch
/** As espécies da semana como no jogo: uma grade de ícones, cada uma liga/desliga. Sem digitar nomes. */
function SpeciesPicker({ selected, onChange }: { selected: string[]; onChange: (names: string[]) => void }) {
  const [all, setAll] = useState<CapturableSpecies[] | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [onlyOn, setOnlyOn] = useState(false);
  useEffect(() => {
    topCatchApi.species().then((r) => setAll(r.species), (e) => setError(errorText(e, "Não consegui listar as espécies.")));
  }, []);

  // Nomes marcados que a lista não tem (ex.: de um perfil antigo) continuam na grade, no fim.
  const list = useMemo(() => {
    const known = new Set((all ?? []).map((s) => s.name.toLowerCase()));
    const extra = selected.filter((n) => !known.has(n.toLowerCase())).map((name) => ({ id: 0, name, level: 0 }));
    return [...(all ?? []), ...extra];
  }, [all, selected]);
  const on = useMemo(() => new Set(selected.map((n) => n.toLowerCase())), [selected]);
  const q = query.trim().toLowerCase();
  const shown = list.filter((s) => (!q || s.name.toLowerCase().includes(q)) && (!onlyOn || on.has(s.name.toLowerCase())));
  const inOrder = (names: Set<string>) => list.filter((s) => names.has(s.name.toLowerCase())).map((s) => s.name);
  const toggle = (name: string) => {
    const next = new Set(on);
    if (next.has(name.toLowerCase())) next.delete(name.toLowerCase());
    else next.add(name.toLowerCase());
    onChange(inOrder(next));
  };
  const markShown = (value: boolean) => {
    const next = new Set(on);
    for (const s of shown) value ? next.add(s.name.toLowerCase()) : next.delete(s.name.toLowerCase());
    onChange(inOrder(next));
  };

  return (
    <div className="space-y-2" role="group" aria-label="Espécies da semana">
      <div className="flex flex-wrap items-center gap-2">
        <label className="relative min-w-0 flex-1 basis-48">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-mute" aria-hidden />
          <input className="field w-full !pl-8" placeholder="Procurar espécie" aria-label="Procurar espécie" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <button type="button" className="btn" onClick={() => markShown(true)}>Marcar todos</button>
        <button type="button" className="btn" onClick={() => markShown(false)}>Desmarcar todos</button>
        <label className="flex items-center gap-1.5 text-xs text-mute">
          <input type="checkbox" className="size-4 accent-teal" checked={onlyOn} onChange={(e) => setOnlyOn(e.target.checked)} /> Só as marcadas
        </label>
      </div>
      <p className="text-xs text-mute">
        <b className="tnum text-fg">{selected.length}</b> de {list.length} marcadas. A lista mostra o que dá para capturar nas hunts liberadas das contas online; sem taxa medida, a run segue a ordem da grade.
      </p>
      {error && <p className="text-xs text-poke-red">{error}</p>}
      {!all && !error && <p className="text-sm text-mute">Carregando as espécies…</p>}
      <ul className="m-0 grid max-h-96 list-none grid-cols-[repeat(auto-fill,minmax(5.5rem,1fr))] gap-1.5 overflow-y-auto p-0.5">
        {shown.map((s) => {
          const checked = on.has(s.name.toLowerCase());
          return (
            <li key={`${s.id}:${s.name}`}>
              <button
                type="button"
                role="checkbox"
                aria-checked={checked}
                title={s.level ? `${s.name} (hunt a partir do nível ${s.level})` : s.name}
                onClick={() => toggle(s.name)}
                className={`relative flex w-full flex-col items-center gap-0.5 rounded-xl border px-1 py-1.5 transition-colors ${checked ? "border-edge bg-edge/15" : "border-line bg-tile opacity-70 hover:opacity-100"}`}
              >
                {checked && <Check className="absolute right-1 top-1 size-3.5 text-poke-green" aria-hidden />}
                <PokemonSprite species={s.id || undefined} size={44} />
                <span className="w-full truncate text-center text-[11px]">{s.name}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {shown.length === 0 && all && <p className="text-sm text-mute">Nenhuma espécie com esse filtro.</p>}
    </div>
  );
}

/** Quando o Top Catch roda: pergunta logo abaixo do liga/desliga; o horário só aparece quando é "específico". */
export function TopCatchSchedule({ cfg, onChange }: { cfg: TopCatchCfg; onChange: (patch: Partial<TopCatchCfg>) => void }) {
  const mode = cfg.scheduleMode ?? "window";
  const time = (label: string, value: string, set: (v: string) => void) => (
    <input type="time" aria-label={label} className="field tnum w-28" value={value} onChange={(e) => e.target.value && set(e.target.value)} />
  );
  return (
    <div className="space-y-3 border-t border-line pt-3">
      <div className="flex flex-wrap items-center gap-2" role="radiogroup" aria-label="Quando o Top Catch roda">
        <span className="text-sm">Quando rodar?</span>
        {([["always", "Ativar sempre"], ["window", "Horário específico"]] as const).map(([id, label]) => (
          <button key={id} type="button" role="radio" aria-checked={mode === id} data-active={mode === id} className="btn" onClick={() => onChange({ scheduleMode: id })}>
            {label}
          </button>
        ))}
      </div>
      {mode === "window" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5 text-xs text-mute">
            Começa em uma hora sorteada entre
            <span className="flex items-center gap-2">
              {time("Top Catch: começa a partir de", cfg.start, (start) => onChange({ start }))}
              <span>e</span>
              {time("Top Catch: começa até", cfg.end, (end) => onChange({ end }))}
            </span>
          </div>
          <div className="flex flex-col gap-1.5 text-xs text-mute">
            E roda por (minutos), de X a Y
            <span className="flex items-center gap-2">
              <NumberField className="w-20" min={1} value={cfg.durMin} label="Duração mínima (min)" onChange={(durMin) => onChange({ durMin })} />
              <span>a</span>
              <NumberField className="w-20" min={1} value={cfg.durMax} label="Duração máxima (min)" onChange={(durMax) => onChange({ durMax })} />
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

/** As taxas de abates já medidas de cada conta, para escolher o mínimo sabendo o que ela rende. */
function MeasuredRates({ accounts, nickOf, unit }: { accounts: string[]; nickOf: (a: string) => string; unit: "min" | "h" }) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<Record<string, TopCatchRate[] | string>>({});
  const key = accounts.join(",");
  useEffect(() => {
    if (!open) return;
    for (const a of key ? key.split(",") : [])
      topCatchApi.rates(a).then(
        (r) => setRows((old) => ({ ...old, [a]: r.rates ?? [] })),
        (e) => setRows((old) => ({ ...old, [a]: errorText(e, "Conta desligada.") })),
      );
  }, [open, key]);
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer text-sm text-mute hover:text-fg">Abates medidos por conta</summary>
      <div className="mt-2 space-y-2 text-sm">
        {!accounts.length && <p className="text-mute">Marque uma conta neste perfil.</p>}
        {accounts.map((a) => {
          const list = rows[a];
          if (typeof list === "string") return <p key={a} className="text-mute">{nickOf(a)}: {list}</p>;
          const known = (list ?? []).filter((r) => r.perMin != null).sort((x, y) => y.perMin! - x.perMin!);
          return (
            <p key={a}>
              <b>{nickOf(a)}</b>:{" "}
              <span className="text-mute">
                {!list ? "carregando…" : known.length ? known.map((r) => `${r.name} ${(r.perMin! * (unit === "h" ? 60 : 1)).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}/${unit}`).join(", ") : "nenhuma espécie medida ainda (são precisos 3 minutos caçando na hunt dela)"}
                {list && known.length > 0 && known.length < list.length ? ` · ${list.length - known.length} sem medição` : ""}
              </span>
            </p>
          );
        })}
      </div>
    </details>
  );
}

export function TopCatchFields({ cfg, onChange, accounts, nickOf }: { cfg: TopCatchCfg; onChange: (patch: Partial<TopCatchCfg>) => void; accounts: string[]; nickOf: (a: string) => string }) {
  const unit = cfg.rateUnit ?? "min";
  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">Capturar espécies que faltam</p>
          <p className="text-xs text-mute">Varre do primeiro mapa até o mais alto que a conta alcança, pegando o que ainda não foi capturado nesta semana. Sem marcar nada.</p>
        </div>
        <Switch label="Capturar espécies que faltam" on={!!cfg.missing} onChange={(missing) => onChange({ missing })} />
      </div>
      {!cfg.missing && <SpeciesPicker selected={cfg.species} onChange={(species) => onChange({ species })} />}
      <div className="grid gap-3 sm:grid-cols-2">
        <Labeled label="Caçar até N capturas (0 = sem limite)">
          <NumberField className="w-28" min={0} value={cfg.until ?? cfg.capMax} onChange={(until) => onChange({ until })} />
        </Labeled>
        <div className="flex flex-col gap-1.5 text-xs text-mute">
          Mínimo de abates da espécie (0 = todas)
          <span className="flex flex-wrap items-center gap-2">
            <NumberField className="w-24" min={0} value={cfg.rateMin ?? 0} label="Mínimo de abates" onChange={(rateMin) => onChange({ rateMin })} />
            <select className="field" aria-label="Unidade dos abates" value={unit} onChange={(e) => onChange({ rateUnit: e.target.value as "min" | "h" })}>
              <option value="min">abates/minuto</option>
              <option value="h">abates/hora</option>
            </select>
          </span>
          <span className="flex flex-wrap gap-1.5" role="group" aria-label="Atalhos do mínimo de abates">
            {[0, 60, 120].map((n) => {
              const on = (cfg.rateMin ?? 0) === n && (n === 0 || unit === "min");
              return (
                <button key={n} type="button" className="btn" aria-pressed={on} data-active={on} onClick={() => onChange({ rateMin: n, rateUnit: "min" })}>
                  {n ? `${n}/min` : "Sem mínimo"}
                </button>
              );
            })}
          </span>
        </div>
        <Labeled label="Mortes sem captura para passar à próxima">
          <NumberField className="w-24" min={1} value={cfg.maxDeaths} onChange={(maxDeaths) => onChange({ maxDeaths })} />
        </Labeled>
      </div>
      <MeasuredRates accounts={accounts} nickOf={nickOf} unit={unit} />
      <p className="text-xs text-mute">
        {cfg.missing
          ? "A run segue a ordem do mapa; capturou, vai para a próxima. A espécie que, depois de medida, render menos que o mínimo é pulada."
          : "A run caça uma espécie da lista ainda não capturada na semana, da que você abate mais depressa para a mais lenta; capturou, vai para a próxima. A que ainda não tem medição é caçada depois das medidas."} Ordem de prioridade: Prey (se marcada na aba Prey), depois Top Catch, depois a hunt do perfil.
      </p>
    </div>
  );
}
