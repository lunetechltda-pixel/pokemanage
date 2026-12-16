import { AccountBar } from "@/components/AccountBar";
import { Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { Switch } from "@/components/bossUi";
import { DeleteTrigger } from "@/components/DeleteButton";
import { Choices, Labeled, Notice, NumberField, Option, Section, errorText } from "@/components/form";
import { ItemPicker, PercentSlider } from "@/components/ItemPicker";
import { ItemSprite } from "@/components/Sprites";
import { ConfirmDialog } from "@/components/ui";
import { profilesApi, useProfiles, type BallMode, type EditorOptions, type HuntChoice, type ProfileForm, type Protect } from "@/lib/profiles";
import { useAccountIds, useAccountsMap } from "@/lib/telemetry";

const HUNTS: { id: HuntChoice; title: string; desc: string }[] = [
  { id: "xp", title: "Melhor XP para o Pokémon atual", desc: "Vai para a hunt que mais dá XP/h ao Pokémon equipado, respeitando o nível dele, e troca quando aparecer uma melhor." },
  { id: "gold", title: "Melhor Gold para o Pokémon atual", desc: "Vai para a hunt que mais rende ouro/h para o Pokémon equipado." },
  { id: "kills", title: "Mais Abates por Minuto (Farm de Gemas / Drops Rápidos)", desc: "Vai para a hunt onde o Pokémon equipado derrota mais Pokémon por minuto, somando o tempo de cada luta e a frequência com que eles aparecem. Mais abates são mais rolagens de drop e de Gemas por hora. Feito para Outland: marque só Outland nos territórios." },
  { id: "drop", title: "Drop Específico", desc: "Você escolhe o item; a conta vai onde ele cai mais vezes por hora." },
  { id: "bestiary", title: "Modo Bestiário", desc: "Leva cada espécie até uma meta de abates sorteada na faixa que você escolher, e troca para a próxima." },
  { id: "pokedex", title: "Modo Completar Pokédex", desc: "Caça um por um o que falta, do mais fraco ao mais forte. Se o time cair num alvo, pula para o próximo." },
  { id: "keep", title: "Não mexer na hunt", desc: "A conta continua onde você colocar." },
];
/** Modos de perfis antigos: só aparecem quando o perfil aberto ainda usa um deles. */
const OLD_HUNTS: Partial<Record<HuntChoice, { id: HuntChoice; title: string; desc: string }>> = {
  outland: { id: "outland", title: "Maior ouro/h (Outland), modo antigo", desc: "Só caça em Outland, juntando XP, ouro e valor dos itens que caem. Para o mesmo efeito, use Melhor Gold com só Outland marcado." },
  species: { id: "species", title: "Um Pokémon específico, modo antigo", desc: "Vai onde a espécie escolhida aparece mais vezes por hora." },
};
const PROTECTS: { id: Protect; title: string; desc: string }[] = [
  { id: "revive", title: "Usar Revive na hora", desc: "Se o principal cair, usa Revive. Sem Revive, volta ao Centro Pokémon imediatamente." },
  { id: "center", title: "Voltar ao Centro Pokémon", desc: "Se o principal cair, recua, cura o time e volta para a hunt." },
  { id: "off", title: "Sem proteção", desc: "O resto do time continua lutando." },
];
const REVIVE_WHEN: { id: "revive" | "off"; title: string; desc: string }[] = [
  { id: "revive", title: "Usar ao morrer (Pokémon Foco)", desc: "Assim que o Pokémon principal cair, usa o Revive." },
  { id: "off", title: "Usar apenas ao morrer todos", desc: "Só gasta Revive quando o time inteiro cair." },
];
const BALL_MODES: { id: BallMode; title: string; desc: string }[] = [
  { id: "bot", title: "Jogar Pokébola ao matar", desc: "O bot joga uma bola assim que o Pokémon cai. Serve a qualquer conta, com ou sem VIP." },
  { id: "until", title: "Jogar até capturar", desc: "O jogo joga a bola no encontro até capturar. Só contas com VIP." },
  { id: "nonstop", title: "Jogar sem parar", desc: "O jogo joga a bola em todo encontro, sem parar. Só contas com VIP." },
];
type Draft = { id: number | null; name: string; form: ProfileForm };

/** Modelos para começar: nada é salvo até o usuário clicar em Salvar. */
function templates(base: ProfileForm): { name: string; desc: string; form: ProfileForm }[] {
  return [
    { name: "Farm XP", desc: "Melhor XP/h em qualquer território", form: base },
    { name: "Farm Ouro Outland", desc: "Melhor ouro/h, só em Outland", form: { ...base, hunt: { ...base.hunt, mode: "gold", regions: ["outland"] } } },
    { name: "Farm Gemas Outland", desc: "Mais abates por minuto, só em Outland", form: { ...base, hunt: { ...base.hunt, mode: "kills", regions: ["outland"] } } },
    { name: "Completar Pokédex", desc: "Caça um por um o que falta", form: { ...base, hunt: { ...base.hunt, mode: "pokedex" } } },
    { name: "Bestiário 25k", desc: "25 a 30 mil abates por espécie", form: { ...base, hunt: { ...base.hunt, mode: "bestiary" } } },
  ];
}

/** Os degraus do Bestiário no jogo; cada atalho sorteia a meta entre o degrau e 20% acima dele. */
const BESTIARY_STEPS = [25_000, 50_000, 100_000];

function BestiaryRange({ min, max, onChange }: { min: number; max: number; onChange: (patch: { bestiaryMin?: number; bestiaryMax?: number }) => void }) {
  return (
    <div className="w-full space-y-3 rounded-2xl border border-edge/60 bg-edge/[0.06] p-4">
      <div role="group" aria-label="Meta rápida" className="flex flex-wrap gap-2">
        {BESTIARY_STEPS.map((step) => {
          const on = min === step && max === step * 1.2;
          return (
            <button key={step} type="button" aria-pressed={on} onClick={() => onChange({ bestiaryMin: step, bestiaryMax: step * 1.2 })} className={`rounded-full border px-4 py-1.5 text-sm font-semibold ${on ? "border-edge bg-teal-deep text-fg" : "border-line bg-raised text-mute hover:text-fg"}`}>
              {step / 1000}k
            </button>
          );
        })}
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Labeled label="Meta mínima (abates)">
          <NumberField className="w-36" value={min} min={1} step={1000} onChange={(v) => onChange({ bestiaryMin: v })} />
        </Labeled>
        <Labeled label="Meta máxima (abates)">
          <NumberField className="w-36" value={max} min={1} step={1000} onChange={(v) => onChange({ bestiaryMax: v })} />
        </Labeled>
      </div>
      <p className="max-w-prose text-sm text-mute">
        Entram as espécies com menos de {min.toLocaleString("pt-BR")} abates. Para cada uma o bot sorteia onde parar, entre {min.toLocaleString("pt-BR")} e {max.toLocaleString("pt-BR")}, para a troca não cair sempre no mesmo número. Outland não conta no Bestiário do jogo.
      </p>
    </div>
  );
}

/** O bot compra o mesmo item que usa: ligar o uso já liga a compra. (A bola tem a chave de compra própria.) */
function synced(f: ProfileForm): ProfileForm {
  return {
    ...f,
    potion: { ...f.potion, buy: f.potion.use },
    revive: { ...f.revive, buy: f.revive.use },
  };
}

/** Um consumível: o que usar e quanto manter na mochila. `always` aparece mesmo com a chave desligada. */
function Supply({ title, on, onToggle, switchLabel, offText, always, children }: { title: string; on: boolean; onToggle?: (v: boolean) => void; switchLabel?: string; offText: string; always?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className={`flex flex-col gap-3 rounded-2xl border p-4 ${on ? "border-edge/60 bg-edge/[0.06]" : "border-line bg-tile"}`}>
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-base font-semibold">{title}</h3>
        {onToggle && <Switch label={switchLabel ?? `Usar ${title}`} on={on} onChange={onToggle} />}
      </div>
      {always}
      {on ? <div className="grid grid-cols-2 gap-3">{children}</div> : <p className="text-sm text-mute">{offText}</p>}
    </div>
  );
}

function Editor({ draft, options, activeIds, onSaved, onDeleted }: { draft: Draft; options: EditorOptions; activeIds: string[]; onSaved: (id: number) => Promise<void>; onDeleted: () => Promise<void> }) {
  const ids = useAccountIds();
  const accounts = useAccountsMap();
  const [name, setName] = useState(draft.name);
  const [f, setF] = useState<ProfileForm>(draft.form);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [asking, setAsking] = useState(false);
  const set = <K extends "potion" | "revive" | "ball" | "hunt">(key: K, patch: Partial<ProfileForm[K]>) => setF((old) => ({ ...old, [key]: { ...old[key], ...patch } }));

  const save = async (applyTo: string[]) => {
    setBusy(true);
    setMsg(null);
    try {
      const form = synced(f);
      const r = draft.id == null ? await profilesApi.createFromForm(name, form) : await profilesApi.update(draft.id, name, form);
      const failed: string[] = [];
      const notes = new Set<string>();
      for (const acc of applyTo) {
        try {
          (await profilesApi.apply(acc, r.profile.id)).warnings.forEach((w) => notes.add(w));
        } catch (e) {
          failed.push(`${accounts[acc]?.nick ?? acc}: ${errorText(e)}`);
        }
      }
      await onSaved(r.profile.id);
      if (failed.length) setMsg({ ok: false, text: `Perfil salvo, mas não apliquei em ${failed.join("; ")}` });
      else setMsg({ ok: true, text: [applyTo.length ? `Salvo e aplicado em ${applyTo.length} conta(s).` : "Perfil salvo.", ...notes].join(" ") });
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
      await profilesApi.remove(draft.id);
      await onDeleted();
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Não consegui apagar.") });
      setBusy(false);
    }
    setAsking(false);
  };

  const stockFields = (key: "potion" | "revive" | "ball") => (
    <>
      <Labeled label="Estoque mínimo">
        <NumberField className="w-full" value={f[key].min} min={1} onChange={(v) => set(key, { min: v })} />
      </Labeled>
      <Labeled label="Completar até">
        <NumberField className="w-full" value={f[key].max} min={1} onChange={(v) => set(key, { max: v })} />
      </Labeled>
    </>
  );
  const picksItsOwnHunt = f.hunt.mode === "pokedex" || f.hunt.mode === "bestiary"; // o bot escolhe a espécie sozinho
  const ranks = ["xp", "gold", "kills", "drop", "species", "outland"].includes(f.hunt.mode); // modos que comparam as hunts do mapa
  const huntChoices = [...HUNTS, ...(OLD_HUNTS[f.hunt.mode] ? [OLD_HUNTS[f.hunt.mode]!] : [])];
  const toggleRegion = (id: string) => set("hunt", { regions: f.hunt.regions.includes(id) ? f.hunt.regions.filter((r) => r !== id) : [...f.hunt.regions, id] });

  return (
    <div className="card min-w-0 space-y-7 p-4 sm:p-7">
      <datalist id="species-names">{options.species.map((s) => <option key={s} value={s} />)}</datalist>
      <datalist id="drop-names">{options.drops.map((s) => <option key={s} value={s} />)}</datalist>

      <input aria-label="Nome do perfil" className="w-full border-0 border-b border-line bg-transparent pb-2 text-3xl font-medium text-fg outline-none placeholder:text-mute/50 focus:border-edge" placeholder="Nome do perfil" maxLength={40} value={name} onChange={(e) => setName(e.target.value)} />

      <div className="space-y-7">
      <Section title="Consumíveis" hint="O bot compra o mesmo item que usa, com o ouro da conta, assim que o estoque fica abaixo do mínimo. Com pouco ouro, compra o que der e avisa no cartão.">
        <div className="grid gap-3 xl:grid-cols-3">
          <Supply title="Poção" on={f.potion.use} onToggle={(v) => set("potion", { use: v })} offText="A conta não usa nem compra poção.">
            <div className="col-span-2">
              <ItemPicker label="Qual poção" none="A que a conta já usa" items={options.potions} value={f.potion.id} onChange={(id) => set("potion", { id })} />
            </div>
            <div className="col-span-2">
              <PercentSlider label="Usar a poção com HP abaixo de" value={f.potion.hp} onChange={(hp) => set("potion", { hp })} />
            </div>
            {stockFields("potion")}
          </Supply>
          <Supply
            title="Pokébola"
            on={f.ball.buy}
            onToggle={(v) => set("ball", { buy: v })}
            switchLabel="Comprar Pokébolas automaticamente"
            offText="Compra automática desligada: a conta joga as bolas que já tem."
            always={
              <>
                <ItemPicker label="Qual Pokébola" none="A que a conta já usa" items={options.balls} value={f.ball.id} onChange={(id) => set("ball", { id })} />
                <div role="radiogroup" aria-label="Como jogar a Pokébola" className="grid gap-1.5">
                  {BALL_MODES.map((o) => {
                    const on = f.ball.mode === o.id;
                    return (
                      <button key={o.id} type="button" role="radio" aria-checked={on} onClick={() => set("ball", { mode: o.id })} className={`rounded-xl border px-3 py-2 text-left transition-colors ${on ? "border-edge bg-edge/10" : "border-line bg-raised hover:border-[#4a5a5c]"}`}>
                        <span className={`block text-xs font-semibold ${on ? "text-poke-gold" : "text-fg"}`}>{o.title}</span>
                        <span className="mt-0.5 block text-[11px] leading-snug text-mute">{o.desc}</span>
                      </button>
                    );
                  })}
                </div>
                <p className="text-[11px] leading-snug text-mute">O botão acima liga a compra de bolas quando o estoque cai.</p>
              </>
            }
          >
            {stockFields("ball")}
          </Supply>
          <Supply title="Revive" on={f.revive.use} onToggle={(v) => set("revive", { use: v })} offText="A conta não usa nem compra Revive.">
            <div className="col-span-2 flex items-center gap-3 rounded-xl border border-line bg-raised px-3 py-2">
              {options.revives[0] && <ItemSprite icon={options.revives[0].icon} size={36} />}
              <span className="text-xs text-mute">{options.revives.map((r) => r.name).join(" e ") || "Revive"}</span>
            </div>
            <div className="col-span-2">
              <div role="radiogroup" aria-label="Quando usar o Revive" className="grid gap-1.5">
                {REVIVE_WHEN.map((o) => {
                  const on = f.revive.protect === o.id;
                  return (
                    <button key={o.id} type="button" role="radio" aria-checked={on} onClick={() => set("revive", { protect: o.id })} className={`rounded-xl border px-3 py-2 text-left transition-colors ${on ? "border-edge bg-edge/10" : "border-line bg-raised hover:border-[#4a5a5c]"}`}>
                      <span className={`block text-xs font-semibold ${on ? "text-poke-gold" : "text-fg"}`}>{o.title}</span>
                      <span className="mt-0.5 block text-[11px] leading-snug text-mute">{o.desc}</span>
                    </button>
                  );
                })}
              </div>
            </div>
            {stockFields("revive")}
          </Supply>
        </div>
      </Section>

      <Section title="Pokémon principal" hint="Evita que, caindo o principal, o resto do time entre e morra em seguida.">
        <Choices label="Proteção do Pokémon principal" options={PROTECTS} value={f.revive.protect} onChange={(protect) => set("revive", { protect })} />
        <div className="mt-4">
          <Option title="Voltar à hunt sozinho" desc="Depois de morrer ou reconectar, a conta volta a caçar sem você." on={f.keepPlaying} onChange={(v) => setF((old) => ({ ...old, keepPlaying: v }))} />
        </div>
      </Section>

      <Section title="Onde caçar">
        <Choices label="Modo de hunt" options={huntChoices} value={f.hunt.mode} onChange={(mode) => set("hunt", { mode })} />
        <div className="mt-4 flex flex-wrap items-end gap-3">
          {f.hunt.mode === "species" && (
            <Labeled label="Qual Pokémon">
              <input list="species-names" className="field w-60" placeholder="Ex.: Dratini" value={f.hunt.species} onChange={(e) => set("hunt", { species: e.target.value })} />
            </Labeled>
          )}
          {f.hunt.mode === "drop" && (
            <Labeled label="Qual item">
              <input list="drop-names" className="field w-60" placeholder="Comece a digitar o nome" value={f.hunt.drop} onChange={(e) => set("hunt", { drop: e.target.value })} />
            </Labeled>
          )}
          {f.hunt.mode === "bestiary" && <BestiaryRange min={f.hunt.bestiaryMin} max={f.hunt.bestiaryMax} onChange={(patch) => set("hunt", patch)} />}
          {f.hunt.mode !== "keep" && !picksItsOwnHunt && (
            <Labeled label="Aceitar no máximo estas mortes por hora">
              <NumberField value={f.hunt.maxDeaths} step={0.5} onChange={(v) => set("hunt", { maxDeaths: v })} />
            </Labeled>
          )}
        </div>
        {ranks && (
          <fieldset className="mt-5">
            <legend className="text-sm font-medium">Territórios considerados</legend>
            <p className="mt-0.5 max-w-prose text-xs text-mute">O bot só compara hunts dos territórios marcados. Útil para ele não ir a mapas que você não quer. Nenhum marcado vale todos.</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <button type="button" aria-pressed={f.hunt.regions.length === 0} onClick={() => set("hunt", { regions: [] })} className={`rounded-full border px-3 py-1 text-sm transition-colors ${f.hunt.regions.length === 0 ? "border-edge bg-edge/10 text-poke-gold" : "border-line bg-raised text-mute hover:text-fg"}`}>
                Todos
              </button>
              {options.regions.map((r) => {
                const on = f.hunt.regions.includes(r.id);
                return (
                  <button key={r.id} type="button" role="checkbox" aria-checked={on} onClick={() => toggleRegion(r.id)} className={`rounded-full border px-3 py-1 text-sm transition-colors ${on ? "border-edge bg-edge/10 text-poke-gold" : "border-line bg-raised text-mute hover:text-fg"}`}>
                    {r.label}
                  </button>
                );
              })}
            </div>
          </fieldset>
        )}
      </Section>

      </div>

      <div className="flex flex-wrap items-center gap-2.5 border-t border-line pt-5">
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void save(activeIds)}>
          {busy ? "Salvando…" : activeIds.length ? `Salvar e atualizar ${activeIds.length} conta(s)` : "Salvar perfil"}
        </button>
        {ids.length > 0 && (
          <button type="button" className="btn" disabled={busy} onClick={() => void save(ids)}>
            Salvar e usar em todas as contas
          </button>
        )}
        {draft.id != null && (
          <DeleteTrigger className="ml-auto" disabled={busy} onClick={() => setAsking(true)} />
        )}
      </div>
      <Notice msg={msg} />
      <ConfirmDialog
        open={asking}
        title={`Excluir o perfil ${draft.name}?`}
        busy={busy}
        bin
        onCancel={() => setAsking(false)}
        onConfirm={() => void remove()}
        message="As contas continuam com a configuração que têm agora."
      />
    </div>
  );
}

