/** Aba Prey: uma cartela por slot, o botão de lançar logo abaixo, como na janela do jogo (Pokémon, Bônus e Estrelas lado a
 *  lado), cada bloco com o seu "Atualizar". Tocar no nome da cartela escolhe os mapas onde caçar. */
import { Castle, ChevronUp, Crosshair, Dices, Lock, RefreshCw, Shield, Sparkles, Star, Swords, Target } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccountBar, AccountPanel } from "@/components/AccountBar";
import { Popover } from "@/components/Popover";
import { PreySchedule } from "@/components/PreySchedule";
import { PokemonSprite } from "@/components/Sprites";
import { Notice, errorText } from "@/components/form";
import { ConfirmDialog } from "@/components/ui";
import { useClockTick } from "@/lib/clock";
import { preyApi, type PreyBonus, type PreyCard, type PreyCategory, type PreyData } from "@/lib/prey";
import { bonusSquares, cartelaBadge, dayLeft, regionText, rerollChoices, slotStatus, type SlotTone } from "@/lib/preyView";
import { serverNow, useAccountIds, useAccountsMap } from "@/lib/telemetry";
import { everyWhileVisible } from "@/lib/visible";

const num = (n: number) => n.toLocaleString("pt-BR");
const BONUS: Record<PreyBonus, { icon: typeof Swords; tone: string }> = {
  dano: { icon: Swords, tone: "border-[#d98080] bg-[#d98080]/15 text-[#f0a3a3]" },
  defesa: { icon: Shield, tone: "border-[#7fa8e0] bg-[#7fa8e0]/15 text-[#a9c6f0]" },
  captura: { icon: Target, tone: "border-[#8fdc8f] bg-[#8fdc8f]/15 text-[#a9e8a9]" },
  spawn: { icon: Sparkles, tone: "border-[#e0c46c] bg-[#e0c46c]/15 text-[#f0d98a]" },
};
/** Todos os quadrados da cartela têm o mesmo tamanho, para os três blocos terminarem na mesma linha. */
const SQUARE = "aspect-square w-full";

interface Ask {
  title: string;
  message: string;
  label: string;
  run: () => void;
}

/** Quanto falta para o jogo trocar as cartelas do dia. */
function TimeLeft({ until }: { until: number }) {
  useClockTick();
  const s = Math.max(0, Math.floor((until - serverNow()) / 1000));
  const p = (n: number) => String(n).padStart(2, "0");
  return <b className="tnum text-fg">{`${p(Math.floor(s / 3600))}:${p(Math.floor((s % 3600) / 60))}:${p(s % 60)}`}</b>;
}

const TONE: Record<SlotTone, string> = {
  ready: "bg-poke-green/15 text-poke-green",
  hunting: "bg-poke-gold text-void",
  wait: "bg-tile text-mute",
  blocked: "bg-poke-yellow/15 text-poke-yellow",
};

/** Um dos três blocos da cartela: o título, os quadrados e, logo abaixo, o botão de atualizar só dele. */
function Block({ title, children, action }: { title: string; children: React.ReactNode; action: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5" role="group" aria-label={title}>
      <h3 className="text-center text-xs font-bold tracking-wide text-mute">{title}</h3>
      {children}
      {action}
    </div>
  );
}

