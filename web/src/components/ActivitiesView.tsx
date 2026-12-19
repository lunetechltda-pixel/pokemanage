import { Castle, Fish, Gift, Plus, TriangleAlert, Users } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Switch } from "@/components/bossUi";
import { DeleteTrigger } from "@/components/DeleteButton";
import { Labeled, Notice, NumberField, errorText } from "@/components/form";
import { ActivityTimeline } from "@/components/ActivityTimeline";
import { accountStyle } from "@/components/AccountBar";
import { TopCatchFields, TopCatchSchedule } from "@/components/TowerExtras";
import { ConfirmDialog } from "@/components/ui";
import { activitiesApi, useActivityProfiles, type ActivityData, type ActivityProfiles } from "@/lib/activities";
import { useCardColor } from "@/lib/cardPrefs";
import { PASSE_NIVEL_MIN, passState } from "@/lib/pass";
import { useAccountIds, useAccountsMap } from "@/lib/telemetry";
import type { Shortage } from "@/lib/towerRaid";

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

/** O que fica recolhido: ajustes que se fazem uma vez. `open` abre sozinho quando falta preencher algo. */
function More({ open, children }: { open?: boolean; children: ReactNode }) {
  return (
    <details open={open} className="group">
      <summary className="cursor-pointer text-sm text-mute hover:text-fg">
        <span className="group-open:hidden">Mostrar mais</span>
        <span className="hidden group-open:inline">Mostrar menos</span>
      </summary>
      <div className="mt-3 space-y-3">{children}</div>
    </details>
  );
}

/** Um card por atividade, com o liga/desliga no canto de cima. Os ajustes só aparecem com ela ligada. */
function ActivityCard({ icon: Icon, title, desc, toggle, active, wide, children }: { icon: typeof Gift; title: string; desc: ReactNode; toggle: { label: string; on: boolean; onChange: (v: boolean) => void }; active: boolean; wide?: boolean; children?: ReactNode }) {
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
        <Switch label={toggle.label} on={toggle.on} onChange={toggle.onChange} />
      </header>
      {children}
    </section>
  );
}

/** O botão de uma conta do perfil, na cor do cartão dela. */
function AccountPick({ id, nick, on, note, onClick }: { id: string; nick: string; on: boolean; note?: string; onClick: () => void }) {
  const color = useCardColor(id);
  return (
    <button type="button" role="checkbox" aria-checked={on} onClick={onClick} style={accountStyle(color, on)} className={`rounded-full border px-3.5 py-1.5 text-sm font-medium transition-colors ${on || color ? "" : "border-line text-mute hover:text-fg"}`}>
      {on ? "✓ " : ""}
      {nick}
      {note && <span className="ml-1.5 text-xs opacity-75">{note}</span>}
    </button>
  );
}

