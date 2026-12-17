import { useSyncExternalStore } from "react";

/**
 * Há uma atualização esperando? Três lugares sabem (a Release do GitHub, o app de Windows e os pacotes da pasta);
 * cada um avisa aqui, e a barra de abas e a seção de Atualizações mostram o mesmo aviso, sem precisar clicar para descobrir.
 */
export type UpdateSource = "release" | "desktop" | "folder";

const found = new Map<UpdateSource, string>();
const listeners = new Set<() => void>();
let current: string | null = null;

/** A versão pendente de uma das fontes (a do app de Windows primeiro: é a que instala); null quando nenhuma tem. */
export function pickPending(map: ReadonlyMap<UpdateSource, string>): string | null {
  return map.get("desktop") ?? map.get("release") ?? map.get("folder") ?? null;
}

/** `version` null = esta fonte não tem nada pendente. */
export function setPendingUpdate(source: UpdateSource, version: string | null) {
  if (version) found.set(source, version);
  else found.delete(source);
  const next = pickPending(found);
  if (next === current) return;
  current = next;
  listeners.forEach((l) => l());
}

/** A versão que espera para ser instalada, ou null. */
export const usePendingUpdate = (): string | null =>
  useSyncExternalStore(
    (l) => (listeners.add(l), () => void listeners.delete(l)),
    () => current,
  );
