import { Plus, RefreshCw, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { Switch } from "@/components/bossUi";
import { Labeled, Notice, NumberField, errorText } from "@/components/form";
import { ItemSprite } from "@/components/Sprites";
import { arbitrageApi, useArbitrage, useQuote, type ArbitrageConfig, type ArbitrageDeal, type CatalogEntry } from "@/lib/arbitrage";
import { PERIOD_OPTIONS, minSellFor, netProfit, profitText, type PeriodId } from "@/lib/arbitrageCalc";

const compact = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 2 });
const full = new Intl.NumberFormat("pt-BR");
const hhmm = (ts: number) => new Date(ts).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const periodLabel = (id: PeriodId) => PERIOD_OPTIONS.find((p) => p.id === id)?.label.toLowerCase() ?? id;

const EMPTY: ArbitrageConfig = { on: false, accounts: [], reserveGold: 0, maxQty: 10, feePct: null, deals: [] };
const NEW_DEAL: ArbitrageDeal = { itemId: 0, period: "24h", buyUpTo: 0, sellFor: 0 };

function Chip({ on, onClick, children, label }: { on: boolean; onClick: () => void; children: React.ReactNode; label: string }) {
  return (
    <button type="button" role="checkbox" aria-checked={on} aria-label={label} onClick={onClick} className={`inline-flex items-center gap-2 rounded-full border py-1 pl-2 pr-3 text-sm transition-colors ${on ? "border-edge bg-edge/10 text-fg" : "border-line bg-raised text-mute hover:text-fg"}`}>
      {children}
    </button>
  );
}

/** Retido x disponível, lado a lado: o bot só compra do disponível. */
function Prices({ itemId, period }: { itemId: number; period: PeriodId }) {
  const { quote, error } = useQuote(itemId, period);
  const cell = (title: string, hint: string, at: { price: number; qty: number } | null | undefined, tone: string) => (
    <div className={`rounded-xl border px-3 py-2 ${tone}`}>
      <p className="text-xs text-mute">{title}</p>
      <p className="tnum text-lg font-bold">{at ? full.format(at.price) : "—"}</p>
      <p className="text-[11px] text-mute">{at ? `${full.format(at.qty)} ${at.qty === 1 ? "unidade" : "unidades"}. ${hint}` : hint}</p>
    </div>
  );
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-2">
        {cell("Menor preço retido", "Presas na espera de compra do jogo. O bot ignora.", quote?.retained, "border-line bg-tile")}
        {cell("Menor preço disponível", "Prontas para comprar agora. O bot mira aqui.", quote?.available, "border-edge bg-edge/10")}
      </div>
      <p className="text-xs text-mute">
        {error ? <span className="text-poke-red">{error}</span> : !quote ? "Lendo os preços…" : quote.avg ? (
          <>
            Preço justo ({periodLabel(period)}): <b className="tnum text-fg">{full.format(Math.round(quote.avg.avg))}</b>, média de {quote.avg.sales} vendas
            {quote.avg.dropped > 0 && `, sem ${quote.avg.dropped} fora do padrão`}.
          </>
        ) : (
          `Poucas vendas em ${periodLabel(period)} para uma média confiável.`
        )}
      </p>
    </div>
  );
}

