import { Check, Pencil, Plus, Search, TriangleAlert } from "lucide-react";
import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Switch } from "@/components/bossUi";
import { DeleteTrigger } from "@/components/DeleteButton";
import { Notice, NumberField, errorText } from "@/components/form";
import { LossAlert } from "@/components/LossAlert";
import { ItemSprite } from "@/components/Sprites";
import { ConfirmDialog } from "@/components/ui";
import { dismissLoss, lossKey } from "@/lib/lossDismissed";
import { DEFAULT_PERIOD, FILTERS, PERIODS, TABS, applyBulk, inTab, joinPercent, lossOf, matchesFilter, percentParts, toggleAll, type BulkKind, type FilterId, type TabId } from "@/lib/salesBulk";
import { draftChanged, sellable } from "@/lib/salesHolders";
import { salesApi, useSaleProfiles, type Catalog, type CatalogItem, type PeriodId, type SaleProfile, type SaleRule } from "@/lib/sales";
import { useAccountIds, useAccountsMap } from "@/lib/telemetry";
import { everyWhileVisible } from "@/lib/visible";

const num = (n: number) => n.toLocaleString("pt-BR");

type PriceKind = "percent" | "fixed" | "legacy";
const kindOf = (r: SaleRule): PriceKind => (r.strategy === "fixed" ? "fixed" : r.strategy === "market_pct" ? "percent" : "legacy");
const legacyLabel = (r: SaleRule) => (r.strategy === "undercut" ? `${num(r.value)} a menos que o menor anúncio` : `${r.value}% da média`);

const newRule = (item: CatalogItem): SaleRule => ({
  itemId: item.id,
  strategy: "market_pct",
  value: 100,
  period: DEFAULT_PERIOD,
  // Boss Token serve para a Torre e a Raid: começa guardando alguns.
  reserve: item.category === "tokens" ? 10 : 0,
  minPrice: 0,
  moeda: "gold",
});

/** Barra de 0 a 100% e, ao lado, o "+%" para passar do mercado (100% + 15% = 115%). */
function PercentControl({ name, value, onChange }: { name: string; value: number; onChange: (v: number) => void }) {
  const [parts, setParts] = useState(() => percentParts(value));
  // O valor mudou por fora (edição em massa, outro perfil): redivide; senão a barra fica onde o usuário a pôs.
  if (joinPercent(parts.base, parts.extra) !== value) setParts(percentParts(value));
  const set = (next: { base: number; extra: number }) => {
    setParts(next);
    onChange(joinPercent(next.base, next.extra));
  };
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      <input type="range" min={0} max={100} value={parts.base} aria-label={`Porcentagem do mercado de ${name}`} onChange={(e) => set({ ...parts, base: Number(e.target.value) })} className="w-36 accent-[#2EEBC8]" />
      <span className="flex items-center gap-1 text-sm">
        +<NumberField className="w-20" value={parts.extra} min={0} onChange={(v) => set({ ...parts, extra: Math.round(v) })} />%
      </span>
      <output className="tnum text-sm font-semibold">= {joinPercent(parts.base, parts.extra)}%</output>
    </div>
  );
}

/** O período da média de mercado: obrigatório, sempre uma das três opções. */
function PeriodSelect({ name, value, onChange }: { name: string; value: PeriodId; onChange: (p: PeriodId) => void }) {
  return (
    <label className="flex flex-col gap-1">
      Média de mercado de
      <select className="field" aria-label={`Período da média de ${name}`} value={value} onChange={(e) => onChange(e.target.value as PeriodId)}>
        {PERIODS.map((p) => (
          <option key={p.id} value={p.id}>{p.label}</option>
        ))}
      </select>
    </label>
  );
}

function Prices({ item }: { item: CatalogItem }) {
  const show = (min: number | null, avg: number | null) => (min ?? avg) == null ? "—" : num((min ?? avg)!);
  return (
    <p className="tnum truncate text-xs text-mute" title="Menor anúncio agora (sem anúncios: média de venda de 7 dias)">
      <span className="text-poke-yellow">{show(item.minGold, item.gold)} ouro</span>
      <span className="mx-2">|</span>
      <span className="text-edge">{show(item.minOrb, item.orb)} gemas</span>
      <span className="ml-2">{item.stock > 0 ? `você tem ${num(item.stock)} somando as contas` : "nenhum guardado"}</span>
      {item.listed > 0 && <span className="ml-2 text-fg">{num(item.listed)} anunciados</span>}
    </p>
  );
}

