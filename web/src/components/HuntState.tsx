/**
 * A faixa de aviso do cartão. Ela tem sempre a mesma altura e mostra o que mais importa agora:
 * pausa por desistência, Prey ativa, Pokémon Foco caído, conta no Centro, perfil "Nenhum" ou a hunt normal.
 */
import { Castle, Crosshair, Fish, PauseCircle, Shield, Star, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Fit } from "@/components/Fit";
import { bonusText, preyApi } from "@/lib/prey";
import { useClockTick } from "@/lib/clock";
import { serverNow } from "@/lib/telemetry";
import type { AccountSnapshot } from "@/lib/types";

function Countdown({ until }: { until: number }) {
  useClockTick();
  const s = Math.max(0, Math.ceil((until - serverNow()) / 1000));
  const p = (n: number) => String(n).padStart(2, "0");
  return <b className="tnum">{`${p(Math.floor(s / 60))}:${p(s % 60)}`}</b>;
}

const TONE = {
  plain: "border-line bg-tile text-mute",
  warn: "border-poke-yellow/60 bg-poke-yellow/10 text-poke-yellow",
  danger: "border-poke-red/70 bg-poke-red/10 text-poke-red",
  prey: "border-[#e8883a] bg-[#e8883a] text-void",
  tower: "border-teal-mid bg-teal-deep text-fg",
  topcatch: "border-poke-gold/70 bg-poke-gold/15 text-poke-gold",
};

/** As estrelas da Prey como ícones repetidos (nunca "4⭐" nem número solto). */
export function Stars({ n, className = "size-3.5" }: { n: number | null | undefined; className?: string }) {
  const count = Math.max(0, Math.min(5, Math.round(n ?? 0)));
  if (!count) return null;
  return (
    <span className="inline-flex items-center align-middle" role="img" aria-label={`${count} ${count === 1 ? "estrela" : "estrelas"}`}>
      {Array.from({ length: count }, (_, i) => (
        <Star key={i} className={`${className} fill-current`} aria-hidden />
      ))}
    </span>
  );
}

/** Há algo a avisar além da hunt normal (pausa, Prey, Foco caído, perfil Nenhum, Centro)? Sem isso a hunt só aparece embaixo. */
export function huntStateIsSpecial(acc: AccountSnapshot): boolean {
  const focus = acc.focus;
  return !!(acc.tower?.busy || acc.topCatch?.active || acc.topCatch?.conflict || acc.huntPauseUntil || acc.prey || (focus && (focus.state !== "idle" || (focus.inTeam && focus.hp <= 0))) || acc.huntOff || (acc.inCenter && acc.status === "online"));
}

