import { useEffect, useState } from "react";
import { admin } from "@/lib/admin";
import { ALL, proxyGroups, type ProxyGroup } from "@/lib/proxyFilter";
import { useAccountsSelect } from "@/lib/telemetry";

const KEY = "pokeidle-dash-proxy";
const read = () => {
  try {
    return localStorage.getItem(KEY) || ALL;
  } catch {
    return ALL;
  }
};

/** Os grupos por IP de saída e o que está escolhido (lembrado neste computador). */
export function useProxyFilter(ids: string[]) {
  const [selected, setSelected] = useState(read);
  const [saved, setSaved] = useState<{ label: string; host: string; lastIp: string | null }[]>([]);
  useEffect(() => {
    // Só para mostrar o IP de cada proxy; se não vier, fica o nome.
    void admin.proxies().then((r) => setSaved(r.proxies), () => {});
  }, []);
  // Só o proxy de cada conta: os números que chegam a todo instante não redesenham o Dashboard.
  const rows = useAccountsSelect((m) => JSON.stringify(ids.map((i) => [i, m[i]?.proxy ?? null, m[i]?.proxyName ?? null])));
  const accounts = Object.fromEntries((JSON.parse(rows) as [string, string | null, string | null][]).map(([id, proxy, proxyName]) => [id, { proxy, proxyName }]));
  const groups = proxyGroups(ids, accounts, saved);
  const value = groups.some((g) => g.key === selected) ? selected : ALL;
  const select = (key: string) => {
    setSelected(key);
    try {
      localStorage.setItem(KEY, key);
    } catch {
      /* sem armazenamento, vale só agora */
    }
  };
  return { groups, value, select };
}

export function ProxyFilter({ groups, value, onChange, total }: { groups: ProxyGroup[]; value: string; onChange: (key: string) => void; total: number }) {
  if (!groups.length) return null;
  const options = [{ key: ALL, label: "Todas", count: total }, ...groups.map((g) => ({ key: g.key, label: g.label, count: g.ids.length }))];
  return (
    <div role="group" aria-label="Filtrar contas por proxy" className="flex flex-wrap gap-1.5">
      {options.map((o) => (
        <button key={o.key} type="button" className="btn !min-h-8 !py-1 text-xs" aria-pressed={value === o.key} data-active={value === o.key} onClick={() => onChange(o.key)}>
          <span className="max-w-[16rem] truncate">{o.label}</span>
          <span className="tnum text-mute">{o.count}</span>
        </button>
      ))}
    </div>
  );
}