/** Automação que saiu desta tela (está nas abas próprias) mas este perfil ainda liga: dá para desligar. */
function Legacy({ text, onOff }: { text: string; onOff: () => void }) {
  return (
    <p className="card flex flex-wrap items-center justify-between gap-2 !border-poke-yellow/50 p-3 text-sm lg:col-span-2">
      <span>{text}</span>
      <button type="button" className="btn" onClick={onOff}>Desligar neste perfil</button>
    </p>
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
      <div className="card area-top sticky top-0 z-30 flex flex-wrap items-center gap-2 p-3 sm:gap-3 sm:px-4">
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

      <section aria-label="Nome e contas do perfil" className="card space-y-3 p-4 sm:p-5">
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
                  <AccountPick
                    key={a}
                    id={a}
                    nick={nickOf(a)}
                    on={on}
                    note={other ? `usa ${other.name}` : info.custom.includes(a) && !on ? "ajustes antigos" : undefined}
                    onClick={() => {
                      setMsg(null);
                      setPicked(on ? chosen.filter((x) => x !== a) : [...chosen, a]);
                    }}
                  />
                );
              })}
            </div>
          )}
          {ids.length > 0 && chosen.length === 0 && <p className="mt-2 text-sm text-poke-yellow">Marque ao menos uma conta, senão nada deste perfil roda.</p>}
        </div>
        <More open={draft.id == null}>
          <Labeled label="Nome do perfil">
            <input className="field w-full max-w-sm text-fg" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />
          </Labeled>
        </More>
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
            <More>
              <ul className="space-y-1 text-sm">
                {chosen.map((a) => (
                  <li key={a} className="flex justify-between gap-3">
                    <span className="truncate">{nickOf(a)}</span>
                    <span className="shrink-0 text-mute">{passLine(a)}</span>
                  </li>
                ))}
              </ul>
            </More>
          )}
        </ActivityCard>

        <ActivityCard wide icon={Castle} title="Torre Diária" desc={<>Uma vez por dia, depois do reset das 18h. Andares, lados e chefe se escolhem na <a href="#torre" className="text-poke-gold underline">aba Torre</a>.</>} active={d.tower.on} toggle={{ label: "Fazer a Torre Diária sozinho", on: d.tower.on, onChange: (on) => set("tower", { on }) }}>
          {d.tower.on && (
            <div className="space-y-3 border-t border-line pt-3">
              <p className="text-sm">
                Horário de início: <b className="tnum">{asTime(d.tower)} a {asTime({ hour: Math.floor((d.tower.hour * 60 + d.tower.minute + d.tower.jitter) / 60) % 24, minute: (d.tower.minute + d.tower.jitter) % 60 })}</b>
                <span className="text-mute"> (arraste a barra na linha do tempo)</span>
              </p>
              <More open={d.tower.onShortage === "buy" && d.tower.maxTokenPrice < 1}>
                <Labeled label="Se faltar Boss Token">
                  <select className="field w-full" value={d.tower.onShortage} onChange={(e) => set("tower", { onShortage: e.target.value as Shortage })}>
                    {SHORTAGES.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                  </select>
                </Labeled>
                {d.tower.onShortage === "buy" && (
                  <Labeled label="Máximo em ouro por token">
                    <NumberField className="w-full" value={d.tower.maxTokenPrice} step={1000} onChange={(maxTokenPrice) => set("tower", { maxTokenPrice })} />
                  </Labeled>
                )}
                {using.length > 0 && (
                  <div>
                    <p className="text-sm text-mute">Horário diferente em alguma conta</p>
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
                  </div>
                )}
              </More>
            </div>
          )}
        </ActivityCard>

        <ActivityCard wide icon={Fish} title="Top Catch" desc="Placar semanal de espécies capturadas: a conta caça as da sua lista que ainda faltam." active={d.topCatch.on} toggle={{ label: "Fazer o Top Catch sozinho", on: d.topCatch.on, onChange: (on) => set("topCatch", { on }) }}>
          {d.topCatch.on && (
            <>
              <TopCatchSchedule cfg={d.topCatch} onChange={(patch) => set("topCatch", patch)} />
              <p className="text-sm text-mute">
                <b className="tnum text-fg">{d.topCatch.species.length}</b> espécies na lista · {(d.topCatch.until ?? d.topCatch.capMax) ? `para ao bater ${d.topCatch.until ?? d.topCatch.capMax} capturas` : "sem limite de capturas"}
              </p>
              {chosen.flatMap((a) => (accounts[a]?.topCatch?.conflict ? [`${nickOf(a)}: ${accounts[a]!.topCatch!.conflict}`] : [])).map((c) => (
                <p key={c} role="alert" className="flex items-start gap-1.5 text-xs text-poke-yellow">
                  <TriangleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden /> {c}
                </p>
              ))}
              <More open={d.topCatch.species.length === 0}>
                <TopCatchFields cfg={d.topCatch} onChange={(patch) => set("topCatch", patch)} accounts={chosen} nickOf={nickOf} />
              </More>
            </>
          )}
        </ActivityCard>

        <ActivityCard icon={Users} title="Raid Semanal" desc="Inscreve a conta e garante o bônus de XP da semana. Custa 1 Boss Token." active={d.raid.on} toggle={{ label: "Ativar o buff semanal do Raid automaticamente", on: d.raid.on, onChange: (on) => set("raid", { on }) }}>
          {d.raid.on && (
            <More>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="size-4 accent-teal" checked={d.raid.keepToken} onChange={(e) => set("raid", { keepToken: e.target.checked })} />
                Guardar 1 token para o Raid (a Torre e o Boss não gastam esse)
              </label>
            </More>
          )}
        </ActivityCard>

        {d.boss.on && <Legacy text={`Este perfil ainda luta todo dia contra o boss ${info.bosses.find((b) => b.key === d.boss.key)?.name ?? d.boss.key} (${d.boss.perDay}× por dia).`} onOff={() => set("boss", { on: false })} />}
        {d.pvp.on && <Legacy text="Este perfil ainda liga a fila de PvP ranqueado. Agora ela se controla na aba PvP." onOff={() => set("pvp", { on: false })} />}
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
