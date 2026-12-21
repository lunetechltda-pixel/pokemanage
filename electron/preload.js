// O que a tela pode pedir ao app: o estado da atualização (procurar e instalar) e a escala da interface.
"use strict";
const { contextBridge, ipcRenderer, webFrame } = require("electron");

contextBridge.exposeInMainWorld("pokeidleDesktop", {
  update: {
    state: () => ipcRenderer.invoke("update:state"),
    check: () => ipcRenderer.invoke("update:check"),
    install: () => ipcRenderer.invoke("update:install"),
    onChange: (listener) => {
      const handler = (_event, state) => listener(state);
      ipcRenderer.on("update:changed", handler);
      return () => ipcRenderer.removeListener("update:changed", handler);
    },
  },
  // Ultra Economia: o app troca a janela inteira (é o que solta a memória do painel).
  eco: {
    set: (on, hash) => ipcRenderer.invoke("eco:set", !!on, String(hash || "")),
  },
  // Escala da interface: o mesmo zoom do navegador (Ctrl e +/-), de 50% a 100%.
  zoom: {
    set: (factor) => {
      const f = Number(factor);
      if (f >= 0.5 && f <= 1) webFrame.setZoomFactor(f);
    },
  },
});
