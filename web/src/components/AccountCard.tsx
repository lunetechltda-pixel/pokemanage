import { motion, useDragControls, type PanInfo } from "framer-motion";
import { Clock, Compass, Crosshair, Crown, MapPin, Maximize2, Minimize2, Network, Swords, Ticket, TriangleAlert } from "lucide-react";
import { BrowserButton } from "@/components/BrowserButton";
import { Rate } from "@/components/Rate";
import { DropGrid } from "@/components/SessionDrops";
import { ActivityBadges } from "@/components/ActivityBadges";
import { CardColorButton } from "@/components/CardColorButton";
import { LineBreakButton } from "@/components/LineBreakButton";
import { CompactCounters } from "@/components/CompactCounters";
import { CaptureBadge } from "@/components/CaptureBadge";
import { Fit } from "@/components/Fit";
import { HuntState, huntStateIsSpecial } from "@/components/HuntState";
import { LeadPicker } from "@/components/LeadPicker";
import { setCardCompact, useCardColor, useCardCompact } from "@/lib/cardPrefs";
import { cardTint, secondaryColor } from "@/lib/color";
import { RATE_UNITS, useRateUnit } from "@/lib/rateUnit";
import { memo, useEffect, useRef, useState } from "react";
import { PokemonSprite, ShinyMark } from "@/components/Sprites";
import { AccountSelectors } from "@/components/AccountSelectors";
import { StatusDot, StatusPill } from "@/components/StatusPill";
import { TowerLine, autoHuntText } from "@/components/TowerLine";
import { XpMedallion, XpRace, XpSpark, XpVersus } from "@/components/XpMeters";
import { AnimatedNumber, Coin, GoldPerHourIcon } from "@/components/ui";
import { serverNow, useAccount } from "@/lib/telemetry";
import type { RouteStatus } from "@/lib/route";
import type { AccountSnapshot } from "@/lib/types";
import { type CardStyle, useCardStyle } from "@/lib/cardStyle";
import { dragState } from "@/lib/useCardOrder";
import { fmtDuration, fmtShort } from "@/lib/utils";
import type { MapInfo } from "@/lib/types";
import { useClockTick } from "@/lib/clock";

export type CardMode = "resumo" | "sessao";

const EASE = [0.22, 1, 0.36, 1] as const;

/** Cronômetro HH:MM:SS desde o início da sessão (relógio do servidor). */
/** Por qual proxy a conta está saindo agora; em dourado cheio quando é o reserva (o principal falhou). */
/** `stacked`: embaixo do nome (cartão compacto), sem passar por cima das taxas ao lado. */
function ProxyBadge({ acc, stacked = false }: { acc: AccountSnapshot; stacked?: boolean }) {
  const name = acc.proxyName || acc.proxy;
  return (
    <span
      className={`${stacked ? "max-w-full" : "ml-1.5 max-w-32 shrink-0"} inline-flex items-center gap-1 rounded-full border px-1.5 py-0.5 align-middle font-sans text-[10px] font-semibold leading-none ${acc.proxyBackup ? "border-poke-gold bg-poke-gold/20 text-poke-gold" : "border-edge/60 text-mute"}`}
      title={acc.proxyBackup ? `O proxy principal falhou: a conta está no reserva (${name})` : `Sessão isolada: esta conta sai pelo proxy ${name}`}
    >
      <Network className="size-3 shrink-0" aria-hidden />
      <span className="truncate">{name}</span>
      {/* No cartão compacto o dourado já marca o reserva; a palavra esconderia o nome do proxy. */}
      {acc.proxyBackup && <span className={stacked ? "sr-only" : ""}>(reserva)</span>}
    </span>
  );
}

function SessionClock({ startedAt }: { startedAt: number | null | undefined }) {
  useClockTick();
  if (!startedAt) return <span>—</span>;
  const s = Math.max(0, Math.floor((serverNow() - startedAt) / 1000));
  const p = (n: number) => String(n).padStart(2, "0");
  return (
    <span className="tnum">
      {p(Math.floor(s / 3600))}:{p(Math.floor((s % 3600) / 60))}:{p(s % 60)}
    </span>
  );
}

