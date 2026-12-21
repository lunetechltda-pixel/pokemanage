import { useCallback, useEffect, useState } from "react";
import { KamiLogin } from "@/components/KamiPanel";
import { authApi, ipApi, kamiApi, type AdminStatus, type AuthStatus, type IpInfo } from "@/lib/admin";
import { startTelemetry } from "@/lib/telemetry";

const errMsg = (e: unknown) => (e instanceof Error ? e.message : "Erro inesperado");

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-8">
      <div className="card w-full max-w-sm space-y-4 p-5 sm:p-6">
        <div className="flex items-center gap-3">
          <img src="/icon-192.png" alt="" aria-hidden className="size-10 shrink-0 rounded-lg" />
          <h1 className="text-lg font-extrabold uppercase leading-tight tracking-wide sm:text-xl">Pokeidle Manager</h1>
        </div>
        {children}
      </div>
    </div>
  );
}

function Setup({ status, onDone }: { status: AuthStatus; onDone: () => void }) {
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (pw.length < status.minPassword) return setError(`A senha precisa ter pelo menos ${status.minPassword} caracteres.`);
    if (pw !== pw2) return setError("As senhas não são iguais.");
    setBusy(true);
    setError(null);
    try {
      await authApi.setup(pw, status.needsCode ? code : undefined);
      onDone();
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };

  return (
    <>
      <form className="space-y-3" onSubmit={submit}>
        <p className="text-sm text-mute">Crie a sua conta do painel: é só escolher uma senha. Você vai usá-la sempre que abrir o painel em um navegador novo.</p>
        <label className="block space-y-1.5">
          <span className="label block">Nova senha</span>
          <input className="field w-full" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" autoFocus />
        </label>
        <label className="block space-y-1.5">
          <span className="label block">Repita a senha</span>
          <input className="field w-full" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" />
        </label>
        {status.needsCode && (
          <label className="block space-y-1.5">
            <span className="label block">Código de configuração</span>
            <input className="field w-full" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" />
            <span className="block text-xs text-mute">Você está acessando de fora do computador do bot. O código aparece no console (ou em <code>journalctl -u pokeidle</code>).</span>
          </label>
        )}
        {error && (
          <p className="text-sm text-poke-red" role="alert">
            {error}
          </p>
        )}
        <button className="btn w-full" data-active="true" type="submit" disabled={busy || !pw || !pw2 || (status.needsCode && !code)}>
          {busy ? "Criando…" : "Criar conta e entrar"}
        </button>
        <p className="text-xs text-mute">Mínimo de {status.minPassword} caracteres. Esqueceu depois? Rode <code>python main.py --reset-password</code> no computador do bot.</p>
      </form>
    </>
  );
}

function Login({ onDone }: { onDone: () => void }) {
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await authApi.login(pw);
      onDone();
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };

  return (
    <>
      <form className="space-y-3" onSubmit={submit}>
        <label className="block space-y-1.5">
          <span className="label block">Senha</span>
          <input className="field w-full" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" autoFocus />
        </label>
        {error && (
          <p className="text-sm text-poke-red" role="alert">
            {error}
          </p>
        )}
        <button className="btn w-full" data-active="true" type="submit" disabled={busy || !pw}>
          {busy ? "Entrando…" : "Entrar"}
        </button>
      </form>
    </>
  );
}

