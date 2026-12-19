/** Editor de captura e avisos, por conta: a espécie decide a bola; Shiny, P4+ e nota decidem o aviso. */
import { ChevronDown, Plus, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { AccountBar, AccountPanel } from "@/components/AccountBar";
import { AlertsMenu } from "@/components/AlertsMenu";
import { Notice, errorText } from "@/components/form";
import { captureApi, type FilterConfig, type FilterMode } from "@/lib/captureApi";
import { addSpecies, removeSpecies, searchSpecies } from "@/lib/captureEditor";
import { useAccountIds } from "@/lib/telemetry";

const MODES: { id: FilterMode; title: string; desc: string }[] = [
  { id: "all", title: "Capturar tudo", desc: "O bot joga a bola em todo Pokémon derrotado." },
  { id: "only", title: "Só as espécies da lista", desc: "Joga a bola só nas espécies escolhidas." },
  { id: "except", title: "Tudo, menos a lista", desc: "Joga a bola em tudo, menos nas espécies escolhidas." },
];

/** Busca por nome e a lista das espécies escolhidas, em etiquetas que se tiram com um clique. */
function SpeciesPicker({ label, all, value, onChange }: { label: string; all: string[]; value: string[]; onChange: (v: string[]) => void }) {
  const [query, setQuery] = useState("");
  const found = useMemo(() => searchSpecies(all, query, value), [all, query, value]);
  const add = (name: string) => {
    onChange(addSpecies(value, name));
    setQuery("");
  };
  return (
    <div className="space-y-2">
      <label className="flex flex-col gap-1 text-xs text-mute">
        {label}
        <input
          className="field w-full"
          value={query}
          placeholder="Digite o nome do Pokémon"
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && found[0]) add(found[0]);
          }}
        />
      </label>
      {found.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Resultados da busca">
          {found.map((n) => (
            <li key={n}>
              <button type="button" className="btn !px-2.5 !py-1 text-sm" onClick={() => add(n)}>
                <Plus className="size-3.5" aria-hidden /> {n}
              </button>
            </li>
          ))}
        </ul>
      )}
      {value.length === 0 ? (
        <p className="text-xs text-mute">Nenhuma espécie escolhida.</p>
      ) : (
        <ul className="flex flex-wrap gap-1.5" aria-label="Espécies escolhidas">
          {value.map((n) => (
            <li key={n}>
              <button type="button" className="inline-flex items-center gap-1.5 rounded-full border border-edge bg-edge/10 py-1 pl-3 pr-2 text-sm" aria-label={`Tirar ${n}`} onClick={() => onChange(removeSpecies(value, n))}>
                {n} <X className="size-3.5 text-mute" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Section({ title, hint, children }: { title: string; hint: string; children: React.ReactNode }) {
  return (
    <section className="card space-y-4 p-4 sm:p-5">
      <div>
        <h2 className="text-lg font-semibold">{title}</h2>
        <p className="mt-1 max-w-prose text-sm text-mute">{hint}</p>
      </div>
      {children}
    </section>
  );
}

function BallFilter({ acc }: { acc: string }) {
  const [cfg, setCfg] = useState<FilterConfig | null>(null);
  const [names, setNames] = useState<string[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setCfg(null);
    setMsg(null);
    captureApi.filter(acc).then(
      (r) => {
        setCfg({ mode: r.mode, species: r.species, once: r.once });
        setNames(r.suggestions);
      },
      (e) => setMsg({ ok: false, text: errorText(e, "Não consegui ler o filtro.") }),
    );
  }, [acc]);
  if (!cfg) return <section className="card p-5 text-sm text-mute">{msg ? <Notice msg={msg} /> : "Carregando o filtro de captura…"}</section>;
  const set = (patch: Partial<FilterConfig>) => {
    setCfg({ ...cfg, ...patch });
    setMsg(null);
  };
  const save = async () => {
    setBusy(true);
    try {
      const r = await captureApi.saveFilter(acc, cfg);
      setCfg({ mode: r.mode, species: r.species, once: r.once });
      setMsg({ ok: true, text: "Filtro de captura salvo." });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Section title="O que o bot captura" hint="Antes da bola o jogo só mostra a espécie do Pokémon. Por isso o arremesso é decidido por espécie: Shiny, P4+ e nota só aparecem depois da captura (veja o aviso abaixo).">
      <div role="radiogroup" aria-label="Quais espécies capturar" className="grid gap-2 sm:grid-cols-3">
        {MODES.map((m) => (
          <button key={m.id} type="button" role="radio" aria-checked={cfg.mode === m.id} onClick={() => set({ mode: m.id })} className={`rounded-xl border-2 p-3 text-left transition-colors ${cfg.mode === m.id ? "border-edge bg-edge/10" : "border-line bg-tile hover:border-edge"}`}>
            <b className="block text-sm">{m.title}</b>
            <span className="text-xs text-mute">{m.desc}</span>
          </button>
        ))}
      </div>
      {cfg.mode !== "all" && <SpeciesPicker label="Espécies da lista" all={names} value={cfg.species} onChange={(species) => set({ species })} />}
      {cfg.mode === "only" && (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 size-4 accent-[#2EEBC8]" checked={!!cfg.once} onChange={(e) => set({ once: e.target.checked })} />
          Parar de jogar a bola em cada espécie depois de capturá-la uma vez
        </label>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void save()}>Salvar filtro de captura</button>
        <Notice msg={msg} />
      </div>
    </Section>
  );
}

/** Captura e avisos de cada conta, dentro da tela dos perfis de Hunt. Abre sozinho quando se chega pela Pokébola. */
export function CaptureSection() {
  const ids = useAccountIds();
  const [picked, setPicked] = useState("");
  const [open, setOpen] = useState(() => location.hash.includes("captura"));
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    if (location.hash.includes("captura")) box.current?.scrollIntoView({ block: "start" });
  }, []);
  const acc = ids.includes(picked) ? picked : (ids[0] ?? "");
  if (!acc) return null;
  return (
    <section ref={box} className="card p-4 sm:p-5">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center justify-between gap-3 text-left">
        <span>
          <span className="section-title block">Captura e avisos</span>
          <span className="mt-0.5 block text-sm text-mute">Em quais espécies jogar a bola e o que merece aviso, conta por conta.</span>
        </span>
        <ChevronDown className={`size-5 shrink-0 text-mute transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      {open && (
        <div className="mt-4">
          <AccountBar value={acc} onChange={setPicked} label="Conta de captura e avisos" />
          <AccountPanel account={acc} className="space-y-3">
            <BallFilter key={`f${acc}`} acc={acc} />
            <section className="card space-y-3 p-4 sm:p-5">
              <h2 className="text-lg font-semibold">Avisos</h2>
              <p className="text-sm text-mute">O jogo só mostra Shiny e nota depois da captura: marque o que merece aviso, basta um.</p>
              <AlertsMenu key={acc} acc={acc} />
            </section>
          </AccountPanel>
        </div>
      )}
    </section>
  );
}
