import { Coins, Gem, RefreshCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Switch } from "@/components/bossUi";
import { Labeled, Notice, NumberField, errorText } from "@/components/form";
import { ItemSprite } from "@/components/Sprites";
import { arbitrageApi, useArbitrage, type ArbitrageConfig, type ResellMode } from "@/lib/arbitrage";

const compact = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 2 });
const full = new Intl.NumberFormat("pt-BR");
const hhmm = (ts: number) => new Date(ts).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

const COMPARE_KEY = "pokeidle.arbitrage.compare";
/** Itens desmarcados em "comparar" (a visão do ranking; não muda o que o bot compra). */
function loadSkipped(): number[] {
  try {
    const v = JSON.parse(localStorage.getItem(COMPARE_KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => Number.isInteger(x)) : [];
  } catch {
    return [];
  }
}

/** Colunas fixas da lista: cada número fica sempre no mesmo lugar. */
const COLS = "grid-cols-[1.25rem_1.5rem_minmax(8rem,1fr)_7rem_7rem_8rem_7rem_3rem]";

const EMPTY: ArbitrageConfig = { on: false, items: [], accounts: [], maxCostPerGem: 5_500_000, reserveGold: 0, resell: { mode: "floor_pct", value: 100 }, maxQty: 10 };

function Chip({ on, onClick, children, label }: { on: boolean; onClick: () => void; children: React.ReactNode; label: string }) {
  return (
    <button type="button" role="checkbox" aria-checked={on} aria-label={label} onClick={onClick} className={`inline-flex items-center gap-2 rounded-full border py-1 pl-2 pr-3 text-sm transition-colors ${on ? "border-edge bg-edge/10 text-fg" : "border-line bg-raised text-mute hover:text-fg"}`}>
      {children}
    </button>
  );
}

/** Calculadora de custo por Gema e o bot que compra em ouro e revende por Gemas. Nasce desligado. */
export function ArbitrageView() {
  const { data, error, reload, setData } = useArbitrage();
  const [cfg, setCfg] = useState<ArbitrageConfig>(EMPTY);
  const [loaded, setLoaded] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [skipped, setSkipped] = useState<number[]>(loadSkipped);

  const compare = (id: number) =>
    setSkipped((s) => {
      const next = s.includes(id) ? s.filter((x) => x !== id) : [...s, id];
      try {
        localStorage.setItem(COMPARE_KEY, JSON.stringify(next));
      } catch {
        /* sem armazenamento: a escolha vale só nesta sessão */
      }
      return next;
    });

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

  const rows = data?.rows ?? [];
  const best = rows.find((r) => !skipped.includes(r.id));
  const cap = cfg.maxCostPerGem;

  return (
    <div className="space-y-4">
      <div className="card space-y-5 p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold">Calculadora &amp; Arbitragem (Ouro → Gema)</h2>
            <p className="mt-1 max-w-prose text-sm text-mute">
              Compara o menor preço em ouro com o menor preço em Gemas de cada item e mostra quanto ouro custa cada Gema. O bot, se você ligar, compra só em ouro (nunca gasta Gemas) e revende por Gemas, dentro das travas abaixo.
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
          <div className="space-y-4">
            <p className="rounded-xl border border-line bg-tile px-3 py-2 text-xs leading-relaxed text-mute">
              Para cada item da lista abaixo, o interruptor liga a <b className="text-fg">compra por ouro e a revenda por Gemas</b> automáticas. A caixa da esquerda só escolhe quais itens entram na comparação.
              {cfg.items.length === 0 ? " Nenhum item está ligado ainda." : ` ${cfg.items.length} ${cfg.items.length === 1 ? "item ligado" : "itens ligados"}.`}
            </p>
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
          </div>

          <div className="grid grid-cols-2 gap-3 self-start">
            <Labeled label="Teto de custo por Gema (ouro)">
              <NumberField className="w-full" value={cfg.maxCostPerGem} min={1} step={100_000} onChange={(v) => edit({ maxCostPerGem: v })} />
            </Labeled>
            <Labeled label="Reserva mínima de ouro">
              <NumberField className="w-full" value={cfg.reserveGold} min={0} step={100_000} onChange={(v) => edit({ reserveGold: v })} />
            </Labeled>
            <Labeled label="Revender por">
              <select className="field w-full" value={cfg.resell.mode} onChange={(e) => edit({ resell: { mode: e.target.value as ResellMode, value: e.target.value === "fixed" ? 1 : 100 } })}>
                <option value="floor_pct">% do piso em Gemas</option>
                <option value="fixed">Preço fixo em Gemas</option>
              </select>
            </Labeled>
            <Labeled label={cfg.resell.mode === "fixed" ? "Gemas por unidade" : "% do piso de Gemas"}>
              <NumberField className="w-full" value={cfg.resell.value} min={1} onChange={(v) => edit({ resell: { ...cfg.resell, value: v } })} />
            </Labeled>
            <Labeled label="Unidades por compra">
              <NumberField className="w-full" value={cfg.maxQty} min={1} onChange={(v) => edit({ maxQty: v })} />
            </Labeled>
            <div className="col-span-2 rounded-xl border border-line bg-tile px-3 py-2 text-xs leading-relaxed text-mute">
              Só compra se o ouro por Gema ficar até <b className="text-fg">{full.format(cap)}</b>, sempre deixa <b className="text-fg">{full.format(cfg.reserveGold)}</b> de ouro na conta e, ao chegar na mochila, anuncia por Gemas
              {cfg.resell.mode === "fixed" ? ` a ${cfg.resell.value} cada.` : ` a ${cfg.resell.value}% do menor preço em Gemas.`}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button type="button" className="btn btn-primary" disabled={busy || !dirty} onClick={() => void save()}>
            Salvar travas
          </button>
          <Notice msg={msg} />
        </div>
      </div>

      <div className="card p-4 sm:p-6">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-base font-semibold">Ranking agora: do menor custo por Gema ao maior</h3>
            {best && (
              <p className="text-sm text-mute">
                Mais barato: <b className="text-fg">{best.name}</b>, {full.format(Math.round(best.costPerGem))} de ouro por Gema.
              </p>
            )}
          </div>
          <button type="button" className="btn" onClick={() => void reload(true)}>
            <RefreshCw className="size-4" aria-hidden /> Atualizar
          </button>
        </div>
        {error && !data && <Notice msg={{ ok: false, text: error }} />}
        {data && rows.length === 0 && <p className="text-sm text-mute">Sem preços em ouro e em Gemas ao mesmo tempo para comparar.</p>}
        {rows.length > 0 && (
          <div className="overflow-x-auto">
            <div className="min-w-[48rem]">
              <div className={`grid items-center gap-x-3 border-b border-line px-2 pb-2 text-xs text-mute ${COLS}`} aria-hidden>
                <span /><span>#</span><span>Item</span>
                <span className="text-right"><Coins className="mr-1 inline size-3.5" aria-hidden />Menor em ouro</span>
                <span className="text-right"><Gem className="mr-1 inline size-3.5" aria-hidden />Menor em Gemas</span>
                <span className="text-right">Custo por 1 Gema</span>
                <span className="text-right">Pela média</span>
                <span className="text-center">Auto</span>
              </div>
              <ul>
                {rows.map((r) => {
                  const ok = r.costPerGem <= cap;
                  const allowed = cfg.items.includes(r.id);
                  const compared = !skipped.includes(r.id);
                  return (
                    <li key={r.id} className={`grid items-center gap-x-3 border-b border-line px-2 py-2 last:border-b-0 ${COLS} ${allowed ? "bg-edge/[0.06]" : ""} ${compared ? "" : "opacity-45"}`}>
                      <input type="checkbox" aria-label={`Comparar ${r.name}`} checked={compared} onChange={() => compare(r.id)} className="size-4 accent-[#2EEBC8]" />
                      <span className="tnum text-mute">{compared ? rows.filter((x) => !skipped.includes(x.id)).indexOf(r) + 1 : "—"}</span>
                      <span className="flex min-w-0 items-center gap-2">
                        <ItemSprite icon={r.icon} size={30} />
                        <span className="min-w-0 truncate font-medium" title={r.name}>{r.name}</span>
                        {allowed && ok && <span className="shrink-0 rounded-full bg-poke-green/15 px-1.5 py-px text-[10px] font-bold text-poke-green">o bot compra</span>}
                      </span>
                      <span className="tnum text-right">{full.format(r.minGold)}</span>
                      <span className="tnum text-right">{full.format(r.minOrb)}</span>
                      <span className={`tnum text-right font-semibold ${ok ? "text-poke-green" : "text-fg"}`}>{full.format(Math.round(r.costPerGem))}</span>
                      <span className="tnum text-right text-mute">{r.avgCostPerGem ? full.format(Math.round(r.avgCostPerGem)) : "—"}</span>
                      <span className="flex justify-center">
                        <Switch label={`Comprar e revender ${r.name} automaticamente`} on={allowed} onChange={() => edit({ items: toggle(cfg.items, r.id) })} />
                      </span>
                    </li>
                  );
                })}
              </ul>
            </div>
          </div>
        )}
        <p className="mt-3 text-xs text-mute">Verde: dentro do seu teto. Itens desmarcados saem da comparação, mas se estiverem ligados no interruptor o bot continua comprando. O preço em Gemas é o menor anúncio de outro jogador; anúncios de fachada (bem abaixo da média) ficam de fora.</p>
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