/** Conta por conta: o que tem na mochila, o que já está anunciado e, com a regra ligada, o que o bot vai anunciar. */
function Holders({ item, reserve }: { item: CatalogItem; reserve: number | null }) {
  const { rows, total } = sellable(item.accounts, reserve ?? 0);
  if (rows.length === 0) return null;
  return (
    <div className="mt-0.5 space-y-0.5 text-xs text-mute" aria-label={`${item.name} por conta`}>
      <ul className="flex flex-wrap gap-x-3 gap-y-0.5">
        {rows.map((a) => (
          <li key={a.id} className="tnum">
            <b className="font-medium text-fg">{a.nick}</b>: {num(a.stock)} na mochila
            {a.listed > 0 && <>, {num(a.listed)} anunciados</>}
            {reserve != null && <span className={a.sell > 0 ? "text-poke-green" : ""}> → {a.sell > 0 ? `anuncia ${num(a.sell)}` : "guarda tudo"}</span>}
          </li>
        ))}
      </ul>
      {reserve != null && (
        <p>
          O guardar vale para <b className="text-fg">cada conta</b>, não para a soma: com {num(reserve)} guardados,{" "}
          {total > 0 ? <>o bot anuncia <b className="text-fg">{num(total)}</b> agora.</> : "nenhuma conta tem o que anunciar agora."}
        </p>
      )}
    </div>
  );
}

/** Uma linha da lista única: os controles de preço só existem para os itens ligados. */
const ItemRow = memo(function ItemRow({ item, rule, picked, onPick, onChange }: { item: CatalogItem; rule: SaleRule | undefined; picked: boolean; onPick: (id: number) => void; onChange: (id: number, rule: SaleRule | null) => void }) {
  const set = (patch: Partial<SaleRule>) => rule && onChange(item.id, { ...rule, ...patch });
  const loss = rule ? lossOf(rule, item) : null;
  const kind = rule ? kindOf(rule) : null;
  return (
    <li className={`border-b border-line px-3 py-2.5 last:border-b-0 ${loss ? "bg-poke-red/10" : rule ? "bg-edge/[0.06]" : ""}`} style={{ contentVisibility: "auto", containIntrinsicSize: rule ? "auto 150px" : "auto 80px" }}>
      <div className="flex items-center gap-x-2.5">
        <input type="checkbox" aria-label={`Marcar ${item.name}`} checked={picked} onChange={() => onPick(item.id)} className="size-4 shrink-0 accent-[#2EEBC8]" />
        <span className="flex size-11 shrink-0 items-center justify-center rounded-xl border border-line bg-void">
          <ItemSprite icon={item.icon} size={34} alt="" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold" title={item.name}>{item.name}</p>
          <Prices item={item} />
          <Holders item={item} reserve={rule ? rule.reserve : null} />
        </div>
        <Switch label={`Vender ${item.name} automaticamente`} on={!!rule} onChange={(on) => onChange(item.id, on ? newRule(item) : null)} />
      </div>
      {rule && (
        <div className="mt-2 flex flex-wrap items-end gap-x-3 gap-y-2 pl-[1.875rem] text-xs text-mute">
          <label className="flex flex-col gap-1">
            Vender por
            <select className="field" value={rule.moeda} onChange={(e) => set({ moeda: e.target.value as SaleRule["moeda"], confirmed: undefined, ...(rule.strategy === "fixed" ? { value: (e.target.value === "gold" ? item.gold : item.orb) ?? 1 } : {}) })}>
              <option value="gold">Ouro</option>
              <option value="orb">Gemas</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            Preço
            <select
              className="field"
              value={kind!}
              onChange={(e) => {
                if (e.target.value === "percent") set({ strategy: "market_pct", value: 100, period: rule.period ?? DEFAULT_PERIOD, confirmed: undefined });
                else if (e.target.value === "fixed") set({ strategy: "fixed", value: (rule.moeda === "gold" ? item.minGold ?? item.gold : item.minOrb ?? item.orb) ?? 1, confirmed: undefined });
              }}
            >
              <option value="percent">Porcentagem (%)</option>
              <option value="fixed">Preço fixo</option>
              {kind === "legacy" && <option value="legacy">{legacyLabel(rule)}</option>}
            </select>
          </label>
          {kind === "fixed" && (
            <label className="flex flex-col gap-1">
              Preço exato por unidade
              <NumberField className="w-36" value={rule.value} min={1} onChange={(v) => set({ value: Math.round(v) })} />
            </label>
          )}
          {kind === "percent" && (
            <PeriodSelect name={item.name} value={rule.period ?? DEFAULT_PERIOD} onChange={(period) => set({ period, confirmed: undefined })} />
          )}
          {kind === "percent" && (
            <div className="flex flex-col gap-1">
              <span>Porcentagem da média</span>
              <PercentControl name={item.name} value={rule.value} onChange={(value) => set({ value })} />
            </div>
          )}
          {kind !== "fixed" && (
            <label className="flex flex-col gap-1">
              Nunca abaixo de
              <NumberField className="w-28" value={rule.minPrice} onChange={(v) => set({ minPrice: Math.round(v) })} />
            </label>
          )}
          <label className="flex flex-col gap-1">
            Guardar na mochila
            <NumberField className="w-24" value={rule.reserve} onChange={(v) => set({ reserve: Math.round(v) })} />
          </label>
          {loss && (
            <p className="flex w-full items-center gap-1.5 text-sm font-semibold text-poke-red">
              <TriangleAlert className="size-4 shrink-0" aria-hidden />
              {loss.ref != null ? `Bloqueado: ${num(loss.price)} é menos de 70% do mercado (${num(loss.ref)}).` : `Bloqueado: sem preço de mercado para conferir ${num(loss.price)}.`} Salve o perfil para confirmar.
            </p>
          )}
        </div>
      )}
    </li>
  );
});