/** O nome da cartela e os mapas dela viram um botão: abre para cima a lista de mapas, para marcar pelo menos 2 ou todos. */
function MapPicker({ title, card, maps, onPick }: { title: string; card: PreyCard | null; maps: { id: string; label: string }[]; onPick: (areas: string[]) => void }) {
  const anchor = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [marked, setMarked] = useState<string[]>([]);
  const [room, setRoom] = useState(240);
  const chosen = card?.areas ?? [];
  const toggle = () => {
    // a lista encolhe para o menu caber acima do botão
    const top = anchor.current?.getBoundingClientRect().top ?? 0;
    setRoom(Math.min(260, Math.max(110, top - 140)));
    setMarked(chosen);
    setOpen(!open);
  };
  const close = useCallback(() => setOpen(false), []);
  const count = (id: string) => (card?.options ?? []).filter((o) => o.areas?.includes(id)).length;
  const labels = maps.filter((m) => chosen.includes(m.id)).map((m) => m.label);
  const all = marked.length === maps.length;
  return (
    <>
      <button ref={anchor} type="button" aria-haspopup="dialog" aria-expanded={open} title="Escolher os mapas da Prey" onClick={toggle} className="min-w-0 rounded-xl border border-line bg-tile px-3 py-1.5 text-left transition-colors hover:border-edge">
        <span className="flex items-center gap-1.5">
          <span className="text-lg font-semibold leading-6">{title}</span>
          <ChevronUp className="size-4 shrink-0 text-mute" aria-hidden />
        </span>
        <span className="block truncate text-xs text-mute">
          {regionText(card?.regions)}
          {labels.length > 0 && <b className="text-poke-gold"> · caçar em {labels.length > 3 ? `${labels.length} mapas` : labels.join(", ")}</b>}
        </span>
      </button>
      {open && (
        <Popover anchor={anchor} label={`Mapas da ${title}`} up onClose={close}>
          <div className="w-64 space-y-2 p-1">
            <label className="flex items-center gap-2 rounded-lg border border-line bg-tile px-2.5 py-1.5 text-sm font-semibold">
              <input type="checkbox" className="size-4 accent-[#e8883a]" checked={all} onChange={(e) => setMarked(e.target.checked ? maps.map((m) => m.id) : [])} />
              Marcar todas
            </label>
            <ul className="m-0 list-none space-y-1 overflow-y-auto p-0" style={{ maxHeight: room }}>
              {maps.map((m) => (
                <li key={m.id}>
                  <label className={`flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-sm ${marked.includes(m.id) ? "border-poke-gold bg-poke-gold/15" : "border-line bg-tile"}`}>
                    <input type="checkbox" className="size-4 accent-[#e8883a]" checked={marked.includes(m.id)} onChange={(e) => setMarked((l) => (e.target.checked ? [...l, m.id] : l.filter((x) => x !== m.id)))} />
                    <span className="min-w-0 flex-1">{m.label}</span>
                    {card && card.options.length > 0 && <span className="tnum text-xs text-mute">{count(m.id)} Pokémon</span>}
                  </label>
                </li>
              ))}
            </ul>
            <p className="text-xs text-mute">{marked.length === 1 ? "Marque pelo menos 2 mapas." : marked.length === 0 ? "Nenhum marcado: valem todos." : `${marked.length} mapas marcados.`}</p>
            <button
              type="button"
              className="btn-primary w-full"
              disabled={marked.length === 1}
              onClick={() => {
                onPick(all ? [] : maps.filter((m) => marked.includes(m.id)).map((m) => m.id));
                setOpen(false);
              }}
            >
              Usar estes mapas
            </button>
          </div>
        </Popover>
      )}
    </>
  );
}