/** Uma arbitragem: item, período, os dois preços de mercado, "Comprar até", "Vender por" e o lucro líquido. */
function DealCard({ deal, catalog, fee, taken, onChange, onRemove, onAdd }: {
  deal: ArbitrageDeal;
  catalog: CatalogEntry[];
  fee: number | null;
  taken: number[];
  onChange: (d: ArbitrageDeal) => void;
  onRemove: () => void;
  onAdd?: () => void;
}) {
  const item = catalog.find((c) => c.id === deal.itemId) ?? null;
  const [text, setText] = useState(item?.name ?? "");
  useEffect(() => setText(item?.name ?? ""), [item?.name]);
  const { quote } = useQuote(deal.itemId || null, deal.period);
  const profit = fee != null && deal.buyUpTo > 0 && deal.sellFor > 0 ? netProfit(deal.buyUpTo, deal.sellFor, fee) : null;
  const set = (patch: Partial<ArbitrageDeal>) => onChange({ ...deal, ...patch });
  const pick = (name: string) => {
    setText(name);
    const found = catalog.find((c) => c.name.toLowerCase() === name.trim().toLowerCase());
    if (found && !taken.includes(found.id)) set({ itemId: found.id, buyUpTo: found.minGold ?? 0, sellFor: 0 });
  };
  const listId = `arb-items-${deal.itemId || "new"}`;
  return (
    <section className={`card space-y-3 p-4 ${profit && !profit.ok ? "!border-poke-red/70" : ""}`} aria-label={item ? `Arbitragem de ${item.name}` : "Nova arbitragem"}>
      <div className="flex flex-wrap items-end gap-3">
        <span className="flex size-12 shrink-0 items-center justify-center rounded-xl border border-line bg-void">
          <ItemSprite icon={item?.icon ?? null} size={36} alt="" />
        </span>
        <label className="flex min-w-[12rem] flex-1 flex-col gap-1 text-xs text-mute">
          Item
          <input className="field w-full" list={listId} value={text} placeholder="Buscar o item pelo nome" onChange={(e) => pick(e.target.value)} />
          <datalist id={listId}>
            {catalog.filter((c) => !taken.includes(c.id)).map((c) => <option key={c.id} value={c.name} />)}
          </datalist>
        </label>
        <label className="flex flex-col gap-1 text-xs text-mute">
          Período do preço justo
          <select className="field" value={deal.period} onChange={(e) => set({ period: e.target.value as PeriodId })}>
            {PERIOD_OPTIONS.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </label>
        <button type="button" className="btn" aria-label={`Remover ${item?.name ?? "arbitragem"}`} onClick={onRemove}>
          <Trash2 className="size-4" aria-hidden /> Remover
        </button>
      </div>

      {deal.itemId > 0 && <Prices itemId={deal.itemId} period={deal.period} />}

      {deal.itemId > 0 && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Labeled label="Comprar até (ouro por unidade)">
            <div className="flex flex-wrap items-center gap-2">
              <NumberField className="w-40" value={deal.buyUpTo} min={1} onChange={(v) => set({ buyUpTo: Math.round(v) })} />
              {quote?.available && <button type="button" className="btn" onClick={() => set({ buyUpTo: quote.available!.price })}>Usar o disponível</button>}
            </div>
          </Labeled>
          <Labeled label="Vender por (ouro por unidade)">
            <div className="flex flex-wrap items-center gap-2">
              <NumberField className="w-40" value={deal.sellFor} min={1} onChange={(v) => set({ sellFor: Math.round(v) })} />
              {fee != null && deal.buyUpTo > 0 && <button type="button" className="btn" onClick={() => set({ sellFor: minSellFor(deal.buyUpTo, fee) })}>Menor com lucro</button>}
              {quote?.avg && <button type="button" className="btn" onClick={() => set({ sellFor: Math.round(quote.avg!.avg) })}>Usar o preço justo</button>}
            </div>
          </Labeled>
        </div>
      )}

      {deal.itemId > 0 && (
        <div role="status" className={`flex items-start gap-2 rounded-xl border px-3 py-2 text-sm font-semibold ${profit == null ? "border-line bg-tile text-mute" : profit.ok ? "border-poke-green/50 bg-poke-green/10 text-poke-green" : "border-poke-red/60 bg-poke-red/10 text-poke-red"}`}>
          {profit && !profit.ok && <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />}
          <span>
            {fee == null ? "Informe a taxa da loja (acima) para calcular o lucro líquido." : profit == null ? "Preencha “Comprar até” e “Vender por” para calcular o lucro líquido." : profitText(profit, fee)}
            {profit && !profit.ok && fee != null && <span className="block font-normal">Venda por pelo menos {full.format(minSellFor(deal.buyUpTo, fee))} para sobrar lucro.</span>}
          </span>
        </div>
      )}
      {onAdd && (
        <button type="button" className="btn btn-primary" disabled={deal.itemId < 1 || deal.buyUpTo < 1 || deal.sellFor < 1} onClick={onAdd}>
          Adicionar à lista
        </button>
      )}
    </section>
  );
}

