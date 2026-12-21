/** A ponte que o app de Windows (Electron) oferece à tela. No navegador ou no app antigo, ela não existe. */
export interface DesktopUpdateState {
  status: "idle" | "checking" | "none" | "available" | "downloading" | "ready" | "error" | "unconfigured";
  /** Versão instalada. */
  current: string;
  /** Versão nova, quando há uma. */
  version?: string;
  percent?: number;
  message?: string;
}

export interface DesktopBridge {
  update: {
    state: () => Promise<DesktopUpdateState | null>;
    check: () => Promise<DesktopUpdateState | null>;
    install: () => Promise<DesktopUpdateState | null>;
    onChange: (listener: (state: DesktopUpdateState) => void) => () => void;
  };
  /** Zoom do navegador do app (a escala da interface). Apps antigos não têm. */
  zoom?: { set: (factor: number) => void };
  /** Ultra Economia: o app troca a janela por uma nova, leve (ou de volta com o painel). */
  eco?: { set: (on: boolean, hash: string) => Promise<boolean | null> };
}

export const desktopBridge = (): DesktopBridge | undefined => (window as unknown as { pokeidleDesktop?: DesktopBridge }).pokeidleDesktop;