export function HuntState({ acc, huntName, inline = false, noPreyAction = false }: { acc: AccountSnapshot; huntName: string; inline?: boolean; /** O botão de cancelar a Prey já está ao lado do selo do Top Catch. */ noPreyAction?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const act = async (action: () => Promise<unknown>, fail: string) => {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : fail);
    } finally {
      setBusy(false);
    }
  };

  let tone: keyof typeof TONE = "plain";
  let icon: React.ReactNode = <Crosshair className="size-4 shrink-0" aria-hidden />;
  let title: React.ReactNode = <>Hunt do perfil: <b className="text-fg">{huntName}</b></>;
  let detail: React.ReactNode = null;
  let action: React.ReactNode = null;
  const focus = acc.focus;
  const button = (label: string, run: () => Promise<unknown>, fail: string) => (
    <button type="button" className={`btn shrink-0 ${inline ? "!h-6 !px-2 !py-0 !text-[11px]" : "!px-2.5 !py-1"}`} disabled={busy} onClick={() => void act(run, fail)}>
      {label}
    </button>
  );

  if (acc.tower?.busy) {
    // Dentro da Torre nada mais mexe na conta: sem Prey, sem trocar de hunt. Ícone grande para ninguém ignorar.
    tone = "tower";
    icon = <Castle className="size-6 shrink-0 text-poke-gold" strokeWidth={2.2} aria-hidden />;
    title = (
      <>
        <b className="font-extrabold">Pokémon na Torre</b>
        {acc.tower.floor ? <span className="tnum"> · andar {acc.tower.floor}/{acc.tower.target}</span> : null}
      </>
    );
    detail = "Prey e troca de hunt travadas até a Torre acabar.";
  } else if (acc.huntPauseUntil) {
    tone = "warn";
    icon = <PauseCircle className="size-4 shrink-0" aria-hidden />;
    title = acc.huntPauseKind === "centro"
      ? <>{inline ? "Centro" : "Pausa no Centro Pokémon"}: retoma em <Countdown until={acc.huntPauseUntil} /></>
      : <>{inline ? "Pausa" : "Pausa manual"}: retoma em <Countdown until={acc.huntPauseUntil} /></>;
    action = button("Retomar Agora", () => preyApi.resumeHunt(acc.id), "Não consegui retomar.");
  } else if (acc.prey) {
    tone = "prey";
    icon = <Crosshair className="size-5 shrink-0" aria-hidden />;
    title = (
      <>
        <b className="font-extrabold">Prey</b> <Stars n={acc.prey.stars} className="size-3" />
      </>
    );
    detail = `Caçando ${acc.prey.name} (Prioridade) · ${bonusText(acc.prey.bonus, acc.prey.value)}`;
    // o mesmo que CANCELAR na aba Prey: desarma a agenda, senão ela religa a caça em seguida
    if (!noPreyAction) action = button("Voltar ao normal", () => preyApi.cancel(acc.id), "Não consegui sair da Prey.");
  } else if (acc.topCatch?.active) {
    const t = acc.topCatch;
    tone = "topcatch";
    icon = <Fish className="size-5 shrink-0" aria-hidden />;
    title = (
      <>
        <b className="font-extrabold">Top Catch</b> · {t.species ?? "espécie da vez"}
      </>
    );
    detail = `Caçando ${t.species ?? "a espécie da vez"} (Prioridade) · ${t.got}${t.caps ? `/${t.caps}` : ""} capturas${t.leftMin != null ? ` · restam ${t.leftMin} min` : ""}`;
  } else if (acc.topCatch?.conflict) {
    tone = "warn";
    icon = <TriangleAlert className="size-4 shrink-0" aria-hidden />;
    title = <b>Conflito de horário: Torre e Top Catch</b>;
    detail = acc.topCatch.conflict;
  } else if (focus && (focus.state !== "idle" || (focus.inTeam && focus.hp <= 0))) {
    tone = "danger";
    icon = <Shield className="size-4 shrink-0" aria-hidden />;
    title = <b>Pokémon Foco {focus.inTeam && focus.hp <= 0 ? "caído" : "em proteção"}: {focus.name}</b>;
    detail = { idle: "", waiting: "esperando o Revive", going: "voltando ao Center", healing: "curando" }[focus.state];
  } else if (acc.huntOff) {
    title = <>Perfil de Hunt: <b className="text-fg">Nenhum</b></>;
    detail = "A conta não caça nem compra consumíveis.";
  } else if (acc.inCenter && acc.status === "online") {
    tone = "warn";
    icon = <TriangleAlert className="size-4 shrink-0" aria-hidden />;
    title = <b>No Centro Pokémon</b>;
    detail = "Volta sozinha para a hunt depois de curar.";
  }

  // Uma linha só: o aviso (e o erro de um clique) cabe na mesma altura em todo cartão da linha.
  // A linha mostra só o título, para a letra não encolher; o detalhe fica na dica. Exceção: o Foco em perigo.
  if (inline) {
    const extra = error || (tone === "danger" ? detail : null);
    return (
      <div role="status" className={`flex h-8 min-w-0 items-center gap-2 overflow-hidden rounded-xl border px-2.5 text-xs ${TONE[tone]}`} onPointerDown={(e) => e.stopPropagation()}>
        {icon}
        <span className="min-w-0 flex-1 leading-tight" title={error || (typeof detail === "string" ? detail : undefined)}>
          <Fit>
            {title}
            {extra && <span className={error ? "text-poke-red" : "opacity-80"}> · {extra}</span>}
          </Fit>
        </span>
        {action}
      </div>
    );
  }
  return (
    <div role="status" className={`flex h-8 min-w-0 items-center gap-2 overflow-hidden rounded-xl border px-2.5 text-xs ${TONE[tone]}`} onPointerDown={(e) => e.stopPropagation()}>
      {icon}
      <span className="min-w-0 flex-1 leading-tight" title={error || undefined}>
        <Fit>{title}</Fit>
        {(detail || error) && <span className={`block truncate text-[11px] ${error ? "text-poke-red" : "opacity-80"}`}>{error || detail}</span>}
      </span>
      {action}
    </div>
  );
}
