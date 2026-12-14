/** Contadores do cartão compacto: drops que valem Gemas, shinies e capturas, em casas de largura fixa. */
import { CaptureBadge } from "@/components/CaptureBadge";
import { Fit } from "@/components/Fit";
import { ItemSprite } from "@/components/Sprites";
import type { AccountSnapshot } from "@/lib/types";
import { fmtCompact } from "@/lib/utils";

const DROPS = [
  { key: "bike", label: "Fragmentos de Bicicleta", icon: "/img/itens/fragmento-bicicleta.png" },
  { key: "key", label: "Fragmentos de Chave", icon: "/img/itens/fragmento-chave.png" },
  { key: "shinyStone", label: "Fragmentos de Stone Shiny", icon: "/img/itens/shiny-stone.png" },
];

function Chip({ title, icon, value }: { title: string; icon: React.ReactNode; value: number }) {
  return (
    <span title={`${title}: ${value.toLocaleString("pt-BR")}`} className="flex h-7 min-w-0 items-center gap-1 rounded-full border border-line bg-tile px-2 text-xs leading-none">
      {icon}
      <b className="tnum min-w-0 flex-1 text-fg">
        <Fit align="right">{fmtCompact(value)}</Fit>
      </b>
      <span className="sr-only"> {title}</span>
    </span>
  );
}

export function CompactCounters({ acc }: { acc: AccountSnapshot }) {
  const drops = acc.session?.drops ?? [];
  const tokens = drops.filter((d) => /boss token/i.test(d.name)).reduce((s, d) => s + d.qty, 0);
  const qty = (key: string) => drops.find((d) => d.key === key)?.qty ?? 0;
  const shinies = acc.session?.shinies;
  return (
    <div className="grid grid-cols-4 gap-1 sm:grid-cols-7">
      <Chip title="Boss Tokens na sessão" icon={<ItemSprite icon="/assets/site/assets/items/bronze_boss_token.png" size={16} />} value={tokens} />
      {DROPS.map((d) => (
        <Chip key={d.key} title={`${d.label} na sessão`} icon={<ItemSprite icon={d.icon} size={16} />} value={qty(d.key)} />
      ))}
      <Chip title="Shinies vistos na sessão" icon={<span aria-hidden>✨v</span>} value={shinies?.seen ?? 0} />
      <Chip title="Shinies capturados na sessão" icon={<span aria-hidden>✨c</span>} value={shinies?.captured ?? 0} />
      <span className="min-w-0">
        <CaptureBadge acc={acc} compact />
      </span>
    </div>
  );
}