type Draft = { id: number | null; name: string; rules: Record<number, SaleRule>; enabled: boolean };
const toDraft = (p: SaleProfile): Draft => ({ id: p.id, name: p.name, rules: Object.fromEntries(p.rules.map((r) => [r.itemId, r])), enabled: p.enabled !== false });
const emptyDraft = (): Draft => ({ id: null, name: "", rules: {}, enabled: true });

/** Linha da lista de perfis (à esquerda): abrir, renomear e excluir. */
function ProfileEntry({ name, sub, on, onOpen, onRename, onDelete }: { name: string; sub: string; on: boolean; onOpen: () => void; onRename?: (name: string) => Promise<void>; onDelete?: () => void }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(name);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (editing) input.current?.select();
  }, [editing]);
  const commit = async () => {
    const t = text.trim();
    setEditing(false);
    if (t && t !== name) await onRename?.(t);
    else setText(name);
  };
  return (
    <li className={`rounded-[10px] border transition-colors ${on ? "border-edge bg-surface" : "border-transparent hover:bg-surface"}`}>
      {editing ? (
        <div className="flex items-center gap-1 p-2">
          <input
            ref={input}
            aria-label="Novo nome do perfil"
            className="field min-w-0 flex-1"
            maxLength={40}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void commit();
              if (e.key === "Escape") {
                setText(name);
                setEditing(false);
              }
            }}
          />
          <button type="button" className="btn !px-2" aria-label="Confirmar o nome" onClick={() => void commit()}>
            <Check className="size-4" aria-hidden />
          </button>
        </div>
      ) : (
        <div>
          <button type="button" aria-current={on} onClick={onOpen} className="block w-full min-w-0 px-3.5 py-2.5 text-left">
            <span className="block truncate text-lg leading-tight text-fg" title={name}>{name || "Novo perfil"}</span>
            <span className="mt-0.5 block truncate text-xs text-mute">{sub}</span>
          </button>
          {on && (onRename || onDelete) && (
            <div className="flex items-center gap-2 px-3.5 pb-2.5">
              {onRename && (
                <button type="button" className="btn" aria-label={`Renomear ${name}`} onClick={() => { setText(name); setEditing(true); }}>
                  <Pencil className="size-4" aria-hidden /> Renomear
                </button>
              )}
              {onDelete && <DeleteTrigger aria-label={`Excluir ${name}`} onClick={onDelete} />}
            </div>
          )}
        </div>
      )}
    </li>
  );
}

