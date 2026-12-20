import { useEffect, useState } from "react";
import { errorText, Notice } from "@/components/form";
import { call } from "@/lib/admin";

interface BrowserStatus {
  kind: string;
  custom: string;
  /** O que vai abrir de fato (cai para a janela do app se o escolhido não existir). */
  using: string;
  options: { id: string; name: string; path: string | null; found: boolean }[];
}

/** Configurações: qual navegador o botão "Abrir Navegador" usa. */
export function BrowserPicker() {
  const [status, setStatus] = useState<BrowserStatus | null>(null);
  const [kind, setKind] = useState("");
  const [custom, setCustom] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    call<BrowserStatus>("GET", "/api/browser").then(
      (s) => {
        setStatus(s);
        setKind(s.kind);
        setCustom(s.custom);
      },
      (e) => setMsg({ ok: false, text: errorText(e) }),
    );
  }, []);

  const save = async (next: string) => {
    setMsg(null);
    try {
      const s = await call<BrowserStatus>("PUT", "/api/browser", { kind: next, custom });
      setStatus(s);
      setCustom(s.custom);
      setMsg({ ok: true, text: `Pronto: as contas passam a abrir em ${s.options.find((o) => o.id === s.using)?.name ?? s.using}.` });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
    }
  };

  const pick = (id: string) => {
    setKind(id);
    setMsg(null);
    if (id !== "custom") void save(id);
  };

  const missing = status && status.kind !== status.using;

  return (
    <section className="card space-y-3 p-4 sm:p-5">
      <div>
        <h2 className="section-title">Navegador do bot</h2>
        <p className="mt-0.5 text-sm text-mute">Usado no login e no botão "Abrir Navegador": uma janela normal, com um perfil separado por conta e o proxy dela. Sem o escolhido, vale o primeiro que existir entre Brave, Chromium, Chrome e Edge.</p>
      </div>
      {status && (
        <div role="radiogroup" aria-label="Navegador do bot" className="grid gap-2 sm:grid-cols-2">
          {status.options.map((o) => {
            const on = o.id === kind;
            const detail = o.id === "embedded" ? "Não precisa de outro programa" : o.id === "custom" ? "Qualquer navegador baseado no Chromium" : (o.path ?? "Não encontrado neste computador");
            return (
              <button
                key={o.id}
                type="button"
                role="radio"
                aria-checked={on}
                onClick={() => pick(o.id)}
                className={`min-w-0 rounded-xl border px-3.5 py-2.5 text-left transition-colors ${on ? "border-edge bg-edge/10" : "border-line bg-raised hover:border-[#4a5a5c]"}`}
              >
                <span className={`block text-sm font-semibold ${on ? "text-poke-gold" : "text-fg"}`}>{o.name}</span>
                <span className="mt-0.5 block truncate text-xs text-mute" title={detail}>{detail}</span>
              </button>
            );
          })}
        </div>
      )}
      {kind === "custom" && (
        <div className="flex flex-wrap items-center gap-2">
          <input
            className="field min-w-0 flex-1"
            aria-label="Caminho do navegador"
            placeholder="C:\Program Files\...\navegador.exe"
            value={custom}
            onChange={(e) => setCustom(e.target.value)}
          />
          <button type="button" className="btn-primary" onClick={() => void save("custom")}>Usar este</button>
        </div>
      )}
      {missing && kind !== "custom" && <p className="text-sm text-poke-yellow">O escolhido não foi encontrado: por enquanto as contas abrem na janela do próprio app.</p>}
      <Notice msg={msg} />
    </section>
  );
}
