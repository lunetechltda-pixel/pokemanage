import { useEffect, useRef, useState } from "react";
import { DesktopUpdate } from "@/components/DesktopUpdate";
import { UpdateButton } from "@/components/UpdateButton";
import { httpBase } from "@/lib/api";
import { setPendingUpdate } from "@/lib/pendingUpdate";
import { coreApi, type CoreState } from "@/lib/core";
import { desktopBridge } from "@/lib/desktop";
import { everyWhileVisible } from "@/lib/visible";

/** Espera o bot sair e voltar, e então recarrega a tela com a versão nova. */
let restartWatch: ReturnType<typeof setInterval> | null = null;

function reloadAfterRestart(onGiveUp: () => void) {
  if (restartWatch) clearInterval(restartWatch);      // um clique repetido não empilha outro verificador
  let down = false;
  let tries = 0;
  const id = (restartWatch = setInterval(async () => {
    tries++;
    try {
      const r = await fetch(`${httpBase()}/healthz`, { cache: "no-store" });
      if (r.ok && (down || tries > 8)) {
        clearInterval(id);
        location.reload();
      }
    } catch {
      down = true;
    }
    if (tries > 90) {
      clearInterval(id);
      onGiveUp();
    }
  }, 1500));
}

/** No topo, sempre visível: as duas setas de "Procurar atualização", que viram "Atualizar (vX)" quando há uma. */
export function CoreUpdate() {
  const bridge = desktopBridge();
  return bridge ? <DesktopUpdate bridge={bridge} /> : <FolderUpdate />;
}

/** Rodando da pasta do projeto: aplica os pacotes .zip colocados em atualizacoes/. */
function FolderUpdate() {
  const [state, setState] = useState<CoreState | null>(null);
  const [busy, setBusy] = useState<"" | "check" | "update">("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const loadedUi = useRef<string | null>(null);

  const isWaiting = (s: CoreState) => s.pending.length > 0 || s.restartNeeded || s.ui !== loadedUi.current;
  const load = () =>
    coreApi.get().then((s) => {
      loadedUi.current ??= s.ui;
      setState(s);
      return s;
    });

  useEffect(() => {
    const quiet = () => void load().catch(() => undefined); // servidor antigo ou fora do ar: não mostra o botão
    quiet();
    return everyWhileVisible(quiet, 20_000);
  }, []);

  useEffect(() => {
    if (!msg?.ok || busy) return;
    const id = setTimeout(() => setMsg(null), 6000);
    return () => clearTimeout(id);
  }, [msg, busy]);

  const hasPending = !!state?.supported && isWaiting(state);
  const pendingVersion = state ? (state.newVersion ?? state.version) : null;
  useEffect(() => {
    setPendingUpdate("folder", hasPending ? pendingVersion : null);
  }, [hasPending, pendingVersion]);

  if (!state?.supported) return null;
  const waiting = isWaiting(state);
  const next = state.newVersion ?? state.version;

  const check = async () => {
    setBusy("check");
    setMsg(null);
    try {
      const s = await load();
      if (!isWaiting(s)) setMsg({ ok: true, text: `Você já está na versão mais recente (v${s.version}).` });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Não consegui procurar." });
    }
    setBusy("");
  };

  const apply = async () => {
    setBusy("update");
    setMsg(null);
    try {
      const r = await coreApi.update();
      setMsg({ ok: true, text: r.message });
      if (r.restarting)
        reloadAfterRestart(() => {
          setBusy("");
          setMsg({ ok: false, text: "O app não voltou sozinho. Abra pelo atalho PokeIdle Bot." });
        });
      else setTimeout(() => location.reload(), 1200);
    } catch (e) {
      setBusy("");
      setMsg({ ok: false, text: e instanceof Error ? e.message : "Não consegui atualizar." });
    }
  };

  return (
    <UpdateButton
      current={state.version}
      next={waiting ? next : null}
      busy={!!busy}
      note={msg}
      onClick={() => void (waiting ? apply() : check())}
    />
  );
}
