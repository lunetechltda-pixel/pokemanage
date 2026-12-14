import { Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { evolveApi, type EvolveCfg, type EvolveData } from "@/lib/evolve";

/** Auto-evolução da conta principal; ao salvar, vale também para as outras contas selecionadas. */
export function EvolveBox({ accId, applyTo, nick }: { accId: string; applyTo: string[]; nick: string }) {
  const [d, setD] = useState<EvolveData | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [price, setPrice] = useState<string | null>(null); // teto sendo digitado
  const [wantBuy, setWantBuy] = useState(false);           // marcou "comprar", falta o teto
  const load = useCallback(() => evolveApi.get(accId).then(setD).catch((e) => setErr(e instanceof Error ? e.message : "Erro")), [accId]);
  useEffect(() => {
    void load();
    const t = setInterval(() => void load(), 8000);
    return () => clearInterval(t);
  }, [load]);

  const save = async (patch: Partial<EvolveCfg>) => {
    if (!d) return;
    const cfg: EvolveCfg = { on: d.on, minPotency: d.minPotency, includeTeam: d.includeTeam, buyStones: d.buyStones, maxStonePrice: d.maxStonePrice, ...patch };
    setErr(null);
    try {
      const res = await Promise.all(applyTo.map((a) => evolveApi.save(a, cfg)));
      setD(res[applyTo.indexOf(accId)] ?? res[0]);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Não consegui salvar.");
    }
  };

  const savePrice = () => {
    const v = Math.floor(Number(price));
    setPrice(null);
    if (price === null || !(v >= 1)) return;
    setWantBuy(false);
    void save({ buyStones: true, maxStonePrice: v });
  };

  if (!d) return err ? <p className="text-xs font-bold text-poke-red">{err}</p> : null;
  const buying = wantBuy || d.buyStones;
  return (
    <section className="card space-y-2.5 p-3 sm:p-4" aria-label="Auto-evolução">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="flex items-center gap-1.5 text-base font-extrabold">
            <Sparkles size={16} className="text-poke-gold" aria-hidden /> Auto-evolução · {nick}
          </h2>
          <p className="text-xs text-mute">
            Evolui sozinho quem já tem o nível e a pedra certa. Só espécies com um caminho de evolução, nunca Shiny. Se faltar a pedra, avisa no log ou compra no Market, só com ouro.
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={d.on}
          aria-label="Auto-evolução"
          onClick={() => void save({ on: !d.on })}
          className={`h-7 w-12 shrink-0 rounded-full border border-line p-0.5 transition ${d.on ? "bg-poke-gold" : "bg-tile"}`}
        >
          <span className={`block h-5 w-5 rounded-full bg-white transition ${d.on ? "translate-x-5" : ""}`} />
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2 text-xs text-mute">
          Potência mínima
          <select
            value={d.minPotency}
            onChange={(e) => void save({ minPotency: Number(e.target.value) })}
            className="rounded-lg border border-line bg-tile px-2 py-1 text-sm text-fg"
          >
            {[0, 1, 2, 3, 4, 5].map((n) => (
              <option key={n} value={n}>
                {n === 0 ? "qualquer" : `${n}★`}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 text-xs text-mute">
          <input type="checkbox" checked={d.includeTeam} onChange={(e) => void save({ includeTeam: e.target.checked })} />
          Incluir Pokémon do time
        </label>
        <label className="flex items-center gap-2 text-xs text-mute">
          <input
            type="checkbox"
            checked={buying}
            onChange={(e) => {
              if (!e.target.checked) {
                setWantBuy(false);
                if (d.buyStones) void save({ buyStones: false });
              } else if (d.maxStonePrice >= 1) void save({ buyStones: true });
              else setWantBuy(true);
            }}
          />
          Comprar a pedra que faltar
        </label>
        {buying && (
          <label className="flex items-center gap-2 text-xs text-mute">
            Pagar no máximo
            <input
              type="number"
              min={1}
              placeholder="ouro"
              value={price ?? (d.maxStonePrice || "")}
              onChange={(e) => setPrice(e.target.value)}
              onBlur={savePrice}
              onKeyDown={(e) => e.key === "Enter" && savePrice()}
              className="w-28 rounded-lg border border-line bg-tile px-2 py-1 text-sm text-fg"
            />
            de ouro por pedra
          </label>
        )}
        {wantBuy && <span className="text-xs font-bold text-poke-gold">Informe o preço máximo para ligar a compra.</span>}
      </div>
      {d.log.length > 0 && (
        <ul className="space-y-0.5 text-xs text-mute">
          {d.log.slice(-5).reverse().map((l, i) => (
            <li key={`${l.ts}-${i}`}>{new Date(l.ts).toLocaleTimeString("pt-BR")} · {l.text}</li>
          ))}
        </ul>
      )}
      {err && <p className="text-xs font-bold text-poke-red">{err}</p>}
    </section>
  );
}