/** Arbitragem sob demanda: só os itens que você escolher, comprando o que está disponível e revendendo com lucro líquido. */
export function ArbitrageView() {
  const { data, error, reload, setData } = useArbitrage();
  const [cfg, setCfg] = useState<ArbitrageConfig>(EMPTY);
  const [loaded, setLoaded] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [draft, setDraft] = useState<ArbitrageDeal | null>(null);

  useEffect(() => {
    if (data && !loaded) {
      setCfg(data.config);
      setLoaded(true);
    }
  }, [data, loaded]);

  const edit = (patch: Partial<ArbitrageConfig>) => {
    setCfg((c) => ({ ...c, ...patch }));
    setDirty(true);
    setMsg(null);
  };
  const toggle = (list: number[], id: number) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  const catalog = data?.catalog ?? [];
  const taken = cfg.deals.map((d) => d.itemId);

  const save = async (next: ArbitrageConfig = cfg) => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await arbitrageApi.save(next);
      setCfg(r.config);
      setDirty(false);
      if (data) setData({ ...data, config: r.config, log: r.log });
      setMsg({ ok: true, text: r.config.on ? "Auto-Arbitragem ativa." : "Configuração salva. O bot está inativo." });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="card space-y-5 p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold">Arbitragem sob demanda (Ouro → Ouro)</h2>
            <p className="mt-1 max-w-prose text-sm text-mute">
              Escolha só os itens que quer negociar. O bot compra em ouro apenas os anúncios <b className="text-fg">disponíveis</b> (nunca os retidos na espera do jogo, nunca em Gemas) até o seu limite e revende por ouro, e a calculadora mostra o lucro líquido depois da taxa da loja.
            </p>
          </div>
          <div className={`flex items-center gap-3 rounded-2xl border px-4 py-2.5 ${cfg.on ? "border-edge bg-edge/10" : "border-line bg-tile"}`}>
            <div className="text-right">
              <p className="text-xs text-mute">Auto-Arbitragem</p>
              <p className={`text-sm font-semibold ${cfg.on ? "text-poke-gold" : "text-fg"}`}>{cfg.on ? "Ativo" : "Inativo"}</p>
            </div>
            <Switch label="Auto-Arbitragem" on={cfg.on} disabled={busy} onChange={(on) => void save({ ...cfg, on })} />
          </div>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <p className="mb-2 text-sm font-medium">Contas que o bot pode usar</p>
            <div className="flex flex-wrap gap-1.5">
              {(data?.accounts ?? []).map((a) => (
                <Chip key={a.id} on={cfg.accounts.includes(a.id)} label={`Usar a conta ${a.nick}`} onClick={() => edit({ accounts: toggle(cfg.accounts, a.id) })}>
                  {a.nick}
                  <span className="tnum text-xs text-mute">{compact.format(a.gold)}</span>
                </Chip>
              ))}
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3 self-start">
            <Labeled label="Taxa da loja na venda (%)">
              <NumberField className="w-full" value={cfg.feePct ?? 0} min={0} step={0.5} onChange={(v) => edit({ feePct: v })} />
            </Labeled>
            <Labeled label="Reserva de ouro">
              <NumberField className="w-full" value={cfg.reserveGold} min={0} step={100_000} onChange={(v) => edit({ reserveGold: v })} />
            </Labeled>
            <Labeled label="Unidades por compra">
              <NumberField className="w-full" value={cfg.maxQty} min={1} onChange={(v) => edit({ maxQty: v })} />
            </Labeled>
            <p className="col-span-3 text-xs text-mute">
              {data?.detectedFee != null ? (
                <>
                  Nas suas vendas a loja cobrou <b className="text-fg">{data.detectedFee.toLocaleString("pt-BR")}%</b>.{" "}
                  {cfg.feePct !== data.detectedFee && <button type="button" className="underline" onClick={() => edit({ feePct: data.detectedFee })}>Usar essa taxa</button>}
                </>
              ) : (
                "Sem vendas suas para ver a taxa da loja: digite a taxa que o jogo cobra. Sem ela o bot não liga."
              )}
              {cfg.feePct == null && <span className="ml-1 font-semibold text-poke-yellow">Taxa ainda não definida.</span>}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button type="button" className="btn btn-primary" disabled={busy || !dirty} onClick={() => void save()}>
            Salvar
          </button>
          <Notice msg={msg} />
        </div>
      </div>

      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-base font-semibold">Suas arbitragens</h3>
          <div className="flex gap-2">
            <button type="button" className="btn" onClick={() => void reload(true)}>
              <RefreshCw className="size-4" aria-hidden /> Atualizar
            </button>
            <button type="button" className="btn btn-primary" disabled={draft != null || cfg.deals.length >= 12} onClick={() => setDraft({ ...NEW_DEAL })}>
              <Plus className="size-4" aria-hidden /> Adicionar Arbitragem
            </button>
          </div>
        </div>
        {error && !data && <Notice msg={{ ok: false, text: error }} />}
        {draft && (
          <DealCard
            deal={draft}
            catalog={catalog}
            fee={cfg.feePct}
            taken={taken}
            onChange={setDraft}
            onRemove={() => setDraft(null)}
            onAdd={() => {
              edit({ deals: [...cfg.deals, draft] });
              setDraft(null);
            }}
          />
        )}
        {cfg.deals.length === 0 && !draft && <p className="card p-6 text-center text-sm text-mute">Nenhuma arbitragem ainda. Clique em “Adicionar Arbitragem” e escolha um item.</p>}
        {cfg.deals.map((d, i) => (
          <DealCard
            key={d.itemId}
            deal={d}
            catalog={catalog}
            fee={cfg.feePct}
            taken={taken.filter((id) => id !== d.itemId)}
            onChange={(next) => edit({ deals: cfg.deals.map((x, k) => (k === i ? next : x)) })}
            onRemove={() => edit({ deals: cfg.deals.filter((_, k) => k !== i) })}
          />
        ))}
      </div>

      <div className="card p-4 sm:p-6">
        <h3 className="mb-2 text-base font-semibold">O que o bot fez</h3>
        {data && data.log.length === 0 ? (
          <p className="text-sm text-mute">Nada ainda.</p>
        ) : (
          <ul className="space-y-1 text-sm">
            {[...(data?.log ?? [])].reverse().map((l, i) => (
              <li key={`${l.ts}-${i}`} className="flex gap-3">
                <span className="tnum shrink-0 text-mute">{hhmm(l.ts)}</span>
                <span>{l.text}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
