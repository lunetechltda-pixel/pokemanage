/** Sub-aba Eventos › Perfis: a lista à esquerda, os liga/desliga do perfil escolhido à direita. */
import { Gift, Plus, Users } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Switch } from "@/components/bossUi";
import { DeleteTrigger } from "@/components/DeleteButton";
import { Notice, errorText } from "@/components/form";
import { ConfirmDialog } from "@/components/ui";
import { activitiesApi, useActivityProfiles, type ActivityData, type ActivityProfiles } from "@/lib/activities";
import { PASSE_NIVEL_MIN, passState } from "@/lib/pass";
import { useAccountIds, useAccountsMap } from "@/lib/telemetry";

/** `id` null: perfil novo, ainda não salvo. */
type Draft = { id: number | null; name: string; data: ActivityData };

const newDraft = (info: ActivityProfiles): Draft => {
  const names = new Set(info.profiles.map((p) => p.name.toLowerCase()));
  let name = "Meus eventos";
  for (let n = 2; names.has(name.toLowerCase()); n++) name = `Meus eventos ${n}`;
  return { id: null, name, data: info.default };
};

/** Um card por evento, com o liga/desliga no canto de cima. */
function EventCard({ icon: Icon, title, desc, on, label, onChange, children }: { icon: typeof Gift; title: string; desc: string; on: boolean; label: string; onChange: (v: boolean) => void; children?: ReactNode }) {
  return (
    <section aria-label={title} className={`card flex min-w-0 flex-col gap-3 p-4 transition-colors ${on ? "!border-teal-mid" : ""}`}>
      <header className="flex items-start gap-3">
        <span className={`flex size-10 shrink-0 items-center justify-center rounded-xl ${on ? "bg-teal-deep text-fg" : "bg-tile text-mute"}`}>
          <Icon className="size-5" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <h2 className="text-base font-semibold">{title}</h2>
          <p className="text-sm text-mute">{desc}</p>
        </div>
        <Switch label={label} on={on} onChange={onChange} />
      </header>
      {children}
    </section>
  );
}

function Editor({ draft, info, activeIds, onSaved, onDeleted }: { draft: Draft; info: ActivityProfiles; activeIds: string[]; onSaved: (id: number) => Promise<void>; onDeleted: () => Promise<void> }) {
  const ids = useAccountIds();
  const accounts = useAccountsMap();
  const [name, setName] = useState(draft.name);
  const [d, setD] = useState<ActivityData>(draft.data);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [asking, setAsking] = useState(false);
  const set = <K extends keyof ActivityData>(key: K, patch: Partial<ActivityData[K]>) => {
    setMsg(null);
    setD((old) => ({ ...old, [key]: { ...old[key], ...patch } }));
  };
  const nickOf = (a: string) => accounts[a]?.nick ?? a;

  const save = async (applyTo: string[]) => {
    setBusy(true);
    setMsg(null);
    try {
      const r = draft.id == null ? await activitiesApi.create(name, d) : await activitiesApi.update(draft.id, name, d);
      const failed: string[] = [];
      for (const a of applyTo) {
        if (info.active[a] === r.profile.id) continue; // quem já usa o perfil foi atualizado ao salvar
        try {
          await activitiesApi.apply(a, r.profile.id);
        } catch (e) {
          failed.push(`${nickOf(a)}: ${errorText(e)}`);
        }
      }
      await onSaved(r.profile.id);
      if (failed.length) setMsg({ ok: false, text: `Perfil salvo, mas não apliquei em ${failed.join("; ")}` });
      else setMsg({ ok: true, text: applyTo.length ? `Salvo e aplicado em ${applyTo.length} conta(s).` : "Perfil salvo. Escolha-o no cartão da conta no Dashboard para começar a usar." });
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

  const passLine = (a: string) => {
    const acc = accounts[a];
    if (!acc || acc.status !== "online") return "offline agora";
    if (acc.level < PASSE_NIVEL_MIN) return `libera no nível ${PASSE_NIVEL_MIN}`;
    const s = passState(acc.pass, Date.now());
    if (s.jaPegouHoje && !s.vipPendenteHoje) return "dia de hoje resgatado";
    return acc.activities?.pass ? "resgatando em instantes" : "falta resgatar (salve para ligar)";
  };
  // Perfis antigos podem ainda lutar contra um boss ou ligar o PvP; hoje isso é controlado nas sub-abas próprias.
  const old = [d.boss.on ? `o boss ${info.bosses.find((b) => b.key === d.boss.key)?.name ?? d.boss.key}` : "", d.pvp.on ? "a fila de PvP" : ""].filter(Boolean);

  return (
    <div className="card min-w-0 space-y-4 p-4 sm:p-6">
      <input aria-label="Nome do perfil" className="w-full border-0 border-b border-line bg-transparent pb-2 text-2xl font-medium text-fg outline-none placeholder:text-mute/50 focus:border-edge" placeholder="Nome do perfil" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />

      <EventCard icon={Users} title="Raid Semanal" desc="Inscreve a conta e garante o bônus de XP da semana. Custa 1 Boss Token." on={d.raid.on} label="Ativar o buff semanal do Raid automaticamente" onChange={(on) => set("raid", { on })}>
        {d.raid.on && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="size-4 accent-teal" checked={d.raid.keepToken} onChange={(e) => set("raid", { keepToken: e.target.checked })} />
            Guardar 1 token para o Raid (a Torre e o Boss não gastam esse)
          </label>
        )}
      </EventCard>

      <EventCard icon={Gift} title="Passe Diário" desc="Resgata sozinho as recompensas do Passe de Batalha." on={d.pass.on} label="Resgatar Recompensas do Passe Automaticamente" onChange={(on) => set("pass", { on })}>
        {d.pass.on && activeIds.length > 0 && (
          <ul className="space-y-1 text-sm">
            {activeIds.map((a) => (
              <li key={a} className="flex justify-between gap-3">
                <span className="truncate">{nickOf(a)}</span>
                <span className="shrink-0 text-mute">{passLine(a)}</span>
              </li>
            ))}
          </ul>
        )}
      </EventCard>

      {old.length > 0 && (
        <p className="text-sm text-poke-yellow">
          Este perfil antigo também liga {old.join(" e ")}.{" "}
          <button type="button" className="btn ml-1" onClick={() => { set("boss", { on: false }); set("pvp", { on: false }); }}>Tirar do perfil</button>
        </p>
      )}

      <div className="flex flex-wrap items-center gap-2.5 border-t border-line pt-4">
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void save(activeIds)}>
          {busy ? "Salvando…" : activeIds.length ? `Salvar e atualizar ${activeIds.length} conta(s)` : "Salvar perfil"}
        </button>
        {ids.length > 0 && (
          <button type="button" className="btn" disabled={busy} onClick={() => void save(ids)}>
            Salvar e usar em todas as contas
          </button>
        )}
        {draft.id != null && <DeleteTrigger className="ml-auto" disabled={busy} onClick={() => setAsking(true)} />}
      </div>
      <Notice msg={msg} />
      <ConfirmDialog
        open={asking}
        title={`Excluir o perfil ${draft.name}?`}
        busy={busy}
        bin
        onCancel={() => setAsking(false)}
        onConfirm={() => void remove()}
        message="As contas que usam este perfil ficam com os eventos desligados."
      />
    </div>
  );
}

