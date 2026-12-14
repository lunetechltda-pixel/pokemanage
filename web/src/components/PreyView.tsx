/** Aba Prey: as cartelas do dia lado a lado, como na janela do jogo, e a caça com prioridade sobre o perfil. */
import { ChevronDown, Crosshair, Dices, Lock, Shield, Sparkles, Star, Swords, Target } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { AccountBar } from "@/components/AccountBar";
import { PokemonSprite } from "@/components/Sprites";
import { Notice, errorText } from "@/components/form";
import { ConfirmDialog } from "@/components/ui";
import { useClockTick } from "@/lib/clock";
import { bonusText, preyApi, type PreyBonus, type PreyCard, type PreyCategory, type PreyData } from "@/lib/prey";
import { serverNow, useAccountIds } from "@/lib/telemetry";
import { everyWhileVisible } from "@/lib/visible";

const num = (n: number) => n.toLocaleString("pt-BR");
const REROLLS: { id: Exclude<PreyCategory, "tudo">; label: string }[] = [
  { id: "pokemon", label: "Trocar os Pokémon" },
  { id: "bonus", label: "Trocar o bônus" },
  { id: "estrelas", label: "Trocar as estrelas" },
];
const BONUS: Record<PreyBonus, { name: string; icon: typeof Swords; tone: string }> = {
  dano: { name: "Dano", icon: Swords, tone: "border-[#d98080] bg-[#d98080]/15 text-[#f0a3a3]" },
  defesa: { name: "Defesa", icon: Shield, tone: "border-[#7fa8e0] bg-[#7fa8e0]/15 text-[#a9c6f0]" },
  captura: { name: "Captura", icon: Target, tone: "border-[#8fdc8f] bg-[#8fdc8f]/15 text-[#a9e8a9]" },
  spawn: { name: "Spawn", icon: Sparkles, tone: "border-[#e0c46c] bg-[#e0c46c]/15 text-[#f0d98a]" },
};

interface Ask {
  title: string;
  message: string;
  label: string;
  run: () => void;
}

function Stars({ value }: { value: number }) {
  return (
    <span className="inline-flex gap-0.5" role="img" aria-label={`${value} de 5 estrelas`}>
      {[1, 2, 3, 4, 5].map((i) => (
        <Star key={i} className={`size-5 ${i <= value ? "fill-poke-yellow text-poke-yellow" : "text-line"}`} aria-hidden />
      ))}
    </span>
  );
}

/** Quanto falta para o jogo trocar as cartelas do dia. */
function TimeLeft({ until }: { until: number }) {
  useClockTick();
  const s = Math.max(0, Math.floor((until - serverNow()) / 1000));
  const p = (n: number) => String(n).padStart(2, "0");
  return <b className="tnum text-fg">{`${p(Math.floor(s / 3600))}:${p(Math.floor((s % 3600) / 60))}:${p(s % 60)}`}</b>;
}

