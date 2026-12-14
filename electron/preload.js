// A única coisa que a tela pode pedir ao app: o estado da atualização, procurar e instalar.
"use strict";
const { contextBridge, ipcRenderer } = require("electron");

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
});