/** Uma cartela: o cabeçalho (número e mapas, situação) e os três blocos com os seus botões. */
function Cartela({ index, card, data, busy, onAsk, onRoll, onChoose, onUse, onAreas }: {
  index: number;
  card: PreyCard | null;
  data: PreyData;
  busy: boolean;
  onAsk: (a: Ask) => void;
  onRoll: (category: PreyCategory) => void;
  onChoose: (pk: number) => void;
  /** Marca esta cartela como a que a Prey caça. */
  onUse: () => void;
  onAreas: (areas: string[]) => void;
}) {
  useClockTick();
  const hunting = data.hunting.on && data.hunting.card === index;
  const title = `Cartela ${index + 1}`;
  const status = slotStatus(card, data, index);
  const left = dayLeft(data.resetsAt, serverNow());

  if (index >= data.unlocked)
    return (
      <section className="flex min-w-0 flex-col gap-2" aria-label={title}>
        <div className="card flex min-h-80 flex-col items-center justify-center gap-3 p-4 text-center text-mute">
          <Lock className="size-10" aria-hidden />
          <p>{title} bloqueada. Libere-a dentro do jogo para usá-la aqui.</p>
        </div>
      </section>
    );

  const rolled = !!card?.bonus;
  const choices = card && rolled ? rerollChoices(card, data.gold) : [];
  const reroll = (id: "pokemon" | "bonus" | "estrelas", label: string) => {
    const r = choices.find((c) => c.id === id);
    if (!r) return null;
    return (
      <button
        type="button"
        className="btn h-11 w-full flex-col justify-center gap-0 !px-2 text-xs leading-4"
        disabled={busy || !r.affordable}
        title={r.affordable ? `Custa ${num(r.cost)} de ouro` : "Ouro insuficiente"}
        onClick={() => onAsk({ title: `${label} na ${title}?`, message: `Custa ${num(r.cost)} de ouro (a conta tem ${num(data.gold)}). Só esta cartela muda. ${id === "pokemon" ? "A lista muda e o Pokémon escolhido é perdido." : ""}`, label: `Pagar ${num(r.cost)}`, run: () => onRoll(id) })}
      >
        <span className="inline-flex items-center gap-1">
          <RefreshCw className="size-3.5 shrink-0" aria-hidden />
          Atualizar
        </span>
        <span className="tnum text-poke-yellow">{num(r.cost)}</span>
      </button>
    );
  };
  const free = !rolled && (
    <button type="button" className="btn-primary h-11 w-full text-xs" disabled={busy} onClick={() => onRoll("tudo")}>
      <Dices className="size-4" aria-hidden /> Rolar de graça
    </button>
  );
  const stars = card?.stars ?? 0;

  return (
    <section className="flex min-w-0 flex-col gap-2" aria-label={title}>
      <div className={`card p-3 ${hunting ? "!border-2 !border-poke-gold" : ""}`}>
        <header className="flex items-start justify-between gap-2">
          <MapPicker title={title} card={card} maps={data.maps ?? []} onPick={onAreas} />
          <div className="flex shrink-0 flex-col items-end gap-0.5">
            <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold ${TONE[status.tone]}`}>
              {hunting && <Crosshair className="size-3.5" aria-hidden />}
              {cartelaBadge(card, data, index)}
            </span>
            <span className="text-[11px] text-mute">{status.label}</span>
          </div>
        </header>

        <div className="mt-3 grid grid-cols-3 gap-2.5">
          <Block title="POKÉMON" action={free || reroll("pokemon", "Trocar os Pokémon")}>
            <ul className="grid grid-cols-3 gap-1">
              {Array.from({ length: 9 }, (_, k) => card?.options[k] ?? null).map((o, k) => {
                if (!o) return <li key={`vazio-${k}`} className={`${SQUARE} rounded-xl border border-dashed border-line/60`} aria-hidden />;
                const on = card?.pk === o.id;
                const outside = !!card?.areas?.length && !o.areas?.some((a) => card.areas!.includes(a));
                return (
                  <li key={o.id} className="min-w-0">
                    <button
                      type="button"
                      aria-pressed={on}
                      title={o.hunt ? `${o.name}: ${o.hunt.name}, nível ${o.hunt.level}${outside ? " (não aparece nos mapas escolhidos)" : ""}` : `${o.name}: sem hunt nesta conta`}
                      disabled={busy || card?.pk != null}
                      onClick={() => onAsk({ title: `Escolher ${o.name}?`, message: "A escolha vale para esta cartela hoje. Para mudar depois, só trocando os Pokémon (custa ouro).", label: "Escolher", run: () => onChoose(o.id) })}
                      className={`flex ${SQUARE} flex-col items-center justify-center gap-0.5 rounded-xl border px-0.5 transition-colors ${on ? "border-poke-gold bg-poke-gold/15" : "border-line bg-tile enabled:hover:border-edge"} ${(card?.pk != null && !on) || outside ? "opacity-45" : ""}`}
                    >
                      <PokemonSprite species={o.id} size={40} />
                      <span className={`w-full truncate text-center text-[11px] ${o.hunt?.allowed ? "text-mute" : "text-poke-yellow"}`}>{o.hunt ? `Nv ${o.hunt.level}` : "sem hunt"}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </Block>

          <Block title="BÔNUS" action={rolled ? reroll("bonus", "Trocar o bônus") : null}>
            <ul className="grid flex-1 grid-cols-2 grid-rows-2 gap-1">
              {bonusSquares(data.bonusTable, card?.stars ?? null, card?.bonus ?? null).map((b) => {
                const Icon = BONUS[b.id].icon;
                return (
                  <li
                    key={b.id}
                    aria-current={b.selected || undefined}
                    className={`flex min-h-14 min-w-0 flex-col items-center justify-center gap-0.5 rounded-xl border-2 px-0.5 text-center ${b.selected ? BONUS[b.id].tone : "border-line bg-tile text-mute opacity-70"}`}
                  >
                    <Icon className="size-4 shrink-0" aria-hidden />
                    <span className="line-clamp-2 w-full break-words text-[10px] leading-3">{b.name}</span>
                    <b className="tnum w-full truncate text-xs leading-4">{b.value}</b>
                  </li>
                );
              })}
            </ul>
          </Block>

          <Block title="ESTRELAS" action={rolled ? reroll("estrelas", "Trocar as estrelas") : null}>
            <ul className="grid flex-1 grid-rows-5 gap-1">
              {[1, 2, 3, 4, 5].map((n) => {
                const on = n === stars;
                return (
                  <li
                    key={n}
                    aria-current={on || undefined}
                    className={`flex min-h-9 items-center justify-center gap-0.5 rounded-xl border px-2 ${on ? "border-poke-yellow bg-poke-yellow/15" : "border-line bg-tile opacity-70"}`}
                    aria-label={`${n} ${n === 1 ? "estrela" : "estrelas"}${on ? ", sorteada" : ""}`}
                  >
                    {Array.from({ length: n }, (_, i) => (
                      <Star key={i} className={`size-3.5 ${on ? "fill-poke-yellow text-poke-yellow" : "text-mute"}`} aria-hidden />
                    ))}
                  </li>
                );
              })}
            </ul>
          </Block>
        </div>

        {rolled && (
          <div className="mt-3 space-y-1">
            <div role="progressbar" aria-label={`Tempo restante da ${title}`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(left * 100)} className="h-2 w-full overflow-hidden rounded-full bg-void">
              <div className={`h-full rounded-full ${hunting ? "bg-poke-gold" : "bg-edge"}`} style={{ width: `${left * 100}%` }} />
            </div>
            <p className="text-xs text-mute">Troca em <TimeLeft until={data.resetsAt} /></p>
          </div>
        )}
      </div>

      {card?.pk != null && (
        <>
          {data.unlocked > 1 && (
            <label className="flex items-center justify-center gap-2 text-sm">
              <input type="radio" className="size-4 accent-[#e8883a]" checked={(data.hunting.on ? data.hunting.card : data.schedule.card) === index} disabled={busy || !card.hunt?.allowed} onChange={onUse} />
              Caçar esta cartela
            </label>
          )}
          {!card.hunt?.allowed && <p className="text-center text-xs text-poke-yellow">{card.hunt ? `A hunt pede nível ${card.hunt.level}.` : "Nenhuma hunt desta conta tem esse Pokémon."}</p>}
          {!!card.areas?.length && card.hunt && !card.areas.includes(card.hunt.area ?? "") && <p className="text-center text-xs text-poke-yellow">{card.name} não aparece nos mapas escolhidos: vale a hunt {card.hunt.name}.</p>}
        </>
      )}
    </section>
  );
}

export function PreyView() {
  const ids = useAccountIds();
  const accounts = useAccountsMap();
  const [picked, setPicked] = useState("");
  const acc = ids.includes(picked) ? picked : (ids[0] ?? "");
  const inTower = !!accounts[acc]?.tower?.busy;
  const [state, setState] = useState<{ acc: string; data: PreyData } | null>(null);
  const [busyCards, setBusyCards] = useState<number[]>([]);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [ask, setAsk] = useState<Ask | null>(null);
  const [ballSlot, setBallSlot] = useState<HTMLDivElement | null>(null);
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

  // O jogo pode levar até 12 s para responder: só a cartela do pedido espera, e a janela de confirmação já fecha.
  const run = async (card: number, action: () => Promise<{ prey: PreyData }>, done: string) => {
    setBusyCards((l) => (l.includes(card) ? l : [...l, card]));
    setMsg(null);
    setAsk(null);
    try {
      const r = await action();
      setState({ acc, data: r.prey });
      setMsg({ ok: true, text: done });
    } catch (e) {
      setMsg({ ok: false, text: errorText(e) });
      load();
    } finally {
      setBusyCards((l) => l.filter((c) => c !== card));
    }
  };

  if (!acc) return <p className="card p-10 text-center text-mute">Aguardando as contas… Para adicionar uma, abra Configurações.</p>;
  const data = state?.acc === acc ? state.data : null;
  return (
    <div>
      <AccountBar value={acc} onChange={setPicked} label="Conta da Prey" className="acc-tabs-top" />
      <AccountPanel account={acc}>
      <div className="card flex flex-wrap items-center justify-between gap-2 p-3 text-sm text-mute">
        <span>Enquanto a conta caça a Prey, ela tem prioridade sobre o Perfil de Hunt e o modo automático. O painel só gasta ouro quando você confirma uma troca.</span>
        {data && (
          <span>
            Prey de {data.day.split("-").reverse().join("/")}. Ouro: <b className="tnum text-fg">{num(data.gold)}</b>
          </span>
        )}
      </div>
      {inTower && (
        <div role="status" className="card flex items-center gap-3 !border-teal-mid bg-teal-deep p-3 text-fg">
          <Castle className="size-10 shrink-0 text-poke-gold" strokeWidth={2} aria-hidden />
          <div>
            <p className="text-base font-extrabold">Pokémon na Torre</p>
            <p className="text-sm opacity-90">A Prey fica travada enquanto a conta está na Torre. Volta a liberar quando ela acabar.</p>
          </div>
        </div>
      )}
      {data?.holding && <p role="status" className="card border-poke-yellow/50 p-3 text-sm text-poke-yellow">{data.holding}</p>}
      {msg && <Notice msg={msg} />}
      {!data ? (
        <p className="card p-10 text-center text-mute">{error || "Carregando a Prey…"}</p>
      ) : (
        <fieldset disabled={inTower} className={`m-0 grid min-w-0 grid-cols-1 items-start gap-3 border-0 p-0 xl:grid-cols-2 ${inTower ? "opacity-50" : ""}`}>
          {data.cards.map((card, i) => (
            <Cartela
              key={`${acc}:${i}`}
              index={i}
              card={card}
              data={data}
              busy={busyCards.includes(i)}
              onAsk={setAsk}
              onRoll={(category) => void run(i, () => preyApi.roll(acc, i, category), "Cartela atualizada.")}
              onChoose={(pk) => void run(i, () => preyApi.choose(acc, i, pk), "Pokémon escolhido.")}
              onAreas={(areas) => void run(i, () => preyApi.setAreas(acc, i, areas), "Mapas salvos.")}
              onUse={() =>
                void run(
                  i,
                  async () => {
                    const s = data.schedule;
                    const r = await preyApi.saveSchedule(acc, { windows: s.windows, noTopCatch: s.noTopCatch, noTower: s.noTower, card: i });
                    return data.hunting.on ? preyApi.hunt(acc, i, s.back !== false) : r;
                  },
                  "Cartela marcada.",
                )
              }
            />
          ))}
        </fieldset>
      )}
      <div ref={setBallSlot} />
      {data && <PreySchedule key={acc} acc={acc} data={data} inTower={inTower} ballSlot={ballSlot} onData={(d) => setState({ acc, data: d })} />}
      <ConfirmDialog open={!!ask} title={ask?.title ?? ""} message={ask?.message ?? ""} confirmLabel={ask?.label} danger={false} onCancel={() => setAsk(null)} onConfirm={() => ask?.run()} />
      </AccountPanel>
    </div>
  );
}
