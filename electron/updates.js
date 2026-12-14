// Atualização automática (electron-updater): procura, baixa só quando a pessoa clica e instala.
// Os dados do usuário ficam em %LOCALAPPDATA%\PokeIdleManager e o instalador não toca neles.
"use strict";

function explain(error) {
  const text = String((error && error.message) || error);
  if (/ERR_INTERNET|ERR_NAME|ENOTFOUND|ETIMEDOUT|ECONNREFUSED|ERR_CONNECTION/i.test(text)) return "Sem internet, ou o endereço das atualizações não respondeu.";
  if (/404|latest\.yml|no published versions/i.test(text)) return "Ainda não há nenhuma versão publicada para baixar.";
  return `Não consegui atualizar: ${text.split("\n")[0].slice(0, 160)}`;
}

function createUpdates({ updater, current, packaged, configured, publish, beforeInstall }) {
  let state = { status: "idle", current };
  const set = (next) => {
    state = { current, ...next };
    publish(state);
    return state;
  };
  const fail = (error) => set({ status: "error", version: state.version, message: explain(error) });

  updater.autoDownload = false;
  updater.autoInstallOnAppQuit = false;
  updater.on("update-available", (info) => set({ status: "available", version: info.version }));
  updater.on("update-not-available", () => set({ status: "none" }));
  updater.on("download-progress", (p) => set({ status: "downloading", version: state.version, percent: Math.round(p.percent) }));
  updater.on("update-downloaded", async (info) => {
    set({ status: "ready", version: info.version });
    await beforeInstall(); // o motor precisa estar parado para o instalador trocar os arquivos
    updater.quitAndInstall(true, true); // instala sem perguntas e abre o app de novo
  });
  updater.on("error", fail);

  return {
    state: () => state,
    async check() {
      if (!packaged) return set({ status: "unconfigured", message: "A atualização automática só funciona no app instalado." });
      if (!configured) return set({ status: "unconfigured", message: "Ainda não há um endereço de onde baixar atualizações." });
      if (["checking", "downloading", "ready"].includes(state.status)) return state;
      set({ status: "checking", version: state.version });
      try {
        await updater.checkForUpdates();
      } catch (e) {
        fail(e);
      }
      return state;
    },
    async install() {
      if (!state.version || !["available", "error"].includes(state.status)) return state;
      set({ status: "downloading", version: state.version, percent: 0 });
      try {
        await updater.downloadUpdate();
      } catch (e) {
        fail(e);
      }
      return state;
    },
  };
}

module.exports = { createUpdates };
