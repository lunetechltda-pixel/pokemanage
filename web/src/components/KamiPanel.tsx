import { useCallback, useEffect, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { kamiApi, type AdminStatus, type IpUser } from "@/lib/admin";

const errMsg = (e: unknown) => (e instanceof Error ? e.message : "Erro inesperado");
const when = (t: number | null) =>
  t ? new Date(t * 1000).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : "nunca";

/** Entrada da Kami: cria a senha de administradora na primeira vez, depois só entra com ela. */
export function KamiLogin({ status, onDone }: { status: AdminStatus; onDone: () => void }) {
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const first = !status.kamiSet;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (first && pw.length < status.minPassword) return setError(`A senha precisa ter pelo menos ${status.minPassword} caracteres.`);
    if (first && pw !== pw2) return setError("As senhas não são iguais.");
    setBusy(true);
    setError(null);
    try {
      if (first) await kamiApi.setup(pw, status.needsCode ? code : undefined);
      else await kamiApi.login(pw);
      onDone();
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };

  return (
    <form className="space-y-3" onSubmit={submit}>
      <p className="text-sm text-mute">
        {first
          ? "Primeira vez: crie a senha da administradora (Kami). Ela fica guardada só neste computador, em forma de hash."
          : "Entre com a senha da administradora (Kami) para gerenciar os usuários."}
      </p>
      <label className="block space-y-1.5">
        <span className="label block">{first ? "Criar senha da Kami" : "Senha da Kami"}</span>
        <input className="field w-full" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete={first ? "new-password" : "current-password"} autoFocus />
      </label>
      {first && (
        <label className="block space-y-1.5">
          <span className="label block">Repita a senha</span>
          <input className="field w-full" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" />
        </label>
      )}
      {first && status.needsCode && (
        <label className="block space-y-1.5">
          <span className="label block">Código de configuração</span>
          <input className="field w-full" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" />
        </label>
      )}
      {error && (
        <p className="text-sm text-poke-red" role="alert">
          {error}
        </p>
      )}
      <button className="btn w-full" data-active="true" type="submit" disabled={busy || !pw || (first && !pw2)}>
        {busy ? "Entrando…" : first ? "Criar senha e entrar" : "Entrar como Kami"}
      </button>
    </form>
  );
}

function UserRow({ user, onChanged }: { user: IpUser; onChanged: () => void }) {
  const [mode, setMode] = useState<"idle" | "set">("idle");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async (change: { newPassword: string } | { clear: true }) => {
    setBusy(true);
    setError(null);
    try {
      await kamiApi.reset(user.ip, change);
      setMode("idle");
      setPw("");
      onChanged();
    } catch (err) {
      setError(errMsg(err));
    }
    setBusy(false);
  };

  return (
    <li className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <span className="tnum font-bold">{user.ip}</span>
        <span className={`rounded-full px-2 py-0.5 text-xs ${user.hasPassword ? "bg-poke-gold/15 text-poke-gold" : "bg-poke-red/15 text-poke-red"}`}>
          {user.hasPassword ? "com senha" : "senha limpa"}
        </span>
        <span className="text-xs text-mute">Entrou por último: {when(user.lastLogin)}</span>
        <span className="text-xs text-mute">Cadastro: {when(user.createdAt)}</span>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {mode === "idle" ? (
          <>
            <button className="btn" onClick={() => setMode("set")} disabled={busy}>
              Resetar senha
            </button>
            {user.hasPassword && (
              <button className="btn" onClick={() => run({ clear: true })} disabled={busy} title="Apaga a senha: a pessoa cria outra no próximo acesso">
                Limpar senha
              </button>
            )}
          </>
        ) : (
          <form
            className="flex flex-wrap items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              run({ newPassword: pw });
            }}
          >
            <input className="field w-52" type="text" value={pw} onChange={(e) => setPw(e.target.value)} placeholder="Nova senha" autoComplete="off" autoFocus />
            <button className="btn" data-active="true" type="submit" disabled={busy || !pw}>
              {busy ? "Salvando…" : "Definir nova senha"}
            </button>
            <button className="btn" type="button" onClick={() => setMode("idle")} disabled={busy}>
              Cancelar
            </button>
          </form>
        )}
      </div>
      {error && (
        <p className="mt-2 text-sm text-poke-red" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}

function Users({ cloud, onLogout }: { cloud: boolean; onLogout: () => void }) {
  const [users, setUsers] = useState<IpUser[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    kamiApi
      .users()
      .then((r) => setUsers(r.users))
      .catch((e) => setError(errMsg(e)));
  }, []);
  useEffect(load, [load]);

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-mute">{cloud ? "IPs cadastrados no banco, de todas as instalações." : "IPs que já entraram neste computador."} Quem tiver a senha limpa cria outra no próximo acesso.</p>
        <button className="btn shrink-0" onClick={onLogout}>
          Sair da Kami
        </button>
      </div>
      {error && <p className="text-sm text-poke-red">{error}</p>}
      {users && users.length === 0 && <p className="text-sm text-mute">Nenhum IP cadastrado ainda.</p>}
      <ul className="max-h-[50vh] space-y-2 overflow-y-auto pr-1">{users?.map((u) => <UserRow key={u.ip} user={u} onChanged={load} />)}</ul>
    </div>
  );
}

/** "Gerenciar Usuários (Admin)": só a Kami vê a lista de IPs e reseta senhas. */
export function KamiPanel({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [st, setSt] = useState<AdminStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    kamiApi
      .status()
      .then(setSt)
      .catch((e) => setError(errMsg(e)));
  }, []);
  useEffect(() => {
    if (open) load();
  }, [open, load]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const logout = async () => {
    await kamiApi.logout().catch(() => {});
    load();
  };

  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} role="presentation">
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label="Gerenciar usuários (Admin)"
            initial={{ opacity: 0, y: 12, scale: 0.97 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: 8 }}
            onClick={(e) => e.stopPropagation()}
            className="card w-full max-w-2xl space-y-3 p-4 sm:p-5"
          >
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-lg font-extrabold sm:text-xl">Gerenciar Usuários (Admin)</h2>
              <button className="btn" onClick={onClose}>
                Fechar
              </button>
            </div>
            {error && <p className="text-sm text-poke-red">{error}</p>}
            {st && (st.isAdmin ? <Users cloud={!!st.cloud} onLogout={logout} /> : <KamiLogin status={st} onDone={load} />)}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