/** Sub-aba "Perfis de Hunt & Sobrevivência": monta e edita os perfis que o Dashboard aplica com um clique. */
export function ProfilesView() {
  const { data, reload } = useProfiles();
  const [options, setOptions] = useState<EditorOptions | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [version, setVersion] = useState(0); // recria o editor ao trocar de perfil
  const [error, setError] = useState("");
  const ids = useAccountIds();
  const accounts = useAccountsMap();

  useEffect(() => {
    profilesApi.options().then(setOptions).catch((e) => setError(errorText(e, "Não consegui carregar o editor.")));
  }, []);

  const show = (d: Draft) => {
    setDraft(d);
    setVersion((v) => v + 1);
  };
  const open = async (id: number) => {
    setError("");
    try {
      const p = await profilesApi.read(id);
      show({ id: p.id, name: p.name, form: p.form });
    } catch (e) {
      setError(errorText(e, "Não consegui abrir o perfil."));
    }
  };

  // Abre o primeiro perfil sozinho.
  const first = data?.profiles[0]?.id;
  useEffect(() => {
    if (!draft && first) void open(first);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [first]);

  const copyFrom = async (accId: string) => {
    setError("");
    try {
      const r = await profilesApi.create(`Cópia de ${accounts[accId]?.nick ?? accId}`, accId);
      await reload();
      await open(r.profile.id);
    } catch (e) {
      setError(errorText(e, "Não consegui copiar."));
    }
  };

  if (!data || !options) return <p className="card p-10 text-center text-mute">{error || "Carregando perfis…"}</p>;
  const activeIds = draft?.id != null ? ids.filter((a) => data.active[a] === draft.id) : [];

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="space-y-3 lg:sticky lg:top-0">
        <button type="button" className="btn w-full" onClick={() => show({ id: null, name: "", form: options.defaults })}>
          <Plus className="size-4" aria-hidden /> Novo perfil
        </button>
        <ul className="space-y-1">
          {data.profiles.map((p) => {
            const on = draft?.id === p.id;
            const users = ids.filter((a) => data.active[a] === p.id).map((a) => accounts[a]?.nick ?? a);
            return (
              <li key={p.id}>
                <button type="button" aria-current={on} onClick={() => void open(p.id)} className={`w-full rounded-[10px] border px-3.5 py-2.5 text-left transition-colors ${on ? "border-edge bg-surface" : "border-transparent hover:bg-surface"}`}>
                  <span className="block truncate text-lg leading-tight text-fg">{p.name}</span>
                  <span className="mt-0.5 block truncate text-xs text-mute">{users.length ? `Em uso: ${users.join(", ")}` : p.summary}</span>
                </button>
              </li>
            );
          })}
        </ul>
        {ids.length > 0 && (
          <div className="space-y-1.5">
            <p className="text-xs text-mute">Copiar a configuração de uma conta</p>
            <AccountBar value="" onChange={(a) => void copyFrom(a)} label="Copiar a configuração de uma conta" className="[&>button]:w-full" />
          </div>
        )}
        {error && <Notice msg={{ ok: false, text: error }} />}
      </aside>

      {draft ? (
        <Editor
          key={version}
          draft={draft}
          options={options}
          activeIds={activeIds}
          onSaved={async (id) => {
            await reload();
            // Passa a editar o perfil recém-criado sem recriar o formulário (a mensagem continua na tela).
            setDraft((d) => (d ? { ...d, id } : d));
          }}
          onDeleted={async () => {
            setDraft(null);
            await reload();
          }}
        />
      ) : (
        <div className="card p-6 sm:p-10">
          <h2 className="text-2xl">Crie seu primeiro perfil</h2>
          <p className="mt-2 max-w-prose text-mute">Um perfil junta poção, Pokébola, Revive e onde caçar. Depois é só escolhê-lo no cartão de cada conta.</p>
          <div className="mt-5 grid gap-2 sm:grid-cols-3">
            {templates(options.defaults).map((t) => (
              <button key={t.name} type="button" onClick={() => show({ id: null, name: t.name, form: t.form })} className="rounded-[10px] border border-line bg-raised px-4 py-3 text-left hover:border-edge">
                <span className="block text-lg">{t.name}</span>
                <span className="mt-1 block text-xs text-mute">{t.desc}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
