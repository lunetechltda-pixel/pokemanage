import { ItemSprite } from "@/components/Sprites";

export interface PickItem {
  id: number;
  name: string;
  icon?: string | null;
}

/** Escolha de um item com o sprite do jogo ao lado do nome. `none` é a opção "a que a conta já usa". */
export function ItemPicker({ label, items, value, onChange, none }: { label: string; items: PickItem[]; value: number | null; onChange: (id: number | null) => void; none?: string }) {
  const options: (PickItem | null)[] = none ? [null, ...items] : items;
  return (
    <div role="radiogroup" aria-label={label} className="grid grid-cols-2 gap-1.5">
      {options.map((item) => {
        const on = (item?.id ?? null) === value || (item === null && !value);
        return (
          <button
            key={item?.id ?? "none"}
            type="button"
            role="radio"
            aria-checked={on}
            onClick={() => onChange(item?.id ?? null)}
            title={item?.name ?? none}
            className={`flex min-h-12 min-w-0 items-center gap-2 rounded-xl border px-2 py-1.5 text-left transition-colors ${item === null ? "col-span-2" : ""} ${on ? "border-edge bg-edge/10" : "border-line bg-raised hover:border-[#4a5a5c]"}`}
          >
            {item ? <ItemSprite icon={item.icon} size={32} /> : null}
            <span className={`min-w-0 break-words text-xs font-semibold leading-tight ${on ? "text-poke-gold" : "text-fg"}`}>{item ? item.name : none}</span>
          </button>
        );
      })}
    </div>
  );
}

/** Barra deslizante de porcentagem, com o valor sempre à vista. */
export function PercentSlider({ label, value, onChange, min = 5, max = 95 }: { label: string; value: number; onChange: (v: number) => void; min?: number; max?: number }) {
  const pct = ((value - min) / (max - min)) * 100;
  return (
    <div className="flex flex-col gap-1.5 text-xs text-mute">
      <div className="flex items-baseline justify-between gap-2">
        <label htmlFor={`slider-${label}`}>{label}</label>
        <output htmlFor={`slider-${label}`} className="tnum text-base font-semibold text-poke-gold">{value}%</output>
      </div>
      <input
        id={`slider-${label}`}
        type="range"
        min={min}
        max={max}
        step={1}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-2 w-full cursor-pointer appearance-none rounded-full accent-[#2EEBC8]"
        style={{ background: `linear-gradient(to right, #2EEBC8 ${pct}%, #2d3639 ${pct}%)` }}
      />
      <div className="flex justify-between text-[11px]">
        <span>{min}%</span>
        <span>{max}%</span>
      </div>
    </div>
  );
}
