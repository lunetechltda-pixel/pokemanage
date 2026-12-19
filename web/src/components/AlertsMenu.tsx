/** Os avisos de captura de uma conta, só em caixinhas: cada marcação já fica salva. Usado no perfil de Hunt e na Pokébola. */
import { useEffect, useMemo, useState } from "react";
import { Notice, errorText } from "@/components/form";
import { captureApi } from "@/lib/captureApi";
import { addSpecies, changeAlerts, gradeText, parseGrade, removeSpecies, searchSpecies, type AlertConfig } from "@/lib/captureEditor";

const box = "size-4 shrink-0 accent-[#2EEBC8]";

export function AlertsMenu({ acc }: { acc: string }) {
  const [cfg, setCfg] = useState<AlertConfig | null>(null);
  const [names, setNames] = useState<string[]>([]);
  const [useGrade, setUseGrade] = useState(false);
  const [grade, setGrade] = useState("");
  const [query, setQuery] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = (r: AlertConfig) => {
    setCfg({ on: r.on, species: r.species, p4: r.p4, p45: r.p45, shiny: r.shiny, minGrade: r.minGrade });
    setUseGrade(r.on && r.minGrade != null);
    setGrade(gradeText(r.minGrade));
  };
  useEffect(() => {
    setCfg(null);
    setMsg(null);
    captureApi.alerts(acc).then(
      (r) => {
        load(r);
        setNames(r.suggestions);
      },
      (e) => setMsg({ ok: false, text: errorText(e, "Não consegui ler os avisos.") }),
    );
  }, [acc]);

  const found = useMemo(() => searchSpecies(names, query, cfg?.on ? cfg.species : [], 6), [names, query, cfg]);
  if (!cfg) return msg ? <Notice msg={msg} /> : <p className="text-sm text-mute">Carregando os avisos…</p>;

  const save = (patch: Partial<AlertConfig>) => {
    const next = changeAlerts(cfg, patch);
    setCfg(next);
    setMsg(null);
    captureApi.saveAlerts(acc, { ...next, minGrade: gradeText(next.minGrade) }).then(load, (e) => setMsg({ ok: false, text: errorText(e) }));
  };
  const saveGrade = () => {
    const parsed = parseGrade(grade);
    if (parsed.ok && parsed.value != null) save({ minGrade: parsed.value });
    else if (grade.trim()) setMsg({ ok: false, text: "Digite uma nota de 0 a 10, como 3,8 ou 4.3." });
  };
  const check = (label: string, checked: boolean, onChange: (v: boolean) => void) => (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input type="checkbox" className={box} checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  );
  const species = cfg.on ? cfg.species : [];

  return (
    <div className="space-y-2.5">
      <div className="grid gap-2 sm:grid-cols-2">
        {check("Avisar no Discord", cfg.on, (on) => save({ on }))}
        {check("Shiny", cfg.on && cfg.shiny, (shiny) => save({ shiny }))}
        {check("P4,5 (nota 4,5 ou mais)", cfg.on && !!cfg.p45, (p45) => save({ p45 }))}
        {check("P4 (nota 4,0 ou mais)", cfg.on && cfg.p4, (p4) => save({ p4 }))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {check("Nota mínima", useGrade, (on) => {
          setUseGrade(on);
          if (!on) save({ minGrade: null });
          else if (grade.trim()) saveGrade();
        })}
        {useGrade && <input className="field w-20" inputMode="decimal" aria-label="Nota mínima" placeholder="4,3" value={grade} onChange={(e) => setGrade(e.target.value)} onBlur={saveGrade} onKeyDown={(e) => e.key === "Enter" && saveGrade()} />}
      </div>
      <div className="space-y-1.5">
        <input className="field w-full" aria-label="Procurar espécie para avisar" placeholder="Avisar de uma espécie: digite o nome" value={query} onChange={(e) => setQuery(e.target.value)} />
        {found.map((n) => (
          <div key={n}>
            {check(n, false, () => {
              save({ species: addSpecies(species, n) });
              setQuery("");
            })}
          </div>
        ))}
        {species.length > 0 && (
          <div className="flex max-h-28 flex-wrap gap-x-4 gap-y-1.5 overflow-y-auto" aria-label="Espécies com aviso">
            {species.map((n) => (
              <div key={n}>{check(n, true, () => save({ species: removeSpecies(species, n) }))}</div>
            ))}
          </div>
        )}
      </div>
      <Notice msg={msg} />
    </div>
  );
}
