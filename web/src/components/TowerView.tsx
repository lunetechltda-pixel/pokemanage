import { RotateCcw, Shield, Swords } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { BossPriority, BossTargets, optionLabel } from "@/components/TowerExtras";
import { Switch } from "@/components/bossUi";
import { Labeled, NumberField, errorText } from "@/components/form";
import { SLOTS, type TowerBoss } from "@/lib/activities";
import { useAccountsMap } from "@/lib/telemetry";
import { defaultSide, floorGroups, setFloor, sideOf, type TowerSide } from "@/lib/towerFloors";
import { TOWER_TARGETS, towerCost, towerRaidApi, type TowerFloorsPatch, type TowerRaidData } from "@/lib/towerRaid";
import { everyWhileVisible } from "@/lib/visible";

const SIDES: { id: TowerSide; label: string; icon: typeof Swords }[] = [
  { id: "dano", label: "Dano", icon: Swords },
  { id: "defesa", label: "Tank / Defesa", icon: Shield },
];
const SAVE_DELAY_MS = 600;
const NEW_BLOCK: TowerBoss = { on: false, order: ["reviver", "curar", "aoe"], revive: { slots: [], order: [...SLOTS] }, heal: { slots: [...SLOTS], pct: 100 }, aoe: { slots: [], order: [...SLOTS], limit: 5 } };

/** A configuração da Torre de uma conta: lê, deixa editar na hora e grava logo depois (cada conta é independente). */
export function useTower(acc: string) {
  const [state, setState] = useState<{ acc: string; data: TowerRaidData } | null>(null);
  const [error, setError] = useState("");
  const pending = useRef<{ acc: string; patch: TowerFloorsPatch; timer: number } | null>(null);

  const flush = useCallback(() => {
    const p = pending.current;
    if (!p) return;
    pending.current = null;
    window.clearTimeout(p.timer);
    return towerRaidApi.patch(p.acc, p.patch).then(
      (data) => {
        setError("");
        if (!pending.current) setState({ acc: p.acc, data });
      },
      (e) => setError(errorText(e, "Não consegui salvar a Torre.")),
    );
  }, []);

  const load = useCallback(() => {
    if (!acc) return;
    towerRaidApi.get(acc).then(
      (data) => {
        if (!pending.current) setState({ acc, data });
      },
      (e) => setError(errorText(e, "Não consegui ler a Torre.")),
    );
  }, [acc]);

  useEffect(() => {
    setError("");
    load();
    const stop = everyWhileVisible(load, 5000);
    return () => {
      stop();
      flush(); // trocar de conta não pode perder o que acabou de ser marcado
    };
  }, [load, flush]);

  const save = useCallback(
    (patch: TowerFloorsPatch) => {
      if (pending.current && pending.current.acc !== acc) flush();
      const before = pending.current;
      if (before) window.clearTimeout(before.timer);
      const merged = { ...before?.patch, ...patch, bossBlocks: before?.patch.bossBlocks || patch.bossBlocks ? { ...before?.patch.bossBlocks, ...patch.bossBlocks } : undefined };
      pending.current = { acc, patch: merged, timer: window.setTimeout(flush, SAVE_DELAY_MS) };
      setState((s) => (s && s.acc === acc ? { acc, data: { ...s.data, ...patch, bossBlocks: { ...s.data.bossBlocks, ...patch.bossBlocks } } } : s));
    },
    [acc, flush],
  );

  return { data: state?.acc === acc ? state.data : null, error, save, flush };
}

function SideButton({ side, on, floor, onPick }: { side: (typeof SIDES)[number]; on: boolean; floor: number; onPick: () => void }) {
  const Icon = side.icon;
  return (
    <button type="button" role="radio" aria-checked={on} aria-label={`Andar ${floor}: ${side.label}`} onClick={onPick} className={`flex min-h-9 items-center justify-center gap-1.5 rounded-lg border px-2 text-sm font-semibold transition-colors ${on ? "border-edge bg-edge/15 text-fg" : "border-line text-mute hover:text-fg"}`}>
      <Icon className="size-3.5" aria-hidden />
      {side.label}
    </button>
  );
}

function BossSection({ floor, block, fallback, acc, team, onChange }: { floor: number; block: TowerBoss; fallback: string; acc: string; team: NonNullable<TowerRaidData["team"]>; onChange: (b: TowerBoss) => void }) {
  const nick = useAccountsMap()[acc]?.nick ?? acc;
  return (
    <details className="rounded-xl border border-edge/40 bg-surface p-2.5">
      <summary className="flex cursor-pointer items-center justify-between gap-2 text-sm font-semibold">
        <span>Condições do chefe · andar {floor}</span>
        <span className={`text-xs ${block.on ? "text-poke-green" : "text-mute"}`}>{block.on ? "prioridade por slot ligada" : fallback}</span>
      </summary>
      <div className="mt-2.5">
        <BossPriority title={`Chefe do andar ${floor}: o que fazer primeiro`} boss={block} team={team} accounts={[acc]} nickOf={() => nick} onChange={onChange} />
      </div>
    </details>
  );
}

