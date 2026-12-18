import { Castle, Fish, Gift, Plus, Swords, TriangleAlert, Users } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Switch } from "@/components/bossUi";
import { DeleteTrigger } from "@/components/DeleteButton";
import { Labeled, Notice, NumberField, errorText } from "@/components/form";
import { ActivityTimeline } from "@/components/ActivityTimeline";
import { BossPriority, BossTargets, TopCatchFields, optionHint, optionLabel } from "@/components/TowerExtras";
import { ConfirmDialog } from "@/components/ui";
import { activitiesApi, useActivityProfiles, type ActivityData, type ActivityProfiles, type TowerChoices } from "@/lib/activities";
import { PASSE_NIVEL_MIN, passState } from "@/lib/pass";
import { useAccountIds, useAccountsMap } from "@/lib/telemetry";
import { towerCost, type Shortage } from "@/lib/towerRaid";

/** `id` null: perfil novo, ainda não salvo. */
type Draft = { id: number | null; name: string; data: ActivityData };

const SHORTAGES: { id: Shortage; label: string }[] = [
  { id: "max", label: "Fazer o maior andar que os tokens pagarem" },
  { id: "buy", label: "Comprar o token mais barato no Market (ouro)" },
  { id: "skip", label: "Não entrar na Torre" },
];

const pad = (n: number) => String(n).padStart(2, "0");
const asTime = (t: { hour: number; minute: number }) => `${pad(t.hour)}:${pad(t.minute)}`;
const fromTime = (text: string) => {
  const [hour, minute] = text.split(":").map(Number);
  return Number.isInteger(hour) && Number.isInteger(minute) ? { hour, minute } : null;
};

const newDraft = (info: ActivityProfiles): Draft => {
  const names = new Set(info.profiles.map((p) => p.name.toLowerCase()));
  let name = "Minhas atividades";
  for (let n = 2; names.has(name.toLowerCase()); n++) name = `Minhas atividades ${n}`;
  return { id: null, name, data: info.default };
};

/** Um card por atividade, com o liga/desliga no canto de cima. Os ajustes só aparecem com ela ligada. */
function ActivityCard({ icon: Icon, title, desc, toggle, active, wide, children }: { icon: typeof Gift; title: string; desc: string; toggle?: { label: string; on: boolean; onChange: (v: boolean) => void }; active: boolean; wide?: boolean; children?: ReactNode }) {
  return (
    <section aria-label={title} className={`card flex min-w-0 flex-col gap-3 p-4 transition-colors sm:p-5 ${wide ? "lg:col-span-2" : ""} ${active ? "!border-teal-mid" : ""}`}>
      <header className="flex items-start gap-3">
        <span className={`flex size-10 shrink-0 items-center justify-center rounded-xl ${active ? "bg-teal-deep text-fg" : "bg-tile text-mute"}`}>
          <Icon className="size-5" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-base font-semibold">{title}</h2>
          <p className="text-sm text-mute">{desc}</p>
        </div>
        {toggle && <Switch label={toggle.label} on={toggle.on} onChange={toggle.onChange} />}
      </header>
      {children}
    </section>
  );
}

/** Linha com o próprio liga/desliga, para um card que tem duas automações. */
function ToggleRow({ title, desc, on, onChange, children }: { title: string; desc: string; on: boolean; onChange: (v: boolean) => void; children?: ReactNode }) {
  return (
    <div className="border-t border-line pt-3">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">{title}</p>
          <p className="text-xs text-mute">{desc}</p>
        </div>
        <Switch label={title} on={on} onChange={onChange} />
      </div>
      {on && children && <div className="mt-3 flex flex-wrap items-end gap-3">{children}</div>}
    </div>
  );
}