/** "Próxima troca: Nv. 160 · Tyranitar (faltam 18)"; em vermelho se a rota espera por um bloqueio. Some com a rota desligada. */
function RouteLine({ route }: { route?: RouteStatus | null }) {
  if (!route || !route.enabled) return null;
  if (route.blocked)
    return (
      <p className="mt-1.5 truncate text-xs font-bold text-poke-red" title={route.blocked}>
        Rota parada: {route.blocked}
      </p>
    );
  if (!route.next) return null;
  const { level, slug, remaining } = route.next;
  return (
    <p className="mt-1.5 truncate text-xs text-mute">
      Próxima troca: Nv. {level} · <b className="font-semibold text-fg">{prettySlug(slug)}</b>
      {remaining !== null && ` (faltam ${remaining})`}
    </p>
  );
}

const prettySlug = (s?: string | null) =>
  s ? s.replace(/[_-]+/g, " ").replace(/(^|\s)[a-z]/g, (c) => c.toUpperCase()) : "—";

/** Quadrado da aba Sessão: ícone, rótulo e número, com borda e respiro próprios. */
function Counter({ icon, label, children }: { icon: React.ReactNode; label: string; children: React.ReactNode }) {
  return (
    <div title={label} className="flex min-w-0 items-center gap-2.5 rounded-xl border border-line bg-tile px-2.5 py-1.5">
      <span aria-hidden className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-[#e6edec]/[0.08] text-poke-gold">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[10px] leading-tight text-mute">{label}</span>
        <span className="tnum mt-0.5 block h-5 text-base font-semibold leading-5"><Fit>{children}</Fit></span>
      </span>
    </div>
  );
}

/** Etiqueta arredondada para o estado da conta. */
function Pill({ icon, title, warn = false, children }: { icon?: React.ReactNode; title?: string; warn?: boolean; children: React.ReactNode }) {
  return (
    <span title={title} className={`inline-flex min-w-0 max-w-full items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs leading-none ${warn ? "border-poke-yellow/50 bg-poke-yellow/10 text-poke-yellow" : "border-line bg-tile text-mute"}`}>
      {icon}
      <span className="truncate">{children}</span>
    </span>
  );
}

/** Uma linha de altura fixa: o que não couber rola para o lado, sem empurrar o resto do cartão. */
function Strip({ children }: { children?: React.ReactNode }) {
  return <div className="flex h-5 min-w-0 items-center gap-2 overflow-x-auto overflow-y-hidden whitespace-nowrap [scrollbar-width:none] [&>*]:!mt-0 [&>*]:shrink-0 [&>div]:flex-nowrap">{children}</div>;
}

const n = (v: number) => v.toLocaleString("pt-BR");

/** O que a automação está fazendo nesta conta agora. */
function StatusPills({ acc }: { acc: AccountSnapshot }) {
  const { bestiary, pokedex, activities } = acc;
  if (!bestiary && !pokedex && !activities?.boss && !activities?.pass) return null;
  return (
    <>
      {bestiary && (
        <Pill title="Modo Bestiário">
          Bestiário: {bestiary.target ? <><b className="text-fg">{bestiary.target}</b> <span className="tnum text-fg">{n(bestiary.kills)}{bestiary.goal ? ` / ${n(bestiary.goal)}` : ""}</span></> : "nada a caçar agora"}
        </Pill>
      )}
      {bestiary && <Pill>faltam <span className="tnum text-fg">{bestiary.missing}</span> espécies</Pill>}
      {pokedex && (
        <Pill title="Completar Pokédex">
          Pokédex: {pokedex.target ? <b className="text-fg">{pokedex.target}</b> : "nada a caçar agora"}, faltam <span className="tnum text-fg">{pokedex.missing}</span>
        </Pill>
      )}
      {activities?.boss && (
        <Pill icon={<Swords className="size-3.5" aria-hidden />} title="Lutas de boss feitas hoje">
          Boss <span className="tnum text-fg">{activities.boss.done}/{activities.boss.perDay}</span>
        </Pill>
      )}
      {activities?.pass && <Pill icon={<Ticket className="size-3.5" aria-hidden />} title="O bot resgata o Passe de Batalha sozinho">Passe automático</Pill>}
    </>
  );
}

/** Faixa compacta: foto com o XP, o nome (com o proxy) e as duas taxas embaixo dele, e o que caiu de valioso na sessão.
 *  O nome tem a largura toda ao lado da foto: as taxas não ficam mais na mesma linha, onde esmagavam o nome. */
function CompactBody({ acc }: { acc: AccountSnapshot }) {
  const unit = RATE_UNITS[useRateUnit()];
  const measuring = acc.status === "online" && acc.ratesReady === false;
  return (
    <div className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-2.5 gap-y-1 sm:gap-x-3">
      <div className="row-span-2">
        <LeadPicker acc={acc} small />
      </div>
      <div className="flex min-w-0 items-center gap-1.5 self-end">
        <h3 className="min-w-0 truncate text-sm font-semibold leading-tight sm:text-base" title={acc.nick}>{acc.nick}</h3>
        {acc.proxy && (
          <div className="min-w-0 max-w-[45%] shrink-0">
            <ProxyBadge acc={acc} stacked />
          </div>
        )}
      </div>
      <dl className="grid min-w-0 grid-cols-2 items-baseline gap-x-2 self-start">
        <div className="min-w-0">
          <dt className="sr-only">XP {unit.words}</dt>
          <dd className="tnum text-sm font-semibold leading-tight text-poke-green sm:text-base">
            <Fit>
              <Rate perHour={acc.xpPerHour} measuring={measuring} />
              <span className="ml-1 text-[11px] font-normal text-mute">XP{unit.suffix}</span>
            </Fit>
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="sr-only">Ouro {unit.words}</dt>
          <dd className="tnum text-sm font-medium leading-tight text-fg">
            <Fit>
              <Rate perHour={acc.goldPerHour} measuring={measuring} />
              <span className="ml-1 text-[11px] font-normal text-mute">ouro{unit.suffix}</span>
            </Fit>
          </dd>
        </div>
      </dl>
      <div className="col-span-2">
        <CompactCounters acc={acc} />
      </div>
    </div>
  );
}

/** Mapa onde a conta caça. Em Outland mostra o nível dela e o multiplicador de itens raros (como no jogo). */
function MapChip({ map }: { map?: MapInfo | null }) {
  if (!map) return null;
  const o = map.outland;
  return (
    <span
      className={`inline-flex max-w-full min-w-0 items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] font-bold leading-none ${o ? "border-[#2c5e5a] bg-[#1c2b2a] text-poke-gold" : "border-line bg-void text-fg"}`}
      title={o ? `${map.label}: itens raros ×${o.mult}` : `Mapa: ${map.label}`}
    >
      <MapPin className="size-3 shrink-0" aria-hidden />
      <span className="truncate">{map.label}</span>
      {o && <span className="tnum font-semibold opacity-80">×{String(o.mult).replace(".", ",")}</span>}
    </span>
  );
}

/** Quadrado do Resumo: rótulo (com ícone, se houver) em cima e o valor embaixo, com borda e respiro próprios. */
function Box({ label, icon, big = false, children }: { label: string; icon?: React.ReactNode; big?: boolean; children: React.ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl border border-line bg-tile px-3 py-2">
      <div className="flex items-center gap-1.5 text-[11px] leading-tight text-mute">
        {icon && <span className="flex size-3.5 shrink-0 items-center justify-center" aria-hidden>{icon}</span>}
        <span className="truncate">{label}</span>
      </div>
      <div className={`tnum mt-1 h-6 font-medium leading-6 ${big ? "text-xl" : "text-base"}`}><Fit>{children}</Fit></div>
    </div>
  );
}

function ResumoBody({ id, variant }: { id: string; variant: CardStyle }) {
  const acc = useAccount(id);
  const unit = RATE_UNITS[useRateUnit()];
  if (!acc) return null;
  const measuring = acc.status === "online" && acc.ratesReady === false;
  const xpLabel = `XP ${unit.words}`;
  const goldLabel = `Ouro ${unit.words}`;
  const pk = acc.pokemon;
  const trainer = { level: acc.level, bar: acc.xp, perHour: acc.xpPerHour };
  const mon = { level: pk?.level, bar: pk?.xp, name: pk?.name, fallbackPerHour: acc.xpPerHour };

  const xpHour = (
    <span className="text-poke-green">
      <Rate perHour={acc.xpPerHour} measuring={measuring} />
    </span>
  );
  const goldHour = <Rate perHour={acc.goldPerHour} measuring={measuring} />;
  // Os quadrados do Resumo, todos do mesmo tamanho, em duas colunas. A Pokébola segue Automação > Captura e avisos.
  const xpBox = <Box big label={xpLabel}>{xpHour}</Box>;
  const goldHourBox = <Box big label={goldLabel} icon={<GoldPerHourIcon />}>{goldHour}</Box>;
  const goldBox = <Box label="Gold" icon={<Coin kind="gold" />}><AnimatedNumber value={acc.gold} /></Box>;
  const gemsBox = <Box label="Gemas" icon={<Coin kind="gem" />}><AnimatedNumber value={acc.gems} /></Box>;
  const captureBox = <CaptureBadge acc={acc} wide />;
  const totalBox = <Box label="Pokémons">{acc.captured ? fmtShort(acc.captured.total) : "—"}</Box>;
  const xpRow = (
    <div className="mb-3 flex items-baseline justify-between gap-2 text-sm">
      <span className="text-mute">{xpLabel}</span>
      <span className="tnum min-w-0 flex-1 text-lg font-medium"><Fit align="right">{xpHour}</Fit></span>
    </div>
  );

  // ---------------------------------------------------------------- Padrão: seis quadrados
  if (variant === "padrao") {
    return (
      <div className="grid grid-cols-2 gap-2.5">
        {xpBox}
        {goldHourBox}
        {goldBox}
        {gemsBox}
        {captureBox}
        {totalBox}
      </div>
    );
  }

  // ---------------------------------------------------------------- Medalhão
  if (variant === "medalhao") {
    return (
      <div className="space-y-2.5">
        <div className="tile px-3 py-3">
          {xpRow}
          <XpMedallion trainer={trainer} mon={mon} sprite={<PokemonSprite looktype={pk?.looktype} size={64} />} />
        </div>
        <div className="grid grid-cols-2 gap-2.5">
          {goldHourBox}
          {captureBox}
          {goldBox}
          {gemsBox}
        </div>
      </div>
    );
  }

  // ---------------------------------------------------------------- Versus
  if (variant === "versus") {
    return (
      <div className="space-y-2.5">
        <div className="tile px-2.5 py-3">
          <XpVersus trainer={trainer} mon={mon}>
            <div className="flex flex-col items-center gap-2.5 text-center">
              <div className="flex size-14 items-center justify-center rounded-full border border-line bg-surface">
                <span className="origin-center scale-[.8]"><PokemonSprite looktype={pk?.looktype} size={52} /></span>
              </div>
              <div>
                <div className="text-[11px] leading-none text-mute">{xpLabel}</div>
                <div className="tnum mt-1.5 h-8 w-28 text-2xl font-medium leading-none"><Fit>{xpHour}</Fit></div>
              </div>
              <div className="w-full max-w-[200px]"><XpSpark id={id} /></div>
            </div>
          </XpVersus>
        </div>
        <div className="grid grid-cols-2 gap-2.5">
          {goldHourBox}
          {captureBox}
          {goldBox}
          {gemsBox}
        </div>
      </div>
    );
  }

  // ---------------------------------------------------------------- Corrida: duas pistas e o que elas rendem
  return (
    <div className="space-y-2.5">
      <XpRace
        trainer={trainer}
        mon={mon}
        trainerRunner={<Crown className="size-5 text-poke-gold" aria-hidden />}
        monRunner={<span className="origin-center scale-[.55]"><PokemonSprite looktype={pk?.looktype} size={52} /></span>}
      />
      <div className="grid grid-cols-2 gap-2.5">
        {xpBox}
        {goldHourBox}
        {goldBox}
        {gemsBox}
        {captureBox}
        {totalBox}
      </div>
    </div>
  );
}

function SessaoBody({ id }: { id: string }) {
  const acc = useAccount(id);
  if (!acc) return null;
  // Shinies não saem em Outland: lá o contador só aparece se a sessão já tiver algum.
  const sh = acc.session?.shinies;
  const outland = acc.session?.outland ?? null;
  const showShinies = !!sh && (outland !== true || sh.seen + sh.captured > 0);
  return (
    <div className="min-h-[14.5rem] space-y-2.5">
      {/* A altura de quatro contadores e quatro drops fica reservada: com ou sem Shinies, o cartão tem a mesma altura. */}
      <div className="grid grid-cols-2 gap-2.5">
        <Counter icon={<Clock className="size-4" />} label="Tempo da sessão">
          <SessionClock startedAt={acc.session?.startedAt} />
        </Counter>
        <Counter icon={<Crosshair className="size-4" />} label="Abates nesta hunt">
          {acc.hunt ? <AnimatedNumber value={acc.hunt.kills} /> : "—"}
        </Counter>
        {showShinies && sh && (
          <>
            <Counter icon={<span className="text-lg">✨</span>} label="Shinies vistos">
              <AnimatedNumber value={sh.seen} />
            </Counter>
            <Counter icon={<span className="text-lg">✨</span>} label="Shinies capturados">
              <AnimatedNumber value={sh.captured} />
            </Counter>
          </>
        )}
      </div>
      <DropGrid drops={acc.session?.drops ?? []} />
    </div>
  );
}

/** Arrastar para trocar de lugar: `canDrag` só no computador; `onDragOver` recebe o ponto do ponteiro. */
export interface CardDrag {
  canDrag: boolean;
  onDragOver: (id: string, point: { x: number; y: number }) => void;
}

const HOLD_MS = 380; // quanto tempo segurar o card no celular para "levantar" e poder arrastar
const HOLD_SLOP = 10; // se o dedo andar mais que isso antes, é rolagem e não segurar
const SCROLL_EDGE = 84; // faixa junto à borda da tela que rola a página durante o arrasto

function AccountCardImpl({ id, mode, index = 0, drag }: { id: string; mode: CardMode; index?: number; drag?: CardDrag }) {
  const acc = useAccount(id);
  const cardStyle = useCardStyle();
  const color = useCardColor(id);
  const compact = useCardCompact(id);
  const controls = useDragControls();
  const [lifted, setLifted] = useState(false);
  const liftedRef = useRef(false);
  const hold = useRef<{ timer: number; x: number; y: number } | null>(null);
  const ptr = useRef({ x: 0, y: 0 }); // posição do dedo na tela durante o arrasto
  // Celular/tablet (sem mouse): segurar o card levanta e libera o arrasto; o toque normal continua rolando a página.
  const touchMode = !!drag && !drag.canDrag;

  const clearHold = () => {
    if (hold.current) window.clearTimeout(hold.current.timer);
    hold.current = null;
  };
  const drop = () => {
    clearHold();
    if (liftedRef.current) {
      liftedRef.current = false;
      setLifted(false);
    }
  };
  const onPointerDown = (e: React.PointerEvent<HTMLElement>) => {
    if (!touchMode || e.pointerType !== "touch" || (e.target as HTMLElement).closest("a,button,input,select,textarea,[data-popover]")) return;
    const native = e.nativeEvent;
    clearHold();
    hold.current = {
      x: e.clientX,
      y: e.clientY,
      timer: window.setTimeout(() => {
        hold.current = null;
        liftedRef.current = true;
        ptr.current = { x: native.clientX, y: native.clientY };
        setLifted(true);
        navigator.vibrate?.(18);
        controls.start(native);
      }, HOLD_MS),
    };
  };
  const onPointerMove = (e: React.PointerEvent<HTMLElement>) => {
    const h = hold.current;
    if (h && Math.hypot(e.clientX - h.x, e.clientY - h.y) > HOLD_SLOP) clearHold(); // o dedo andou: é rolagem
  };

  // Com o card levantado, o toque não pode rolar a página (o cancelável só vale antes de a rolagem começar).
  useEffect(() => {
    if (!touchMode) return;
    const block = (e: TouchEvent) => {
      if (liftedRef.current && e.cancelable) e.preventDefault();
    };
    document.addEventListener("touchmove", block, { passive: false });
    return () => document.removeEventListener("touchmove", block);
  }, [touchMode]);

  // Arrastando perto da borda de cima/baixo, a página rola para dar para levar o card mais longe.
  useEffect(() => {
    if (!lifted || !drag) return;
    let raf = 0;
    const step = () => {
      const { x, y } = ptr.current;
      const area = document.getElementById("area-rolagem");
      const box = area?.getBoundingClientRect();
      const top = (box?.top ?? 0) + SCROLL_EDGE;
      const bottom = (box?.bottom ?? window.innerHeight) - SCROLL_EDGE;
      const dy = y < top ? -(top - y) / 5 : y > bottom ? (y - bottom) / 5 : 0;
      if (area && dy) {
        area.scrollBy(0, Math.max(-16, Math.min(16, dy)));
        drag.onDragOver(id, { x: x + window.scrollX, y: y + window.scrollY });
      }
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [lifted, drag, id]);

  if (!acc) return null;

  const pk = acc.pokemon;
  const hpPct = pk && pk.maxHp > 0 ? Math.min(100, (pk.hp / pk.maxHp) * 100) : 0;
  const hpColor = hpPct > 50 ? "#a3c99a" : hpPct > 20 ? "#76b5ae" : "#d98080";
  const huntName = acc.huntName ?? prettySlug(acc.hunt?.slug);
  const special = huntStateIsSpecial(acc);
  const auto = autoHuntText(acc.huntMode, acc.huntStatus);

  return (
    <motion.article
      layout="position"
      data-card-id={id}
      initial={{ opacity: 0, y: 18, scale: 0.98 }}
      animate={{ opacity: acc.status === "offline" ? 0.62 : 1, y: 0, scale: 1 }}
      transition={{
        duration: 0.5,
        ease: EASE,
        delay: Math.min(index, 6) * 0.07,
        // Troca de lugar: mola rápida, sem o atraso da entrada.
        layout: { type: "spring", stiffness: 420, damping: 36, delay: 0 },
      }}
      drag={!!drag}
      dragListener={!!drag?.canDrag}
      dragControls={controls}
      dragSnapToOrigin
      dragMomentum={false}
      dragElastic={0.14}
      whileDrag={{ scale: 1.03, zIndex: 40, boxShadow: "0 22px 44px -10px rgba(0,0,0,.75), 0 0 0 2px rgba(118,181,174,.55)" }}
      onDrag={(_: unknown, info: PanInfo) => {
        ptr.current = { x: info.point.x - window.scrollX, y: info.point.y - window.scrollY };
        drag?.onDragOver(id, info.point);
      }}
      onDragEnd={() => {
        dragState.endedAt = performance.now();
        drop();
      }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={drop}
      onPointerCancel={drop}
      onContextMenu={touchMode ? (e) => e.preventDefault() : undefined}
      style={color ? cardTint(color) : undefined}
      className={`card min-w-0 ${compact ? "p-2.5 sm:p-3" : "p-3.5"} ${drag?.canDrag ? "cursor-grab active:cursor-grabbing" : touchMode ? "select-none [-webkit-touch-callout:none]" : ""} ${lifted ? "ring-2 ring-poke-gold/70" : ""}`}
    >
      {compact ? (
        <div className="space-y-1.5">
        {/* O topo é o único lugar da atividade ativa (Prey, Torre, Top Catch ou um aviso). Altura fixa: com ou sem ela,
            os cartões da linha ficam iguais e nome comprido não empurra os botões. */}
        <div className="flex h-8 min-w-0 items-center">
          {special ? (
            <div className="min-w-0 flex-1"><HuntState acc={acc} huntName={huntName} inline /></div>
          ) : (
            <p className="flex min-w-0 items-center gap-1.5 px-1 text-xs text-mute" title="Hunt em execução">
              <Crosshair className="size-3.5 shrink-0 text-poke-gold" aria-hidden />
              <span className="sr-only">Hunt atual: </span>
              <b className="truncate font-semibold text-fg">{auto ? auto.text : huntName}</b>
            </p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <div className="min-w-0 flex-1">
            <CompactBody acc={acc} />
          </div>
          <div className="flex shrink-0 flex-col items-center gap-1">
            <StatusDot status={acc.status} />
            <button type="button" className="icon-btn" aria-label={`Expandir o cartão de ${acc.nick}`} title="Expandir" onClick={() => setCardCompact(id, false)}>
              <Maximize2 className="size-4" aria-hidden />
            </button>
            <CardColorButton id={id} nick={acc.nick} />
            <LineBreakButton id={id} nick={acc.nick} />
            <BrowserButton iconOnly accId={Number(String(acc.id).replace(/\D/g, ""))} nick={acc.nick} />
          </div>
        </div>
        </div>
      ) : (
      <div className="flex flex-col gap-3">
      <header className="space-y-2">
        {/* Nome e botões do cartão numa linha; abaixo, a foto com o nível e o mapa. */}
        <div className="flex items-center justify-between gap-2">
          <h3 className="min-w-0 truncate text-base font-medium leading-tight">
            {acc.nick}
            {acc.proxy && <ProxyBadge acc={acc} />}
            {acc.vip && (
              <span className="ml-2 rounded-full border border-edge/60 px-2 py-0.5 align-middle font-sans text-[10px] font-semibold leading-none text-poke-gold">VIP</span>
            )}
          </h3>
          <div className="flex shrink-0 items-center gap-1.5">
            <StatusPill status={acc.status} />
            <CardColorButton id={id} nick={acc.nick} />
            <LineBreakButton id={id} nick={acc.nick} />
            <button type="button" className="icon-btn" aria-label={`Minimizar o cartão de ${acc.nick}`} title="Minimizar" onClick={() => setCardCompact(id, true)}>
              <Minimize2 className="size-4" aria-hidden />
            </button>
          </div>
        </div>
        <div className="flex items-center gap-3">
          <LeadPicker acc={acc} dense ring={cardStyle === "padrao" && mode === "resumo" ? secondaryColor(color ?? "#76b5ae") : undefined} />
          <div className="min-w-0 flex-1 space-y-1.5">
            {/* Nos modelos com barras de XP os níveis já aparecem no bloco; no Padrão e na aba Sessão ficam aqui. */}
            <div className={`min-w-0 flex-col gap-0.5 ${mode === "sessao" || cardStyle === "padrao" ? "flex" : "hidden"}`}>
              <p className="flex items-center gap-1.5 text-sm font-extrabold leading-tight text-fg" title={`Nível da conta: ${fmtShort(acc.level)}`}>
                <Crown className="size-3.5 shrink-0 text-poke-gold" aria-hidden />
                <span className="sr-only">Conta: </span>
                <span className="tnum">Nv. {fmtShort(acc.level)}</span>
              </p>
              <p className="flex min-w-0 items-center gap-1.5 text-[13px] font-bold leading-tight text-fg" title={pk ? `Pokémon equipado: ${pk.name}${pk.level != null ? `, Nv. ${fmtShort(pk.level)}` : ""}` : "Pokémon equipado"}>
                <span className="truncate">{pk?.name ?? "—"}</span>
                {pk?.level != null && <span className="tnum shrink-0 font-extrabold text-poke-gold">Nv. {fmtShort(pk.level)}</span>}
                {pk?.shiny && <ShinyMark />}
              </p>
            </div>
            <div className="flex h-6 items-center justify-between gap-2 overflow-hidden">
              <MapChip map={acc.map} />
              <BrowserButton iconOnly accId={Number(String(acc.id).replace(/\D/g, ""))} nick={acc.nick} className="shrink-0" />
            </div>
          </div>
        </div>
        <div
          className="h-1 overflow-hidden rounded-full bg-black/50"
          title={pk ? `${fmtShort(pk.hp)} / ${fmtShort(pk.maxHp)} HP` : undefined}
        >
          <motion.div
            className="h-full rounded-full"
            animate={{ width: `${hpPct}%`, backgroundColor: hpColor }}
            transition={{ duration: 0.6, ease: EASE }}
          />
        </div>
      </header>

      {/* Faixa de altura fixa: aviso importante (Prey, pausa, Foco caído...) tem prioridade; senão, o que a automação faz. */}
      <div className="flex h-8 items-center">
        {special ? (
          <div className="min-w-0 flex-1"><HuntState acc={acc} huntName={huntName} inline noPreyAction={!!acc.topCatch} /></div>
        ) : (
          <div className="min-w-0 flex-1">
            <Strip>
              <TowerLine accId={acc.id} tower={acc.tower} huntMode={acc.huntMode} huntStatus={acc.huntStatus} />
              <RouteLine route={acc.route} />
              {acc.supplyAlert && <Pill warn title={acc.supplyAlert} icon={<TriangleAlert className="size-3.5" aria-hidden />}>{acc.supplyAlert}</Pill>}
              {acc.huntPending && <Pill>na fila: <span className="text-poke-gold">{acc.huntPending.name}</span></Pill>}
              <StatusPills acc={acc} />
            </Strip>
          </div>
        )}
      </div>

      <ActivityBadges acc={acc} />

      <div key={mode} className="screen-in">
        {mode === "resumo" ? (
          <div className="space-y-2.5">
            <ResumoBody id={id} variant={cardStyle} />
            <DropGrid drops={acc.session?.drops ?? []} />
          </div>
        ) : (
          <SessaoBody id={id} />
        )}
      </div>

      {/* Embaixo: os perfis e, logo abaixo deles, a hunt que está rodando. */}
      <div className="space-y-2.5 border-t border-line pt-3">
        <AccountSelectors accId={acc.id} dense />
        <p className="flex h-5 items-center gap-1.5 overflow-hidden whitespace-nowrap text-xs text-mute" title="Hunt em execução">
          {auto ? (
            <Compass className={`size-3.5 shrink-0 text-poke-gold ${auto.moving ? "animate-pulse" : ""}`} aria-hidden />
          ) : (
            <Crosshair className="size-3.5 shrink-0 text-poke-gold" aria-hidden />
          )}
          <span className="sr-only">{auto ? "Hunt automática: " : "Hunt atual: "}</span>
          <b className="truncate font-semibold text-fg" role={auto ? "status" : undefined}>{auto ? auto.text : huntName}</b>
          {acc.hunt && <span className="shrink-0">· {fmtDuration(acc.hunt.minutes)}</span>}
          {acc.hunt && acc.hunt.kills > 0 && <span className="tnum shrink-0">· {fmtShort(acc.hunt.kills)} abates</span>}
        </p>
      </div>
      </div>
      )}
    </motion.article>
  );
}

// Cada card assina só a própria conta; memo evita re-render do pai.
export const AccountCard = memo(AccountCardImpl);
