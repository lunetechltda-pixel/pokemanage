import { useSyncExternalStore } from "react";

/**
 * Relógio único de 1 s para tudo que só precisa redesenhar uma contagem (cronômetros, "há X s", tempo na fila).
 * Antes, cada cartão e cada tela tinha o seu próprio temporizador. Aqui há um só, que existe enquanto alguém
 * assina e a janela está visível: com ela oculta (minimizada, na bandeja) não há o que redesenhar, então pára
 * (independe do modo economia). Ao voltar, avisa na hora.
 */
const listeners = new Set<() => void>();
let timer: ReturnType<typeof setInterval> | null = null;
let tick = 0;

const notify = () => listeners.forEach((l) => l());

function start() {
  if (timer !== null || listeners.size === 0 || document.hidden) return;
  timer = setInterval(() => {
    tick++;
    notify();
  }, 1000);
}

function stop() {
  if (timer === null) return;
  clearInterval(timer);
  timer = null;
}

if (typeof document !== "undefined") {
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stop();
    else if (listeners.size > 0) {
      tick++; // voltou: atualiza os relógios já, sem esperar o próximo segundo
      notify();
      start();
    }
  });
}

export function subscribeClock(listener: () => void): () => void {
  listeners.add(listener);
  start();
  return () => {
    listeners.delete(listener);
    if (listeners.size === 0) stop();
  };
}

export const clockTick = () => tick;

const noSubscribe = () => () => {};

/** Re-renderiza o componente a cada segundo enquanto `active` e a janela estão visíveis. Devolve o contador de batidas. */
export function useClockTick(active = true): number {
  return useSyncExternalStore(active ? subscribeClock : noSubscribe, clockTick);
}