/** Lista de marcação: o que o bot pode escolher a cada andar com escolha. Nada marcado = o bot não escolhe. */
function TowerChecklist({ options, choices, onChange, bossByPriority }: { options: string[]; choices: TowerChoices; onChange: (c: TowerChoices) => void; bossByPriority: boolean }) {
  const all: { kind: keyof TowerChoices; title: string; hint: string }[] = [
    { kind: "chefe", title: "Andar de chefe (10, 20, 30…)", hint: "a cada 10 andares" },
    { kind: "comum", title: "Andares comuns", hint: "os demais com escolha" },
  ];
  // Com a prioridade por slot ligada, o andar de chefe é decidido pelos blocos arrastáveis, não por esta lista.
  const rows = bossByPriority ? all.filter((r) => r.kind === "comum") : all;
  const toggle = (kind: keyof TowerChoices, id: string) => {
    const has = choices[kind].includes(id);
    // Guarda na ordem da lista: a primeira marcada que o jogo oferecer é a escolhida.
    const next = options.filter((o) => (o === id ? !has : choices[kind].includes(o)));
    onChange({ ...choices, [kind]: next });
  };
  return (
    <fieldset className="space-y-2.5 rounded-xl border border-line bg-tile/40 p-3">
      <legend className="px-1 text-sm font-medium">O que escolher em cada andar</legend>
      <p className="text-xs text-mute">Marque o que o bot pode escolher. Com mais de uma marcada, vale a primeira da lista que o jogo oferecer; sem nenhuma, ele não escolhe e o jogo decide. {bossByPriority ? "O andar de chefe segue a prioridade por slot, logo acima." : "No andar de chefe (10, 20…) o jogo pede uma vantagem: curar a equipe (+15% da vida), reviver um Pokémon ou AoE 3×3 (as duas últimas entram na lista quando o jogo as oferecer)."}</p>
      {rows.map((r) => (
        <div key={r.kind} className="space-y-1.5">
          <p className="text-xs text-mute">{r.title}</p>
          <div className="flex flex-wrap gap-2">
            {options.map((id) => {
              const on = choices[r.kind].includes(id);
              return (
                <button
                  key={id}
                  type="button"
                  role="checkbox"
                  aria-checked={on}
                  onClick={() => toggle(r.kind, id)}
                  title={optionHint(id)}
                  className={`rounded-full border px-3 py-1 text-sm font-medium transition-colors ${on ? "border-edge bg-edge/15 text-fg" : "border-line text-mute hover:text-fg"}`}
                >
                  {on ? "✓ " : ""}
                  {optionLabel(id)}
                </button>
              );
            })}
          </div>
          {choices[r.kind].length === 0 && <p className="text-xs text-poke-yellow">Nada marcado: o bot não escolhe nos {r.hint}.</p>}
        </div>
      ))}
    </fieldset>
  );
}

const TOWER_STATE = { off: "Torre desligada", andamento: "Na Torre agora", agendada: "Entra", pendente: "Tentando entrar desde", feita: "Feita hoje. Próxima" } as const;