/** Login por IP: mostra o IP desta máquina; no 1º acesso cria a senha, nos seguintes só pede a senha. */
function IpLogin({ onDone }: { onDone: () => void }) {
  const [info, setInfo] = useState<IpInfo | null>(null);
  const [fail, setFail] = useState<string | null>(null);
  const [kami, setKami] = useState<AdminStatus | null>(null);
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [code, setCode] = useState("");
  const [remember, setRemember] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setFail(null);
    ipApi
      .info()
      .then(setInfo)
      .catch((e) => setFail(errMsg(e)));
  }, []);
  useEffect(load, [load]);

  if (kami)
    return (
      <Shell>
        <KamiLogin status={kami} onDone={onDone} />
        <button className="btn w-full" onClick={() => setKami(null)}>
          Voltar
        </button>
      </Shell>
    );
  if (fail)
    return (
      <Shell>
        <p className="text-sm text-poke-red" role="alert">
          {fail}
        </p>
        <button className="btn" onClick={load}>
          Tentar de novo
        </button>
      </Shell>
    );
  if (!info)
    return (
      <Shell>
        <p className="text-sm text-mute">Identificando o seu IP…</p>
      </Shell>
    );

  const creating = !info.hasPassword;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (creating) {
      if (pw.length < info.minPassword) return setError(`A senha precisa ter pelo menos ${info.minPassword} caracteres.`);
      if (pw !== pw2) return setError("As senhas não são iguais.");
    }
    setBusy(true);
    setError(null);
    try {
      if (creating) await ipApi.register(pw, pw2, info.needsCode ? code : undefined);
      else await ipApi.login(pw, remember);
      onDone();
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };
  const openKami = () => kamiApi.status().then(setKami).catch((e) => setFail(errMsg(e)));

  return (
    <Shell>
      <p className="text-sm text-mute">
        {creating && !info.registered ? "Primeiro acesso deste IP." : creating ? "A senha deste IP foi limpa pela Kami." : "IP identificado."}
      </p>
      <p className="rounded-xl border border-white/10 bg-white/[0.04] px-3 py-2 text-sm">
        Seu login atual é: <strong className="tnum text-poke-gold">{info.ip}</strong>
      </p>
      <form className="space-y-3" onSubmit={submit}>
        <label className="block space-y-1.5">
          <span className="label block">{creating ? "Criar senha para este IP" : "Senha"}</span>
          <input className="field w-full" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete={creating ? "new-password" : "current-password"} autoFocus />
        </label>
        {creating && (
          <label className="block space-y-1.5">
            <span className="label block">Confirmar senha</span>
            <input className="field w-full" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" />
          </label>
        )}
        {creating && info.needsCode && (
          <label className="block space-y-1.5">
            <span className="label block">Código de configuração</span>
            <input className="field w-full" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" />
            <span className="block text-xs text-mute">Você está acessando de outro aparelho. O código aparece no console do bot.</span>
          </label>
        )}
        {!creating && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
            Manter conectado neste computador
          </label>
        )}
        {error && (
          <p className="text-sm text-poke-red" role="alert">
            {error}
          </p>
        )}
        <button className="btn w-full" data-active="true" type="submit" disabled={busy || !pw || (creating && !pw2)}>
          {busy ? "Entrando…" : creating ? "Criar senha e entrar" : "Entrar"}
        </button>
        {creating && <p className="text-xs text-mute">Mínimo de {info.minPassword} caracteres. Esqueceu depois? A Kami reseta a sua senha.</p>}
      </form>
      <button className="text-xs text-mute underline underline-offset-2 hover:text-ink" onClick={openKami}>
        Sou a Kami (administradora)
      </button>
    </Shell>
  );
}

type Tab = "entrar" | "criar";

/** Tela inicial: quem já tem conta entra; quem é novo cria. Escolhe a aba certa sozinha. */
function Welcome({ status, onDone }: { status: AuthStatus; onDone: () => void }) {
  const hasAccount = status.mode === "login";
  const [tab, setTab] = useState<Tab>(hasAccount ? "entrar" : "criar");
  const tabs: { id: Tab; label: string }[] = [
    { id: "entrar", label: "Já tenho conta" },
    { id: "criar", label: "Criar conta" },
  ];
  return (
    <Shell>
      <div role="tablist" aria-label="Acesso ao painel" className="grid grid-cols-2 gap-1.5">
        {tabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} data-active={tab === t.id} className="btn justify-center" onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      {tab === "entrar" ? (
        hasAccount ? (
          <Login onDone={onDone} />
        ) : (
          <div className="space-y-3">
            <p className="text-sm text-mute">Ainda não existe conta neste computador. Crie a sua primeiro.</p>
            <button className="btn w-full" data-active="true" onClick={() => setTab("criar")}>
              Criar conta
            </button>
          </div>
        )
      ) : hasAccount ? (
        <div className="space-y-3">
          <p className="text-sm text-mute">
            Este computador já tem uma conta do painel. Entre com a sua senha. Esqueceu? Rode <code>python main.py --reset-password</code> no computador do bot.
          </p>
          <button className="btn w-full" data-active="true" onClick={() => setTab("entrar")}>
            Já tenho conta: entrar
          </button>
        </div>
      ) : (
        <Setup status={status} onDone={onDone} />
      )}
    </Shell>
  );
}

/** Só mostra o painel depois do login (ou da criação da senha, no 1º acesso). */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const [st, setSt] = useState<AuthStatus | "loading" | "error">("loading");
  const mock = !!import.meta.env.VITE_MOCK;

  const load = useCallback(() => {
    authApi
      .status()
      .then(setSt)
      .catch(() => setSt("error"));
  }, []);
  useEffect(() => {
    if (!mock) load();
  }, [load, mock]);

  const ok = mock || (typeof st === "object" && st.mode === "login" && st.authenticated);
  useEffect(() => {
    if (ok) startTelemetry(); // só conecta o WebSocket depois de autenticada
  }, [ok]);

  if (ok) return <>{children}</>;
  if (st === "loading") return <Shell><p className="text-sm text-mute">Carregando…</p></Shell>;
  if (st === "error")
    return (
      <Shell>
        <p className="text-sm text-poke-red">Não consegui falar com o bot. Ele está rodando?</p>
        <button className="btn" onClick={() => { setSt("loading"); load(); }}>
          Tentar de novo
        </button>
      </Shell>
    );
  if (st.ipGate) return <IpLogin onDone={load} />;
  if (st.locked)
    return (
      <Shell>
        <Login onDone={load} />
        <p className="text-xs text-mute">
          Esqueceu a senha? Feche o app, crie um arquivo vazio chamado <code>destravar.txt</code> em{" "}
          <code>%LOCALAPPDATA%\PokeIdleManager\data</code> e abra de novo.
        </p>
      </Shell>
    );
  return <Welcome status={st} onDone={load} />;
}
