import { CalendarCheck, Crosshair, Store } from "lucide-react";
import { useState } from "react";
import { errorText } from "@/components/form";
import { activitiesApi, useActivityProfiles } from "@/lib/activities";
import { profilesApi, useProfiles } from "@/lib/profiles";
import { salesApi, useSaleProfiles } from "@/lib/sales";

const CUSTOM = -1; // a conta tem ajustes gravados fora de um perfil
const UNSET = -2; // nunca escolhido aqui, ou contas com escolhas diferentes
const CREATE = -3;
const NONE = 0; // "Nenhum": desliga o módulo para a conta

type Msg = { ok: boolean; text: string } | null;

const ICONS: [string, typeof Crosshair][] = [["Hunt", Crosshair], ["Mercado", Store], ["Atividades", CalendarCheck]];

function Select({ label, value, disabled, onPick, children, dense = false }: { label: string; value: number; disabled: boolean; onPick: (id: number) => void; children: React.ReactNode; dense?: boolean }) {
  const Icon = ICONS.find(([k]) => label.includes(k))?.[1];
  if (dense && Icon)
    return (
      <label className="relative flex min-w-0 text-mute" title={label}>
        <span className="sr-only">{label}</span>
        <Icon className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2" aria-hidden />
        <select aria-label={label} className="field w-full min-w-0 !h-6 !pl-7 !pr-1.5 !text-xs font-medium" value={value} disabled={disabled} onChange={(e) => onPick(Number(e.target.value))}>
          {children}
        </select>
      </label>
    );
  return (
    <label className={`flex min-w-0 flex-col text-mute ${dense ? "gap-0.5 text-[10px] leading-none" : "gap-1 text-xs"}`}>
      {label}
      <select className={`field w-full min-w-0 font-medium ${dense ? "!h-7 !px-2 !text-xs" : "!h-9 !px-2.5"}`} value={value} disabled={disabled} onChange={(e) => onPick(Number(e.target.value))}>
        {children}
      </select>
    </label>
  );
}

/** Os três seletores de um conjunto de contas: Hunt, Mercado e Atividades. */
function Selectors({ accIds, dense = false }: { accIds: string[]; dense?: boolean }) {
  const auto = useProfiles();
  const sale = useSaleProfiles();
  const activity = useActivityProfiles();
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<Msg>(null);
  if (!auto.data || !sale.data || !activity.data) return null;

  // Com várias contas, o seletor só mostra um perfil quando todas usam o mesmo.
  const common = (pick: (acc: string) => number) => {
    const values = new Set(accIds.map(pick));
    return values.size === 1 ? [...values][0]! : UNSET;
  };
  const off = auto.data.off ?? [];
  const autoValue = common((a) => (off.includes(a) ? NONE : (auto.data!.active[a] ?? UNSET)));
  const custom = sale.data.custom ?? [];
  const saleValue = common((a) => sale.data!.active[a] ?? (custom.includes(a) ? CUSTOM : NONE));
  const oldActivities = activity.data.custom;
  const activityValue = common((a) => activity.data!.active[a] ?? (oldActivities.includes(a) ? CUSTOM : NONE));
  const many = accIds.length > 1;

  const run = async (action: (acc: string) => Promise<string | undefined>, done: string) => {
    setBusy(true);
    setMsg(null);
    const failed: string[] = [];
    let note = "";
    for (const acc of accIds) {
      try {
        note = (await action(acc)) ?? note;
      } catch (e) {
        failed.push(errorText(e, "Não consegui aplicar."));
      }
    }
    await Promise.all([auto.reload(), sale.reload(), activity.reload()]);
    setMsg(failed.length ? { ok: false, text: many ? `Falhou em ${failed.length} conta(s): ${failed[0]}` : failed[0] } : { ok: true, text: note || done });
    setBusy(false);
  };

  const create = (hash: string) => {
    location.hash = hash;
  };
  const pickAuto = (id: number) =>
    id === CREATE
      ? create("automacao")
      : id >= 0 &&
        void run(async (acc) => {
          const r = await profilesApi.apply(acc, id);
          return r.warnings[0] ?? (r.restart ? "Aplicado. A conta reconecta por alguns segundos." : undefined);
        }, id ? "Perfil aplicado." : "Hunt desligada: a conta não caça nem compra consumíveis.");
  const pickSale = (id: number) =>
    id === CREATE
      ? create("automacao/venda")
      : id >= 0 &&
        void run(async (acc) => {
          await salesApi.apply(acc, id);
          return undefined;
        }, id ? "Venda automática ligada." : "Venda automática desligada.");
  const pickActivity = (id: number) =>
    id === CREATE
      ? create("automacao/atividades")
      : id >= 0 &&
        void run(async (acc) => {
          await activitiesApi.apply(acc, id);
          return undefined;
        }, id ? "Atividades ligadas." : "Atividades desligadas.");

  /** "Nenhum" sempre primeiro; depois os perfis. */
  const options = (value: number, profiles: { id: number; name: string; enabled?: boolean }[], customLabel: string) => (
    <>
      <option value={NONE}>Nenhum</option>
      {value === UNSET && <option value={UNSET} disabled>{many ? "Escolher…" : "Sem perfil"}</option>}
      {value === CUSTOM && <option value={CUSTOM} disabled>{customLabel}</option>}
      {profiles.map((p) => (
        <option key={p.id} value={p.id}>{p.name}{p.enabled === false ? " (desligado)" : ""}</option>
      ))}
      {profiles.length === 0 && <option value={CREATE}>Criar perfil…</option>}
    </>
  );

  return (
    <div className="relative" onPointerDown={(e) => e.stopPropagation()}>
      <div className={`grid ${dense ? "grid-cols-3 gap-1" : "grid-cols-2 gap-2 sm:grid-cols-3"}`}>
        <Select dense={dense} label="Perfil de Hunt" value={autoValue} disabled={busy} onPick={pickAuto}>
          {options(autoValue, auto.data.profiles, "")}
        </Select>
        <Select dense={dense} label="Perfil de Mercado" value={saleValue} disabled={busy} onPick={pickSale}>
          {options(saleValue, sale.data.profiles, "Regras antigas da conta")}
        </Select>
        <div className={dense ? "grid" : "col-span-2 grid sm:col-span-1"}>
          <Select dense={dense} label="Perfil de Atividades" value={activityValue} disabled={busy} onPick={pickActivity}>
            {options(activityValue, activity.data.profiles, "Ajustes antigos da conta")}
          </Select>
        </div>
      </div>
      {msg && (
        <p role="status" className={`absolute inset-x-0 top-full z-10 truncate rounded-b-lg bg-surface px-1 text-xs ${msg.ok ? "text-poke-green" : "text-poke-yellow"}`} title={msg.text}>
          {msg.text}
        </p>
      )}
    </div>
  );
}

export const AccountSelectors = ({ accId, dense = false }: { accId: string; dense?: boolean }) => <Selectors accIds={[accId]} dense={dense} />;
export const AllAccountSelectors = ({ accIds }: { accIds: string[] }) => <Selectors accIds={accIds} />;