export function EventsView() {
  const { data, reload } = useActivityProfiles();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [version, setVersion] = useState(0); // recria o editor ao trocar de perfil
  const ids = useAccountIds();
  const accounts = useAccountsMap();

  const show = (d: Draft) => {
    setDraft(d);
    setVersion((v) => v + 1);
  };

  // Abre o primeiro perfil; sem nenhum, já mostra um perfil novo.
  useEffect(() => {
    if (!data || draft) return;
    const first = data.profiles[0];
    show(first ? { id: first.id, name: first.name, data: first.data } : newDraft(data));
  }, [data, draft]);

  if (!data || !draft) return <p className="card p-10 text-center text-mute">Carregando perfis…</p>;
  const activeIds = draft.id != null ? ids.filter((a) => data.active[a] === draft.id) : [];

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="space-y-3 lg:sticky lg:top-0">
        <button type="button" className="btn w-full" onClick={() => show(newDraft(data))}>
          <Plus className="size-4" aria-hidden /> Novo perfil
        </button>
        <ul className="space-y-1">
          {data.profiles.map((p) => {
            const on = draft.id === p.id;
            const users = ids.filter((a) => data.active[a] === p.id).map((a) => accounts[a]?.nick ?? a);
            return (
              <li key={p.id}>
                <button type="button" aria-current={on} onClick={() => show({ id: p.id, name: p.name, data: p.data })} className={`w-full rounded-[10px] border px-3.5 py-2.5 text-left transition-colors ${on ? "border-edge bg-surface" : "border-transparent hover:bg-surface"}`}>
                  <span className="block truncate text-lg leading-tight text-fg">{p.name}</span>
                  <span className="mt-0.5 block truncate text-xs text-mute">{users.length ? `Em uso: ${users.join(", ")}` : p.summary}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </aside>

      <Editor
        key={version}
        draft={draft}
        info={data}
        activeIds={activeIds}
        onSaved={async (id) => {
          await reload();
          setDraft((d) => (d ? { ...d, id } : d)); // mesma `version`: a mensagem continua na tela
        }}
        onDeleted={async () => {
          await reload();
          setDraft(null);
        }}
      />
    </div>
  );
}