/** Sub-aba "Mercado & Vendas": perfis à esquerda; à direita, busca, filtros, edição em massa e a lista única. */
export function SalesView() {
  const { data, reload } = useSaleProfiles();
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [filter, setFilter] = useState<FilterId>("all");
  const [tab, setTab] = useState<TabId>("dashboard");
  const [query, setQuery] = useState("");
  /** Vendas abaixo de 70% que faltam confirmar antes de salvar (uma por vez). */
  const [pending, setPending] = useState<{ applyTo: string[]; ids: number[]; rules: Record<number, SaleRule> } | null>(null);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [bulk, setBulk] = useState<{ moeda: SaleRule["moeda"]; kind: BulkKind; percent: number; price: number; reserve: number; period: PeriodId }>({ moeda: "gold", kind: "percent", percent: 100, price: 0, reserve: 0, period: DEFAULT_PERIOD });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [asking, setAsking] = useState(false);
  const ids = useAccountIds();
  const accounts = useAccountsMap();

  const loadCatalog = useCallback(() => {
    setError("");
    salesApi.catalog().then(setCatalog).catch((e) => setError(errorText(e, "Não consegui carregar os itens.")));
  }, []);
  useEffect(loadCatalog, [loadCatalog]);
  // Preços ao vivo: a lista se atualiza sozinha enquanto está aberta.
  useEffect(() => everyWhileVisible(() => void salesApi.catalog().then(setCatalog).catch(() => undefined), 60_000), []);

  // Abre o primeiro perfil salvo; sem nenhum, começa um novo.
  useEffect(() => {
    if (data && !draft) setDraft(data.profiles[0] ? toDraft(data.profiles[0]) : emptyDraft());
  }, [data, draft]);

  const change = useCallback((id: number, rule: SaleRule | null) => {
    setMsg(null);
    setDraft((d) => {
      if (!d) return d;
      const rules = { ...d.rules };
      if (rule) rules[id] = rule;
      else delete rules[id];
      return { ...d, rules };
    });
  }, []);
  const pick = useCallback((id: number) => setPicked((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id);
    else n.add(id);
    return n;
  }), []);

  const rules = draft?.rules;
  const searching = query.trim().toLowerCase();
  // "Ativos" depende das regras; os outros filtros não, para a lista não ser refeita a cada tecla num preço.
  const onIds = filter === "on" ? Object.keys(rules ?? {}).join(",") : "";
  const shown = useMemo(
    () => {
      const on = Object.fromEntries(onIds.split(",").filter(Boolean).map((id) => [id, true]));
      // A busca procura nas três abas; sem busca, vale a aba aberta e o filtro.
      return (catalog?.items ?? []).filter((i) => (searching ? i.name.toLowerCase().includes(searching) : inTab(i, tab) && matchesFilter(i, filter, on)));
    },
    [catalog, searching, filter, tab, onIds],
  );

  if (!data || !draft) return <p className="card p-10 text-center text-mute">Carregando vendas…</p>;
  const activeCount = Object.keys(draft.rules).length;
  const unsaved = draftChanged(data.profiles.find((p) => p.id === draft.id), draft);
  const users = draft.id == null ? [] : ids.filter((a) => data.active[a] === draft.id);
  const visibleIds = shown.map((i) => i.id);
  const pickedHere = visibleIds.filter((id) => picked.has(id)).length;
  const allPicked = visibleIds.length > 0 && pickedHere === visibleIds.length;

  const byId = (id: number) => catalog?.items.find((i) => i.id === id);
  const save = (applyTo: string[]) => {
    const losing = Object.values(draft.rules).filter((r) => {
      const item = byId(r.itemId);
      return item && lossOf(r, item);
    });
    if (losing.length) setPending({ applyTo, ids: losing.map((r) => r.itemId), rules: draft.rules });
    else void write(applyTo, draft.rules);
  };

  const answer = (confirmed: boolean) => {
    if (!pending) return;
    const [id, ...rest] = pending.ids;
    const item = byId(id!);
    const rule = pending.rules[id!];
    const loss = item && rule ? lossOf(rule, item) : null;
    let next = pending.rules;
    if (loss && rule) {
      if (confirmed) next = { ...next, [id!]: { ...rule, confirmed: loss } };
      // "Manter bloqueado": o alerta geral não volta a perguntar pelo mesmo preço.
      else for (const a of [...pending.applyTo, ...ids.filter((x) => data.active[x] === draft.id)]) dismissLoss(lossKey(a, id!, rule.moeda, loss.price));
    }
    if (rest.length) setPending({ ...pending, ids: rest, rules: next });
    else {
      setPending(null);
      setDraft((d) => (d ? { ...d, rules: next } : d));
      void write(pending.applyTo, next);
    }
  };

  const write = async (applyTo: string[], toSave: Record<number, SaleRule>) => {
    setBusy(true);
    setMsg(null);
    try {
      const list = Object.values(toSave);
      const r = draft.id == null ? await salesApi.create(draft.name.trim() || "Perfil de venda", list) : await salesApi.update(draft.id, draft.name, list);
      if (draft.id == null && !draft.enabled) await salesApi.setEnabled(r.profile.id, false);
      for (const a of applyTo) await salesApi.apply(a, r.profile.id);
      setDraft((d) => (d ? { ...d, id: r.profile.id, name: r.profile.name } : d));
      await reload();
      setMsg({ ok: true, text: applyTo.length ? `Salvo. ${applyTo.length} conta(s) vendendo com este perfil.` : "Perfil de venda salvo. Escolha-o no cartão da conta para começar a vender." });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  const lossFor = (p: typeof pending) => {
    const item = p && byId(p.ids[0]!);
    const rule = p && p.rules[p.ids[0]!];
    const loss = item && rule ? lossOf(rule, item) : null;
    return item && rule && loss ? { name: item.name, price: loss.price, market: loss.ref, moeda: rule.moeda } : null;
  };

  const remove = async () => {
    if (draft.id == null) return;
    setBusy(true);
    try {
      await salesApi.remove(draft.id);
      setDraft(null);
      await reload();
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Não consegui apagar.") });
    } finally {
      setBusy(false);
      setAsking(false);
    }
  };

  const rename = async (p: SaleProfile, name: string) => {
    setMsg(null);
    try {
      await salesApi.update(p.id, name, p.rules);
      setDraft((d) => (d && d.id === p.id ? { ...d, name } : d));
      await reload();
    } catch (e) {
      setMsg({ ok: false, text: errorText(e, "Não consegui renomear.") });
    }
  };

  const open = (d: Draft) => {
    setMsg(null);
    setFilter("all");
    setTab("dashboard");
    setPicked(new Set());
    setDraft(d);
  };

  const applyToPicked = () => {
    if (!catalog || picked.size === 0) return;
    const value = bulk.kind === "percent" ? bulk.percent : bulk.price;
    setDraft({ ...draft, rules: applyBulk(draft.rules, catalog.items, picked, { moeda: bulk.moeda, kind: bulk.kind, value, reserve: bulk.reserve, period: bulk.period }) });
    setMsg({ ok: true, text: `Aplicado a ${picked.size} ${picked.size === 1 ? "item" : "itens"}. Clique em Salvar perfil de venda para valer.` });
  };

  // A chave geral vale na hora para um perfil salvo; num perfil novo, vai junto quando ele for salvo.
  const switchAll = async (on: boolean) => {
    setDraft({ ...draft, enabled: on });
    if (draft.id == null) return;
    setMsg(null);
    try {
      await salesApi.setEnabled(draft.id, on);
      await reload();
      setMsg({ ok: true, text: on ? "Vendas deste perfil ligadas." : "Vendas deste perfil desligadas. As regras continuam salvas." });
    } catch (e) {
      setDraft((d) => (d ? { ...d, enabled: !on } : d));
      setMsg({ ok: false, text: errorText(e, "Não consegui mudar a chave geral.") });
    }
  };

  return (
    <div className="grid items-start gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
      <aside className="space-y-3 lg:sticky lg:top-0">
        <button type="button" className="btn w-full" onClick={() => open(emptyDraft())}>
          <Plus className="size-4" aria-hidden /> Novo perfil de venda
        </button>
        <ul className="space-y-1">
          {data.profiles.map((p) => {
            const using = ids.filter((a) => data.active[a] === p.id).map((a) => accounts[a]?.nick ?? a);
            return (
              <ProfileEntry
                key={p.id}
                name={draft.id === p.id ? draft.name : p.name}
                sub={(p.enabled === false ? "Desligado. " : "") + (using.length ? `Em uso: ${using.join(", ")}` : `${p.rules.length} ${p.rules.length === 1 ? "item" : "itens"}`)}
                on={draft.id === p.id}
                onOpen={() => open(toDraft(p))}
                onRename={(n) => rename(p, n)}
                onDelete={() => setAsking(true)}
              />
            );
          })}
          {draft.id == null && <ProfileEntry name={draft.name} sub="Novo, ainda não salvo" on onOpen={() => undefined} />}
        </ul>
        {draft.id == null && (
          <input aria-label="Nome do perfil de venda" className="field w-full" placeholder="Nome do novo perfil (ex.: Venda rápida 99%)" maxLength={40} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        )}
      </aside>

      <div className="min-w-0 space-y-3">
        <div role="status" className={`card flex items-center justify-between gap-3 p-4 ${draft.enabled ? "!border-edge bg-edge/10" : "!border-poke-red/70 bg-poke-red/10"}`}>
          <div className="min-w-0">
            <p className={`text-lg font-bold ${draft.enabled ? "text-poke-green" : "text-poke-red"}`}>{draft.enabled ? "Vendas LIGADAS" : "Vendas DESLIGADAS"}</p>
            <p className="text-xs text-mute">Chave geral deste perfil: liga ou desliga de uma vez todas as vendas dele, sem apagar as regras.</p>
          </div>
          <div className="shrink-0 origin-right scale-150 pr-1">
            <Switch label="Ligar ou desligar todas as vendas deste perfil" on={draft.enabled} onChange={(on) => void switchAll(on)} />
          </div>
        </div>
        <div className="card overflow-hidden">
          <div className="space-y-3 border-b border-line p-3 sm:p-4">
            <label className="relative block w-full sm:w-80">
              <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-mute" aria-hidden />
              <input aria-label="Procurar item" className="field w-full !pl-9" placeholder="Procurar item" value={query} onChange={(e) => setQuery(e.target.value)} />
            </label>
            <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-3" role="tablist" aria-label="Categoria do item">
              {TABS.map((t) => {
                const on = !searching && tab === t.id;
                return (
                  <button key={t.id} type="button" role="tab" aria-selected={on} onClick={() => { setTab(t.id); setQuery(""); }} className={`min-h-11 rounded-xl border-2 px-3 py-1.5 text-sm font-semibold transition-colors ${on ? "border-edge bg-edge/15 text-fg" : "border-line bg-tile text-mute hover:text-fg"}`}>
                    {t.label} <span className="tnum opacity-70">({(catalog?.items ?? []).filter((i) => inTab(i, t.id)).length})</span>
                  </button>
                );
              })}
            </div>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filtros rápidos">
              {FILTERS.map((f) => (
                <button key={f.id} type="button" aria-pressed={!searching && filter === f.id} onClick={() => { setFilter(f.id); setQuery(""); }} className={`rounded-full border px-3 py-1 text-sm transition-colors ${!searching && filter === f.id ? "border-edge bg-edge/15 text-fg" : "border-line text-mute hover:text-fg"}`}>
                  {f.label}
                </button>
              ))}
            </div>
            {catalog && !catalog.pricesOk && (
              <p className="text-sm text-poke-yellow">
                Sem preços do Market agora (é preciso uma conta conectada).{" "}
                <button type="button" className="underline underline-offset-2" onClick={loadCatalog}>Tentar de novo</button>
              </p>
            )}

            {/* Edição em massa: marque os itens da lista e aplique moeda, preço e quantidade de uma vez. */}
            <div className="space-y-2 rounded-xl border border-line bg-tile p-3">
              <div className="flex flex-wrap items-end gap-x-3 gap-y-2">
                <label className="flex items-center gap-2 self-center text-sm font-medium">
                  <input type="checkbox" className="size-4 accent-[#2EEBC8]" checked={allPicked} onChange={() => setPicked((s) => toggleAll(s, visibleIds))} disabled={visibleIds.length === 0} />
                  Marcar / Desmarcar todos
                  <span className="tnum text-mute">({picked.size} marcados)</span>
                </label>
                <label className="flex flex-col gap-1 text-xs text-mute">
                  Moeda
                  <select className="field" value={bulk.moeda} onChange={(e) => setBulk({ ...bulk, moeda: e.target.value as SaleRule["moeda"] })}>
                    <option value="gold">Ouro</option>
                    <option value="orb">Gemas</option>
                  </select>
                </label>
                <label className="flex flex-col gap-1 text-xs text-mute">
                  Preço
                  <select className="field" value={bulk.kind} onChange={(e) => setBulk({ ...bulk, kind: e.target.value as BulkKind })}>
                    <option value="percent">Porcentagem (%)</option>
                    <option value="fixed">Preço Fixo</option>
                  </select>
                </label>
                {bulk.kind === "percent" ? (
                  <>
                    <div className="text-xs text-mute">
                      <PeriodSelect name="todos os marcados" value={bulk.period} onChange={(period) => setBulk((b) => ({ ...b, period }))} />
                    </div>
                    <div className="flex flex-col gap-1 text-xs text-mute">
                      <span>Porcentagem da média</span>
                      <PercentControl name="todos os marcados" value={bulk.percent} onChange={(percent) => setBulk((b) => ({ ...b, percent }))} />
                    </div>
                  </>
                ) : (
                  <label className="flex flex-col gap-1 text-xs text-mute">
                    Preço por unidade (0 = média)
                    <NumberField className="w-32" value={bulk.price} min={0} onChange={(v) => setBulk({ ...bulk, price: Math.round(v) })} />
                  </label>
                )}
                <label className="flex flex-col gap-1 text-xs text-mute">
                  Guardar na mochila
                  <NumberField className="w-28" value={bulk.reserve} onChange={(v) => setBulk({ ...bulk, reserve: Math.round(v) })} />
                </label>
                <button type="button" className="btn-primary" disabled={picked.size === 0} onClick={applyToPicked}>
                  Aplicar em todos os marcados
                </button>
              </div>
              {bulk.kind === "fixed" && (
                <p className="text-xs text-poke-yellow">
                  <b>(Não recomendado)</b> Um preço fixo em vários itens de uma vez ignora o Mercado: itens de valores diferentes saem pelo mesmo preço. Com 0, cada item usa a própria média.
                </p>
              )}
            </div>
          </div>

          {!catalog ? (
            <p className="p-10 text-center text-mute">{error || "Carregando itens e preços…"}</p>
          ) : shown.length === 0 ? (
            <p className="p-10 text-center text-mute">{filter === "listed" ? "Nenhum item seu desta aba está anunciado no Market agora." : filter === "on" ? "Nenhum item desta aba está ativo neste perfil." : "Nenhum item encontrado."}</p>
          ) : (
            <ul>
              {shown.map((i) => (
                <ItemRow key={i.id} item={i} rule={draft.rules[i.id]} picked={picked.has(i.id)} onPick={pick} onChange={change} />
              ))}
            </ul>
          )}
        </div>

        <div className="card sticky bottom-0 z-20 flex flex-wrap items-center gap-2.5 p-3 sm:px-5">
          <p className="mr-auto text-sm text-mute">
            <span className="tnum text-fg">{activeCount}</span> {activeCount === 1 ? "item à venda" : "itens à venda"}
            {users.length > 0 && <> neste perfil, usado por {users.map((a) => accounts[a]?.nick ?? a).join(", ")}</>}
            {unsaved && <b role="status" className="ml-2 text-poke-yellow">Mudanças ainda não salvas: o bot só usa o que for salvo.</b>}
          </p>
          <button type="button" className="btn-primary" disabled={busy} onClick={() => save([])}>
            {busy ? "Salvando…" : "Salvar perfil de venda"}
          </button>
          {ids.length > 0 && (
            <button type="button" className="btn" disabled={busy || activeCount === 0} onClick={() => save(ids)}>
              Salvar e usar em todas
            </button>
          )}
          {msg && <div className="w-full"><Notice msg={msg} /></div>}
        </div>
      </div>
      <LossAlert loss={lossFor(pending)} extra={pending && pending.ids.length > 1 ? `Mais ${pending.ids.length - 1} item(ns) abaixo de 70% depois deste.` : undefined} onConfirm={() => answer(true)} onKeep={() => answer(false)} />
      <ConfirmDialog
        open={asking}
        title={`Excluir o perfil ${draft.name}?`}
        busy={busy}
        bin
        onCancel={() => setAsking(false)}
        onConfirm={() => void remove()}
        message="As contas que usam este perfil param de vender automaticamente. Anúncios já feitos continuam no Market."
      />
    </div>
  );
}
