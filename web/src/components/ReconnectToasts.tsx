import { AnimatePresence, motion } from "framer-motion";
import { Loader2, X } from "lucide-react";
import { useState } from "react";
import { useClockTick } from "@/lib/clock";
import { serverNow, useAccountsMap } from "@/lib/telemetry";

/**
 * Aviso discreto na lateral: a conta perdeu a conexão e o bot já está refazendo a sessão sozinho.
 * Fica 30 s (o servidor marca o fim); dá para fechar antes.
 */
export function ReconnectToasts() {
  const accounts = useAccountsMap();
  const [closed, setClosed] = useState<Set<string>>(new Set());
  // O relógio só bate enquanto há algum aviso de reconexão para contar; sem avisos, o contêiner não re-renderiza.
  useClockTick(Object.values(accounts).some((a) => a.reconnect));

  const now = serverNow();
  const items = Object.values(accounts).flatMap((a) => {
    const r = a.reconnect;
    const key = r ? `${a.id}:${r.since}` : "";
    return r && now < r.until && !closed.has(key) ? [{ key, nick: a.nick, ...r }] : [];
  });

  return (
    <div role="status" aria-live="polite" className="pointer-events-none fixed bottom-20 left-3 z-50 flex w-[min(22rem,calc(100vw-1.5rem))] flex-col gap-2 sm:bottom-4 sm:left-4">
      <AnimatePresence initial={false}>
        {items.map((t) => (
          <motion.div
            key={t.key}
            layout
            initial={{ opacity: 0, x: -24 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: -24 }}
            transition={{ duration: 0.25 }}
            className="pointer-events-auto relative overflow-hidden rounded-2xl border border-line bg-surface/95 px-3.5 py-3 pr-9 shadow-lg backdrop-blur"
          >
            <div className="flex items-start gap-2.5">
              <Loader2 className="mt-0.5 size-4 shrink-0 animate-spin text-poke-yellow" aria-hidden />
              <p className="text-sm leading-snug text-fg">{t.text}</p>
            </div>
            <button type="button" className="icon-btn absolute right-1 top-1 !size-7" aria-label="Fechar aviso" onClick={() => setClosed((s) => new Set(s).add(t.key))}>
              <X className="size-3.5" aria-hidden />
            </button>
            <span
              aria-hidden
              className="absolute inset-x-0 bottom-0 h-0.5 origin-left bg-poke-yellow/70"
              style={{ transform: `scaleX(${Math.max(0, Math.min(1, (t.until - now) / (t.until - t.since)))})`, transition: "transform 1s linear" }}
            />
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}