export function TowerAccount({ acc, data, save, children }: { acc: string; data: TowerRaidData; save: (p: TowerFloorsPatch) => void; /** Os horários, logo abaixo do liga/desliga. */ children?: ReactNode }) {
  const nick = useAccountsMap()[acc]?.nick ?? acc;
  const base = defaultSide(data.strategy, data.choices?.comum);
  const floors = data.floors ?? {};
  const team = data.team ?? [];
  const own = Object.keys(floors).length;
  // sem bloco ligado, no andar de chefe vale a escolha que a conta já tinha
  const picks = data.choices?.chefe ?? ["cura"];
  const chief = picks.length ? `padrão: ${picks.map(optionLabel).join(", ").toLowerCase()}` : "o jogo decide";

  return (
    <>
      <div className="card space-y-3 p-3 sm:p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-sm font-semibold">Fazer a Torre Diária sozinho</p>
            <p className="text-xs text-mute">
              {data.busy ? "Na Torre agora." : data.tower ? "Ligada." : "Desligada: o bot não escolhe nada."} <span className="tnum">{data.tokens} Boss Token</span>.
            </p>
          </div>
          <Switch label={`Torre de ${nick}`} on={data.tower} onChange={(tower) => save({ tower })} />
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Labeled label="Horário de entrada na Torre">
            <input
              type="time"
              className="field tnum w-full"
              value={`${String(data.hour).padStart(2, "0")}:${String(data.minute).padStart(2, "0")}`}
              onChange={(e) => {
                const [hour, minute] = e.target.value.split(":").map(Number);
                if (e.target.value) save({ hour, minute });
              }}
            />
          </Labeled>
          <Labeled label="Atraso aleatório (até 20 min)">
            <NumberField className="w-full" min={0} value={data.jitter} label="Atraso aleatório em minutos" onChange={(jitter) => save({ jitter: Math.min(20, Math.max(0, Math.round(jitter))) })} />
          </Labeled>
        </div>
        <p className="text-xs text-mute">O bot entra a partir desta hora, somando o atraso (0 entra exatamente no horário). O dia da Torre vira às 18:00.</p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Labeled label="Andar máximo (o jogo só oferece estes alvos)">
            <select className="field w-full" value={data.target} onChange={(e) => save({ target: Number(e.target.value) })}>
              {TOWER_TARGETS.map((t) => (
                <option key={t} value={t}>
                  Andar {t} ({towerCost(t)} token)
                </option>
              ))}
            </select>
          </Labeled>
          <div className="flex min-w-0 flex-col gap-1.5 text-xs text-mute">
            Estratégia da conta
            <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Estratégia da Torre">
              {SIDES.map((s) => (
                <button key={s.id} type="button" role="radio" aria-checked={base === s.id} data-active={base === s.id} className="btn" onClick={() => save({ strategy: s.id })}>
                  <s.icon className="size-4" aria-hidden /> {s.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {children}

      <div className="card p-3 sm:p-4">
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-base font-extrabold">Andar a andar</h2>
          {own > 0 && (
            <button type="button" className="btn" onClick={() => save({ floors: {} })}>
              <RotateCcw className="size-4" aria-hidden /> Voltar os {own} andares marcados para a estratégia
            </button>
          )}
        </div>
        <p className="mb-3 text-xs text-mute">A escolha vale ao limpar o andar, quando o jogo abre a vantagem. Nos andares comuns o jogo só oferece Ataque (+10% de dano) ou Defesa (−10% de dano recebido); curar, reviver e skill nova são dos andares de chefe (10, 20, 30…). Se o registro disser que não reconheci a Defesa, escolha-a uma vez pela janela do jogo e eu aprendo.</p>
        <div className="max-h-[65vh] space-y-3 overflow-y-auto pr-1">
          {floorGroups(data.target).map((g) => (
            <section key={g.boss} className="space-y-1.5" aria-label={`Andares ${g.boss - 9} a ${g.boss}`}>
              {g.floors.map((n) => (
                <div key={n} role="radiogroup" aria-label={`Andar ${n}`} className="grid grid-cols-[5.5rem_1fr_1fr] items-center gap-2">
                  <span className="tnum text-sm text-mute">
                    Andar {n}
                    {floors[String(n)] && <span className="ml-1 text-poke-gold" title="Escolha própria deste andar">•</span>}
                  </span>
                  {SIDES.map((s) => (
                    <SideButton key={s.id} side={s} floor={n} on={sideOf(n, floors, base) === s.id} onPick={() => save({ floors: setFloor(floors, n, s.id, base), strategy: base })} />
                  ))}
                </div>
              ))}
              <div className="grid grid-cols-[5.5rem_1fr] items-start gap-2">
                <span className="tnum pt-2.5 text-sm font-bold">Andar {g.boss}</span>
                <BossSection floor={g.boss} fallback={chief} acc={acc} team={team} block={data.bossBlocks?.[String(g.boss)] ?? NEW_BLOCK} onChange={(b) => save({ bossBlocks: { [String(g.boss)]: b } })} />
              </div>
            </section>
          ))}
        </div>
      </div>

      <BossTargets accounts={[acc]} nickOf={() => nick} />

      <div className="card flex items-start justify-between gap-3 p-3">
        <div className="min-w-0">
          <p className="text-sm font-medium">Escolher o Pokémon pelo tipo do andar</p>
          <p className="text-xs text-mute">Põe em campo o Pokémon da equipe sem fraqueza contra os inimigos, quando o jogo informa os tipos. Ao fim, devolve o líder de antes.</p>
        </div>
        <Switch label="Escolher o Pokémon pelo tipo do andar" on={!!data.smart} onChange={(smart) => save({ smart })} />
      </div>

      {data.log.length > 0 && (
        <details className="card p-3">
          <summary className="cursor-pointer text-sm font-medium">Registro da Torre</summary>
          <ul className="mt-2 space-y-1 text-xs text-mute">
            {[...data.log].reverse().map((l, i) => (
              <li key={`${l.ts}:${i}`}>
                <span className="tnum">{new Date(l.ts).toLocaleTimeString("pt-BR")}</span> {l.text}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}