function Card({ index, card, data, busy, onAsk, onRoll, onChoose, onHunt, onStop }: {
  index: number;
  card: PreyCard | null;
  data: PreyData;
  busy: boolean;
  onAsk: (a: Ask) => void;
  onRoll: (category: PreyCategory) => void;
  onChoose: (pk: number) => void;
  onHunt: (back: boolean) => void;
  onStop: () => void;
}) {
  const hunting = data.hunting.on && data.hunting.card === index;
  const [back, setBack] = useState(data.hunting.back);
  const [panel, setPanel] = useState<"list" | "roll" | null>(null);
  const title = `Cartela ${index + 1}`;
  const shell = "card flex min-h-[34rem] min-w-0 flex-col items-center gap-3 p-4 text-center";
  if (index >= data.unlocked)
    return (
      <section className={`${shell} justify-center text-mute`}>
        <Lock className="size-10" aria-hidden />
        <p>{title} bloqueada. Libere-a dentro do jogo para usá-la aqui.</p>
      </section>
    );
  if (!card?.bonus)
    return (
      <section className={`${shell} justify-center`}>
        <h2 className="text-lg font-semibold">{title}</h2>
        <Dices className="size-12 text-poke-gold" aria-hidden />
        <p className="max-w-xs text-sm text-mute">Ainda não rolada hoje. A primeira rolagem é de graça e sorteia o bônus, as estrelas e a lista de Pokémon.</p>
        <button type="button" className="btn-primary" disabled={busy} onClick={() => onRoll("tudo")}>
          Rolar de graça
        </button>
      </section>
    );
  const bonus = BONUS[card.bonus];
  const BonusIcon = bonus.icon;
  const chosen = card.options.find((o) => o.id === card.pk) ?? null;
  const open = panel ?? (card.pk == null ? "list" : null);
  return (
    <section className={`${shell} ${hunting ? "!border-2 !border-poke-gold" : ""}`}>
      <header className="flex h-7 w-full items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{title}</h2>
        {hunting ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-poke-gold px-3 py-1 text-xs font-bold text-void">
            <Crosshair className="size-3.5" aria-hidden /> Caçando agora
          </span>
        ) : (
          <span className="text-xs text-mute">Troca em <TimeLeft until={data.resetsAt} /></span>
        )}
      </header>

      <div className="flex size-32 items-center justify-center rounded-2xl border border-line bg-void">
        {card.pk != null ? <PokemonSprite species={card.pk} size={112} /> : <Crosshair className="size-12 text-line" aria-hidden />}
      </div>
      <div className="h-11 w-full">
        <b className="block truncate text-xl leading-6">{card.name ?? "Escolha um Pokémon"}</b>
        <span className={`block truncate text-xs ${chosen?.hunt && !chosen.hunt.allowed ? "text-poke-yellow" : "text-mute"}`}>
          {card.hunt ? `${card.hunt.name}, nível ${card.hunt.level}` : card.pk != null ? "Sem hunt nesta conta" : "A escolha vale para hoje"}
        </span>
      </div>
      <div className={`flex w-full items-center justify-center gap-2 rounded-xl border-2 px-3 py-2 ${bonus.tone}`}>
        <BonusIcon className="size-5 shrink-0" aria-hidden />
        <span className="truncate text-base font-bold">{bonus.name}: {bonusText(card.bonus, card.value)}</span>
      </div>
      <Stars value={card.stars ?? 0} />
      {hunting && <span className="-mt-1 text-xs text-mute">Troca em <TimeLeft until={data.resetsAt} /></span>}

      <div className="mt-auto w-full space-y-2">
        {hunting ? (
          <button type="button" className="btn h-11 w-full" disabled={busy} onClick={onStop}>
            Parar e voltar à estratégia normal
          </button>
        ) : (
          <button type="button" className="btn-primary h-11 w-full" disabled={busy || !card.hunt?.allowed} onClick={() => onHunt(back)}>
            <Crosshair className="size-4" aria-hidden /> Caçar Prey (Prioridade Máxima)
          </button>
        )}
        {!hunting && card.pk != null && !card.hunt?.allowed && <p className="text-xs text-poke-yellow">{card.hunt ? `A hunt pede nível ${card.hunt.level}.` : "Nenhuma hunt desta conta tem esse Pokémon."}</p>}
        <div className="grid grid-cols-2 gap-2">
          <button type="button" className="btn" aria-expanded={open === "list"} data-active={open === "list"} onClick={() => setPanel(open === "list" ? null : "list")}>
            Selecionar Pokémon <ChevronDown className="size-4" aria-hidden />
          </button>
          <button type="button" className="btn" aria-expanded={open === "roll"} data-active={open === "roll"} onClick={() => setPanel(open === "roll" ? null : "roll")}>
            <Dices className="size-4" aria-hidden /> Roletar (Reroll)
          </button>
        </div>
      </div>

      {open === "list" && (
        <ul className="grid w-full grid-cols-3 gap-1.5">
          {card.options.map((o) => {
            const on = card.pk === o.id;
            return (
              <li key={o.id} className="min-w-0">
                <button
                  type="button"
                  aria-pressed={on}
                  title={o.hunt ? `${o.name}: ${o.hunt.name}, nível ${o.hunt.level}` : `${o.name}: sem hunt nesta conta`}
                  disabled={busy || card.pk != null}
                  onClick={() => onAsk({ title: `Escolher ${o.name}?`, message: "A escolha vale para esta cartela hoje. Para mudar depois, só trocando os Pokémon (custa ouro).", label: "Escolher", run: () => onChoose(o.id) })}
                  className={`flex w-full flex-col items-center gap-1 rounded-xl border px-1 py-2 transition-colors ${on ? "border-poke-gold bg-poke-gold/15" : "border-line bg-tile enabled:hover:border-edge"} ${card.pk != null && !on ? "opacity-45" : ""}`}
                >
                  <PokemonSprite species={o.id} size={52} />
                  <b className="w-full truncate text-xs">{o.name}</b>
                  <span className={`w-full truncate text-[11px] ${o.hunt?.allowed ? "text-mute" : "text-poke-yellow"}`}>{o.hunt ? `Nv. ${o.hunt.level}` : "sem hunt"}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {open === "roll" && (
        <div className="grid w-full gap-1.5">
          {REROLLS.map((r) => {
            const cost = card.rollCost[r.id];
            return (
              <button
                key={r.id}
                type="button"
                className="btn w-full justify-between"
                disabled={busy || data.gold < cost}
                title={data.gold < cost ? "Ouro insuficiente" : undefined}
                onClick={() => onAsk({ title: `${r.label}?`, message: `Custa ${num(cost)} de ouro (a conta tem ${num(data.gold)}). ${r.id === "pokemon" ? "A lista muda e o Pokémon escolhido é perdido." : ""}`, label: `Pagar ${num(cost)}`, run: () => onRoll(r.id) })}
              >
                {r.label} <span className="tnum text-poke-yellow">{num(cost)}</span>
              </button>
            );
          })}
        </div>
      )}
      {!hunting && (
        <label className="flex items-start gap-2 text-left text-xs text-mute">
          <input type="checkbox" className="mt-0.5 size-4 shrink-0 accent-[#2EEBC8]" checked={back} onChange={(e) => setBack(e.target.checked)} />
          Ao concluir ou trocar a Prey, voltar automaticamente para o Perfil de Estratégia padrão
        </label>
      )}
    </section>
  );
}

export function PreyView() {
  const ids = useAccountIds();
  const [picked, setPicked] = useState("");
  const acc = ids.includes(picked) ? picked : (ids[0] ?? "");
  const [state, setState] = useState<{ acc: string; data: PreyData } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    if (!acc) return;
    preyApi.view(acc).then(
      (r) => {
        setState({ acc, data: r.prey });
        setError("");
      },
      (e) => setError(errorText(e, "Não consegui ler a Prey.")),
    );
  }, [acc]);
  useEffect(() => {
    setMsg(null);
    setError("");
    load();
    return everyWhileVisible(load, 5000);
  }, [load]);

  const run = async (action: () => Promise<{ prey: PreyData }>, done: string) => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await action();
      setState({ acc, data: r.prey });
      setMsg({ ok: true, text: done });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
      load();
    } finally {
      setBusy(false);
      setAsk(null);
    }
  };

  if (!acc) return <p className="card p-10 text-center text-mute">Aguardando as contas… Para adicionar uma, abra Configurações.</p>;
  const data = state?.acc === acc ? state.data : null;
  return (
    <div className="space-y-3">
      <AccountBar value={acc} onChange={setPicked} label="Conta da Prey" />
      <div className="card flex flex-wrap items-center justify-between gap-2 p-3 text-sm text-mute">
        <span>Enquanto a conta caça a Prey, ela tem prioridade sobre o Perfil de Hunt e o modo automático. O painel só gasta ouro quando você confirma uma troca.</span>
        {data && (
          <span>
            Prey de {data.day.split("-").reverse().join("/")}. Ouro: <b className="tnum text-fg">{num(data.gold)}</b>
          </span>
        )}
      </div>
      {data?.holding && <p role="status" className="card border-poke-yellow/50 p-3 text-sm text-poke-yellow">{data.holding}</p>}
      {msg && <Notice msg={msg} />}
      {!data ? (
        <p className="card p-10 text-center text-mute">{error || "Carregando a Prey…"}</p>
      ) : (
        <div className="grid grid-cols-1 items-stretch gap-3 md:grid-cols-2">
          {data.cards.map((card, i) => (
            <Card
              key={`${acc}:${i}`}
              index={i}
              card={card}
              data={data}
              busy={busy}
              onAsk={setAsk}
              onRoll={(category) => void run(() => preyApi.roll(acc, i, category), "Cartela atualizada.")}
              onChoose={(pk) => void run(() => preyApi.choose(acc, i, pk), "Pokémon escolhido.")}
              onHunt={(back) => void run(() => preyApi.hunt(acc, i, back), "Caça à Prey ligada. A conta troca de hunt assim que o combate permitir.")}
              onStop={() => void run(() => preyApi.stop(acc), "Caça à Prey desligada.")}
            />
          ))}
        </div>
      )}
      <ConfirmDialog open={!!ask} title={ask?.title ?? ""} message={ask?.message ?? ""} confirmLabel={ask?.label} danger={false} busy={busy} onCancel={() => !busy && setAsk(null)} onConfirm={() => ask?.run()} />
    </div>
  );
}