function Editor({ draft, info, onOpen, onNew, onSaved, onDeleted, reload }: { draft: Draft; info: ActivityProfiles; onOpen: (id: number) => void; onNew: () => void; onSaved: (d: Draft) => Promise<void>; onDeleted: () => Promise<void>; reload: () => Promise<unknown> }) {
  const ids = useAccountIds();
  const accounts = useAccountsMap();
  const [name, setName] = useState(draft.name);
  const [d, setD] = useState<ActivityData>(draft.data);
  const [saved, setSaved] = useState(() => JSON.stringify([draft.name, draft.data]));
  const [picked, setPicked] = useState<string[] | null>(null); // null: ainda segue o que está salvo
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [asking, setAsking] = useState(false);
  const set = <K extends keyof ActivityData>(key: K, patch: Partial<ActivityData[K]>) => {
    setMsg(null);
    setD((old) => ({ ...old, [key]: { ...old[key], ...patch } }));
  };

  // Perfil novo já vem marcado nas contas que não usam nenhum: salvar basta para começar a rodar.
  const using = ids.filter((a) => (draft.id == null ? !info.active[a] && !info.custom.includes(a) : info.active[a] === draft.id));
  const chosen = picked ?? using;
  const dirty = draft.id == null || picked != null || JSON.stringify([name, d]) !== saved;
  const nickOf = (a: string) => accounts[a]?.nick ?? a;

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = draft.id == null ? await activitiesApi.create(name, d) : await activitiesApi.update(draft.id, name, d);
      const failed: string[] = [];
      for (const a of ids) {
        const wants = chosen.includes(a);
        const has = info.active[a] === r.profile.id;
        if (wants === has) continue;
        try {
          await activitiesApi.apply(a, wants ? r.profile.id : 0);
        } catch (e) {
          failed.push(`${nickOf(a)}: ${errorText(e)}`);
        }
      }
      setSaved(JSON.stringify([name, d]));
      await onSaved({ id: r.profile.id, name, data: d });
      setPicked(null);
      setMsg(
        failed.length
          ? { ok: false, text: `Perfil salvo, mas não apliquei em ${failed.join("; ")}` }
          : chosen.length
            ? { ok: true, text: `Salvo. Rodando em ${chosen.map(nickOf).join(", ")}.` }
            : { ok: false, text: "Perfil salvo, mas nenhuma conta está marcada: nada vai rodar ainda." },
      );
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (draft.id == null) return;
    setBusy(true);
    try {
      await activitiesApi.remove(draft.id);
      await onDeleted();
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Não consegui excluir.") });
      setBusy(false);
    }
    setAsking(false);
  };

  const setTime = async (a: string, hour: number | null, minute: number | null) => {
    try {
      await activitiesApi.setTime(a, hour, minute);
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    }
    await reload();
  };

  const passLine = (a: string) => {
    const acc = accounts[a];
    if (!acc || acc.status !== "online") return "offline agora";
    if (acc.level < PASSE_NIVEL_MIN) return `libera no nível ${PASSE_NIVEL_MIN}`;
    const s = passState(acc.pass, Date.now());
    if (s.jaPegouHoje && !s.vipPendenteHoje) return "dia de hoje resgatado";
    return acc.activities?.pass ? "resgatando em instantes" : "falta resgatar (salve para ligar)";
  };

  return (
    <div className="space-y-4">
      {/* Barra do perfil: escolher, criar, salvar e excluir. Fica presa no topo da área que rola. */}
      <div className="card sticky top-0 z-20 flex flex-wrap items-center gap-2 p-3 shadow-lg sm:gap-3 sm:px-4">
        <label className="flex w-full min-w-0 items-center gap-2 text-sm text-mute sm:w-auto">
          Perfil
          <select className="field w-full min-w-0 text-fg sm:w-60" value={draft.id ?? "novo"} onChange={(e) => onOpen(Number(e.target.value))}>
            {draft.id == null && <option value="novo">{name || "Perfil novo"} (não salvo)</option>}
            {info.profiles.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
        <button type="button" className="btn !border-edge text-poke-gold" disabled={busy} onClick={onNew}>
          <Plus className="size-4" aria-hidden /> Novo Perfil de Atividades
        </button>
        <div className="ml-auto flex items-center gap-2">
          {dirty && <span className="hidden text-xs text-poke-yellow md:inline">Alterações não salvas</span>}
          <button type="button" className="btn-primary" disabled={busy || !dirty} onClick={() => void save()}>
            {busy ? "Salvando…" : dirty ? "Salvar" : "Salvo"}
          </button>
          {draft.id != null && (
            <DeleteTrigger disabled={busy} onClick={() => setAsking(true)} />
          )}
        </div>
        {msg && <div className="w-full"><Notice msg={msg} /></div>}
      </div>

      <section aria-label="Nome e contas do perfil" className="card grid gap-4 p-4 sm:p-5 md:grid-cols-[18rem_minmax(0,1fr)]">
        <Labeled label="Nome do perfil">
          <input className="field w-full text-fg" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
        </Labeled>
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-xs text-mute">
            <Users className="size-3.5" aria-hidden /> Contas que usam este perfil
          </p>
          {ids.length === 0 ? (
            <p className="mt-2 text-sm text-mute">Nenhuma conta ainda. Adicione em Configurações.</p>
          ) : (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {ids.map((a) => {
                const on = chosen.includes(a);
                const other = info.profiles.find((p) => p.id === info.active[a] && p.id !== draft.id);
                return (
                  <button
                    key={a}
                    type="button"
                    role="checkbox"
                    aria-checked={on}
                    onClick={() => {
                      setMsg(null);
                      setPicked(on ? chosen.filter((x) => x !== a) : [...chosen, a]);
                    }}
                    className={`rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors ${on ? "border-edge bg-edge/15 text-fg" : "border-line text-mute hover:text-fg"}`}
                  >
                    {on ? "✓ " : ""}
                    {nickOf(a)}
                    {other && <span className="ml-1.5 text-xs text-mute">usa {other.name}</span>}
                    {!other && info.custom.includes(a) && !on && <span className="ml-1.5 text-xs text-mute">ajustes antigos</span>}
                  </button>
                );
              })}
            </div>
          )}
          {ids.length > 0 && chosen.length === 0 && <p className="mt-2 text-sm text-poke-yellow">Marque ao menos uma conta, senão nada deste perfil roda.</p>}
        </div>
      </section>

      <ActivityTimeline
        d={d}
        set={set}
        accounts={chosen}
        times={info.times}
        nickOf={nickOf}
        preyActive={chosen.filter((a) => !!accounts[a]?.prey)}
      />

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <ActivityCard icon={Gift} title="Passe de Batalha" desc="Resgatar Recompensas do Passe Automaticamente" active={d.pass.on} toggle={{ label: "Resgatar Recompensas do Passe Automaticamente", on: d.pass.on, onChange: (on) => set("pass", { on }) }}>
          {d.pass.on && chosen.length > 0 && (
            <ul className="space-y-1 border-t border-line pt-3 text-sm">
              {chosen.map((a) => (
                <li key={a} className="flex justify-between gap-3">
                  <span className="truncate">{nickOf(a)}</span>
                  <span className="shrink-0 text-mute">{passLine(a)}</span>
                </li>
              ))}
            </ul>
          )}
        </ActivityCard>

        <ActivityCard wide icon={Castle} title="Torre Diária" desc="Uma vez por dia, depois do reset das 18h. O horário se arruma na linha do tempo acima." active={d.tower.on} toggle={{ label: "Fazer a Torre Diária sozinho", on: d.tower.on, onChange: (on) => set("tower", { on }) }}>
          {d.tower.on && (
            <div className="space-y-3 border-t border-line pt-3">
              <div className="grid grid-cols-2 gap-3">
                <Labeled label="Andar alvo">
                  <select className="field w-full" value={d.tower.target} onChange={(e) => set("tower", { target: Number(e.target.value) })}>
                    {info.targets.map((t) => <option key={t} value={t}>Andar {t} ({towerCost(t)} token)</option>)}
                  </select>
                </Labeled>
                <Labeled label="Horário de início">
                  <p className="field tnum flex w-full items-center text-mute" title="Arraste a barra da Torre na linha do tempo">
                    {asTime(d.tower)} a {asTime({ hour: Math.floor((d.tower.hour * 60 + d.tower.minute + d.tower.jitter) / 60) % 24, minute: (d.tower.minute + d.tower.jitter) % 60 })}
                  </p>
                </Labeled>
                {d.tower.onShortage === "buy" && (
                  <Labeled label="Máximo em ouro por token">
                    <NumberField className="w-full" value={d.tower.maxTokenPrice} step={1000} onChange={(maxTokenPrice) => set("tower", { maxTokenPrice })} />
                  </Labeled>
                )}
              </div>
              <Labeled label="Se faltar Boss Token">
                <select className="field w-full" value={d.tower.onShortage} onChange={(e) => set("tower", { onShortage: e.target.value as Shortage })}>
                  {SHORTAGES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </Labeled>
              <BossPriority boss={d.tower.boss} onChange={(boss) => set("tower", { boss })} accounts={chosen} nickOf={nickOf} />
              <TowerChecklist
                options={info.towerOptions}
                choices={d.tower.choices}
                bossByPriority={d.tower.boss.on}
                onChange={(choices) => set("tower", { choices })}
              />
              {!d.tower.boss.on && <BossTargets accounts={chosen} nickOf={nickOf} />}
              <div className="rounded-xl border border-line bg-tile/40 p-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-medium">Escolher o Pokémon pelo tipo do andar</p>
                    <p className="text-xs text-mute">
                      Lê os tipos dos inimigos do andar e põe em campo o Pokémon da equipe sem fraqueza contra eles. Se mais de um não tiver fraqueza, vai o de maior vantagem (x2 sobre os inimigos). Ao fim da Torre, devolve o líder de antes. Só age quando o jogo informa os tipos do andar.
                    </p>
                  </div>
                  <Switch label="Escolher o Pokémon pelo tipo do andar" on={d.tower.smart} onChange={(smart) => set("tower", { smart })} />
                </div>
              </div>
              {using.length > 0 && (
                <details>
                  <summary className="cursor-pointer text-sm text-mute hover:text-fg">Horário diferente em alguma conta</summary>
                  <ul className="mt-2 space-y-2">
                    {using.map((a) => {
                      const own = info.times[a];
                      const next = accounts[a]?.tower;
                      return (
                        <li key={a} className="flex flex-wrap items-center gap-2 text-sm">
                          <span className="w-28 truncate">{nickOf(a)}</span>
                          <input type="time" aria-label={`Horário da Torre de ${nickOf(a)}`} className={`field tnum w-28 ${own ? "" : "text-mute"}`} value={asTime(own ?? d.tower)} onChange={(e) => { const t = fromTime(e.target.value); if (t) void setTime(a, t.hour, t.minute); }} />
                          {own && <button type="button" className="btn" onClick={() => void setTime(a, null, null)}>Usar o do perfil</button>}
                          {next && next.state !== "off" && (
                            <span className="text-xs text-mute">
                              {TOWER_STATE[next.state]}
                              {next.at && next.state !== "andamento" ? ` ${new Date(next.at).toLocaleString("pt-BR", { weekday: "short", hour: "2-digit", minute: "2-digit" })}` : ""}
                            </span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </details>
              )}
            </div>
          )}
        </ActivityCard>

        <ActivityCard wide icon={Fish} title="Top Catch" desc="Uma run por dia, sempre com hora, duração e capturas sorteadas: placar semanal de espécies capturadas." active={d.topCatch.on} toggle={{ label: "Fazer o Top Catch sozinho", on: d.topCatch.on, onChange: (on) => set("topCatch", { on }) }}>
          {d.topCatch.on && (
            <>
              <TopCatchFields cfg={d.topCatch} onChange={(patch) => set("topCatch", patch)} />
              {chosen.flatMap((a) => (accounts[a]?.topCatch?.conflict ? [`${nickOf(a)}: ${accounts[a]!.topCatch!.conflict}`] : [])).map((c) => (
                <p key={c} role="alert" className="flex items-start gap-1.5 text-xs text-poke-yellow">
                  <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {c}
                </p>
              ))}
            </>
          )}
        </ActivityCard>

        <ActivityCard icon={Users} title="Raid Semanal" desc="Inscreve a conta e garante o bônus de XP da semana. Custa 1 Boss Token." active={d.raid.on} toggle={{ label: "Ativar o buff semanal do Raid automaticamente", on: d.raid.on, onChange: (on) => set("raid", { on }) }}>
          {d.raid.on && (
            <label className="flex items-center gap-2 border-t border-line pt-3 text-sm">
              <input type="checkbox" className="size-4 accent-teal" checked={d.raid.keepToken} onChange={(e) => set("raid", { keepToken: e.target.checked })} />
              Guardar 1 token para o Raid (a Torre e o Boss não gastam esse)
            </label>
          )}
        </ActivityCard>

        <ActivityCard icon={Swords} title="Bosses & PvP" desc="Cada um liga e desliga separado." active={d.boss.on || d.pvp.on}>
          <ToggleRow title="Lutar contra um boss todo dia" desc="Cura o time, luta e volta para a hunt." on={d.boss.on} onChange={(on) => set("boss", { on })}>
            <Labeled label="Qual boss">
              <select className="field w-56 max-w-full" value={d.boss.key} onChange={(e) => set("boss", { key: e.target.value })}>
                <option value="">{info.bosses.length ? "Escolher" : "Conecte uma conta para listar"}</option>
                {info.bosses.map((b) => <option key={b.key} value={b.key}>{b.name} (nível {b.level})</option>)}
                {d.boss.key && !info.bosses.some((b) => b.key === d.boss.key) && <option value={d.boss.key}>{d.boss.key}</option>}
              </select>
            </Labeled>
            <Labeled label="Lutas por dia">
              <NumberField className="w-24" value={d.boss.perDay} min={1} onChange={(perDay) => set("boss", { perDay })} />
            </Labeled>
            <Labeled label="Nunca gastar estes tokens">
              <NumberField className="w-32" value={d.boss.keepTokens} onChange={(keepTokens) => set("boss", { keepTokens })} />
            </Labeled>
            <label className="flex items-center gap-2 pb-2.5 text-sm">
              <input type="checkbox" className="size-4 accent-teal" checked={d.boss.buyRevive} onChange={(e) => set("boss", { buyRevive: e.target.checked })} />
              Comprar Revive quando acabar
            </label>
          </ToggleRow>
          <ToggleRow title="Jogar PvP ranqueado" desc="Entra na fila sozinho com a equipe de PvP salva no jogo." on={d.pvp.on} onChange={(on) => set("pvp", { on })} />
        </ActivityCard>
      </div>

      <ConfirmDialog
        open={asking}
        title={`Excluir o perfil ${draft.name}?`}
        busy={busy}
        bin
        onCancel={() => setAsking(false)}
        onConfirm={() => void remove()}
        message="As contas que usam este perfil ficam com as atividades desligadas."
      />
    </div>
  );
}

/** Sub-aba "Atividades & Eventos": um perfil por vez, com um card para cada automação. */
export function ActivitiesView() {
  const { data, reload } = useActivityProfiles();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [version, setVersion] = useState(0); // recria o editor ao trocar de perfil

  const show = (d: Draft) => {
    setDraft(d);
    setVersion((v) => v + 1);
  };

  // Abre o primeiro perfil; sem nenhum, já mostra os cards de um perfil novo.
  useEffect(() => {
    if (!data || draft) return;
    const first = data.profiles[0];
    show(first ? { id: first.id, name: first.name, data: first.data } : newDraft(data));
  }, [data, draft]);

  if (!data || !draft) return <p className="card p-10 text-center text-mute">Carregando perfis…</p>;

  return (
    <Editor
      key={version}
      draft={draft}
      info={data}
      reload={reload}
      onOpen={(id) => {
        const p = data.profiles.find((x) => x.id === id);
        if (p) show({ id: p.id, name: p.name, data: p.data });
      }}
      onNew={() => show(newDraft(data))}
      onSaved={async (d) => {
        await reload();
        setDraft(d); // mesma `version`: o editor continua aberto, agora com o número do perfil
      }}
      onDeleted={async () => {
        await reload();
        setDraft(null);
      }}
    />
  );
}
