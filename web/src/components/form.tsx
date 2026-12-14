import { useEffect, useState, type ReactNode } from "react";
import { Switch } from "@/components/bossUi";

/** Peças de formulário das telas de perfis e de venda. Só o que se edita fica elevado. */

export function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="border-t border-line pt-6 first:border-t-0 first:pt-0">
      <h2 className="section-title">{title}</h2>
      {hint && <p className="mt-1 max-w-prose text-sm text-mute">{hint}</p>}
      <div className="mt-4">{children}</div>
    </section>
  );
}

/** Uma opção que liga e desliga, com os detalhes dela aparecendo só quando ligada. */
export function Option({ title, desc, on, onChange, children }: { title: string; desc?: string; on: boolean; onChange: (v: boolean) => void; children?: ReactNode }) {
  return (
    <div className="py-3.5 first:pt-0 last:pb-0">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm font-medium text-fg">{title}</p>
          {desc && <p className="mt-0.5 text-sm text-mute">{desc}</p>}
        </div>
        <Switch label={title} on={on} onChange={onChange} />
      </div>
      {on && children && <div className="mt-3 flex flex-wrap items-end gap-3">{children}</div>}
    </div>
  );
}

export function Labeled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5 text-xs text-mute">
      {label}
      {children}
    </label>
  );
}

/** Número digitável: deixa apagar o campo enquanto se digita e só avisa o pai com um número válido. */
export function NumberField({ value, onChange, className = "w-28", min = 0, step = 1, label }: { value: number; onChange: (v: number) => void; className?: string; min?: number; step?: number; label?: string }) {
  const [text, setText] = useState(String(value));
  useEffect(() => {
    setText((t) => (Number(t) === value && t !== "" ? t : String(value)));
  }, [value]);
  return (
    <input
      type="number"
      inputMode="decimal"
      aria-label={label}
      min={min}
      step={step}
      value={text}
      onChange={(e) => {
        setText(e.target.value);
        if (e.target.value !== "" && Number.isFinite(Number(e.target.value))) onChange(Number(e.target.value));
      }}
      onBlur={() => setText(String(value))}
      className={`field tnum ${className}`}
    />
  );
}

/** Escolha única em blocos: a marcada ganha a borda terracota. */
export function Choices<T extends string>({ label, options, value, onChange }: { label: string; options: { id: T; title: string; desc: string }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div role="radiogroup" aria-label={label} className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
      {options.map((o) => {
        const on = o.id === value;
        return (
          <button
            key={o.id}
            type="button"
            role="radio"
            aria-checked={on}
            onClick={() => onChange(o.id)}
            className={`rounded-[10px] border px-3.5 py-3 text-left transition-colors ${on ? "border-edge bg-edge/10" : "border-line bg-raised hover:border-[#4a5a5c]"}`}
          >
            <span className={`block text-sm font-semibold ${on ? "text-poke-gold" : "text-fg"}`}>{o.title}</span>
            <span className="mt-1 block text-xs leading-relaxed text-mute">{o.desc}</span>
          </button>
        );
      })}
    </div>
  );
}

export function Notice({ msg }: { msg: { ok: boolean; text: string } | null }) {
  if (!msg) return null;
  return (
    <p role="status" className={`text-sm ${msg.ok ? "text-poke-green" : "text-poke-red"}`}>
      {msg.text}
    </p>
  );
}

export const errorText = (e: unknown, fallback = "Não consegui salvar.") => (e instanceof Error ? e.message : fallback);
