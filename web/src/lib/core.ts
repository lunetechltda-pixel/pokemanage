import { call } from "./admin";

export interface CoreState {
  version: string;
  supported: boolean;
  /** Pacotes .zip esperando em atualizacoes/. */
  pending: string[];
  /** O código do bot mudou no disco desde que o app abriu. */
  restartNeeded: boolean;
  /** Identifica a interface compilada: muda quando ela é atualizada. */
  ui: string;
  /** A versão que está esperando para ser aplicada (null se não há nada). */
  newVersion?: string | null;
}
export interface CoreResult {
  applied: string[];
  version: string;
  restarting: boolean;
  message: string;
}

export const coreApi = {
  get: () => call<CoreState>("GET", "/api/core"),
  update: () => call<CoreResult>("POST", "/api/core/update", undefined, 0), // aplica o pacote e reinicia: pode demorar
};
