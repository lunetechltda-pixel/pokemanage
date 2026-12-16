/**
 * Escala da interface: 100% é o padrão; 50% deixa tudo bem compacto, com mais coisa na mesma tela.
 * No app de Windows o zoom é o do próprio navegador (nada fica fora do lugar). Fora dele (modo de teste) vale o
 * `zoom` do CSS no <html>. Abaixo de 100% o texto ganha um pouco de corpo e os espaços encolhem (modo "denso").
 */
import { useSyncExternalStore } from "react";
import { desktopBridge } from "@/lib/desktop";

export const UI_SCALES = [100, 90, 80, 75, 67, 50] as const;
export type UiScale = (typeof UI_SCALES)[number];

const KEY = "pim.uiScale";

/** Valor guardado → uma das escalas válidas; qualquer outra coisa volta a 100. */
export function parseScale(raw: unknown): UiScale {
  const n = typeof raw === "string" ? Number(raw) : typeof raw === "number" ? raw : NaN;
  return (UI_SCALES as readonly number[]).includes(n) ? (n as UiScale) : 100;
}

/** O tanto que o texto (em rem) cresce para continuar legível quando a escala diminui. */
export function denseRem(scale: number): number {
  if (scale >= 100) return 1;
  return Math.round((1 + (100 - scale) * 0.008) * 100) / 100;     // 90 → 1.08 · 75 → 1.2 · 50 → 1.4
}

export const isDense = (scale: number) => scale <= 80;

/** Largura de projeto da Automação: abaixo dela o conjunto encolhe junto, em vez de esticar e trocar de lugar. */
export const DESIGN_W = 1100;
const MIN_FIT = 0.6;       // não encolhe além disso: abaixo fica pequeno demais para clicar
const MIN_FIT_W = 640;     // em tela de celular vale o layout de celular

/** Quanto encolher para a largura física `width` (em px, a 100%) caber na largura de projeto. 1 = não mexe. */
export function fitFactor(width: number): number {
  if (!(width > 0) || width >= DESIGN_W || width < MIN_FIT_W) return 1;
  return Math.max(MIN_FIT, Math.round((width / DESIGN_W) * 100) / 100);
}

function stored(): UiScale {
  try {
    return parseScale(localStorage.getItem(KEY));
  } catch {
    return 100;
  }
}

let current: UiScale = stored();
const subs = new Set<() => void>();
let fit = false;          // Automação aberta: a largura de projeto vale
let applied = 1;          // o zoom que o app tem agora (para achar a largura física da janela)

/** Liga ou desliga o "encolher junto" (a Automação liga ao abrir e desliga ao sair). */
export function setAutoFit(on: boolean) {
  if (fit === on) return;
  fit = on;
  // Largura de projeto fixa: a moldura não estica com a janela (ver `html[data-fit]` no index.css).
  document.documentElement.toggleAttribute("data-fit", on);
  applyScale();
}

if (typeof window !== "undefined") {
  let timer = 0;
  window.addEventListener("resize", () => {
    if (!fit) return;
    window.clearTimeout(timer);
    timer = window.setTimeout(() => applyScale(), 120);
  });
}

/** Põe a escala na tela. Chamada uma vez ao abrir, a cada troca e quando a janela muda de tamanho na Automação. */
export function applyScale(scale: number = current) {
  const root = document.documentElement;
  const bridge = desktopBridge();
  let factor = scale / 100;
  if (bridge?.zoom && fit) factor = Math.round(factor * fitFactor(window.innerWidth * applied) * 100) / 100;
  if (bridge?.zoom) {
    if (factor !== applied) bridge.zoom.set(factor);
    applied = factor;
    root.style.zoom = "";
    root.removeAttribute("data-zoom-css");
    root.style.removeProperty("--ui-zoom");
  } else if (scale === 100) {
    applied = 1;
    root.style.zoom = "";
    root.removeAttribute("data-zoom-css");
    root.style.removeProperty("--ui-zoom");
  } else {
    root.style.zoom = String(factor);
    root.setAttribute("data-zoom-css", "");
    root.style.setProperty("--ui-zoom", String(factor));
  }
  if (isDense(scale)) root.setAttribute("data-ui", "dense");
  else root.removeAttribute("data-ui");
  root.style.setProperty("--dense-rem", String(denseRem(scale)));
}

export function setScale(scale: number) {
  current = parseScale(scale);
  try {
    localStorage.setItem(KEY, String(current));
  } catch {
    /* sem armazenamento: vale só até fechar */
  }
  applyScale(current);
  subs.forEach((f) => f());
}

export const useUiScale = (): UiScale =>
  useSyncExternalStore(
    (f) => {
      subs.add(f);
      return () => subs.delete(f);
    },
    () => current,
  );
