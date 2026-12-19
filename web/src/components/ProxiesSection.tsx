import { AnimatePresence } from "framer-motion";
import { Pencil, Plus } from "lucide-react";
import { useState } from "react";
import { DeleteTrigger } from "@/components/DeleteButton";
import { Labeled, Modal, Notice } from "@/components/SettingsView";
import { ConfirmDialog } from "@/components/ui";
import { admin, type SavedProxy, type SavedProxyInput } from "@/lib/admin";
import { parseProxyUrl } from "@/lib/proxyUrl";
import { backupChoices, proxySeats, type ProxyChoice } from "@/lib/proxyChoice";

const errMsg = (e: unknown) => (e instanceof Error ? e.message : "Erro inesperado");

/** Último teste, numa linha: IP e latência quando funcionou, o motivo quando não. */
export function ProxyCheckLine({ p }: { p: SavedProxy }) {
  if (p.lastCheckAt == null) return <span className="text-mute">Ainda não testado.</span>;
  const when = new Date(p.lastCheckAt * 1000).toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  return p.lastCheckOk ? (
    <span className="tnum text-poke-green">
      Funcionando: IP {p.lastIp}, {p.lastLatencyMs} ms{p.lastProvider ? `, ${p.lastProvider}` : ""} <span className="text-mute">({when})</span>
    </span>
  ) : (
    <span className="text-poke-red">
      {p.lastError || "O teste falhou."} <span className="text-mute">({when})</span>
    </span>
  );
}

// ------------------------------------------------------------------ cadastro
const EMPTY = { label: "", scheme: "http", host: "", port: "", username: "", password: "" };

function ProxyDialog({ proxy, onClose, onSaved }: { proxy: SavedProxy | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState(proxy ? { label: proxy.label, scheme: proxy.scheme, host: proxy.host, port: String(proxy.port), username: proxy.username, password: "" } : EMPTY);
  const [pasted, setPasted] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof EMPTY, v: string) => setF((cur) => ({ ...cur, [k]: v }));

  const paste = (text: string) => {
    setPasted(text);
    if (!text.trim()) return setError(null);
    const r = parseProxyUrl(text, f.scheme);
    if ("error" in r) return setError(r.error);
    setError(null);
    setF((cur) => ({ ...cur, ...r, password: r.password || cur.password }));
  };

  const save = async () => {
    setBusy(true);
    setError(null);
    const body: SavedProxyInput = { label: f.label, scheme: f.scheme, host: f.host, port: Number(f.port) || 0, username: f.username, password: f.password };
    try {
      await (proxy ? admin.editProxy(proxy.id, body) : admin.addProxy(body));
      onSaved();
      onClose();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={proxy ? `Editar ${proxy.label}` : "Novo proxy"} onClose={onClose}>
      <Labeled label="Colar o endereço (opcional)" hint="tipo://usuario:senha@host:porta">
        <input className="field w-full font-mono text-xs" value={pasted} onChange={(e) => paste(e.target.value)} autoComplete="off" spellCheck={false} placeholder="http://usuario:senha@host:1337" />
      </Labeled>
      <Labeled label="Nome">
        <input className="field w-full" maxLength={40} value={f.label} onChange={(e) => set("label", e.target.value)} placeholder="Proxy 60" autoComplete="off" />
      </Labeled>
      <div className="grid grid-cols-3 gap-2">
        <Labeled label="Tipo">
          <select className="field w-full" value={f.scheme} onChange={(e) => set("scheme", e.target.value)}>
            <option value="http">http</option>
            <option value="socks5">socks5</option>
          </select>
        </Labeled>
        <div className="col-span-2">
          <Labeled label="Host">
            <input className="field w-full" value={f.host} onChange={(e) => set("host", e.target.value)} autoComplete="off" spellCheck={false} />
          </Labeled>
        </div>
        <Labeled label="Porta">
          <input className="field w-full" inputMode="numeric" value={f.port} onChange={(e) => set("port", e.target.value.replace(/\D/g, ""))} />
        </Labeled>
        <Labeled label="Usuário">
          <input className="field w-full" value={f.username} onChange={(e) => set("username", e.target.value)} autoComplete="off" />
        </Labeled>
        <Labeled label="Senha">
          <input className="field w-full" type="password" value={f.password} onChange={(e) => set("password", e.target.value)} placeholder={proxy?.hasPassword ? "(salva)" : ""} autoComplete="new-password" />
        </Labeled>
      </div>
      {error && <Notice tone="error">{error}</Notice>}
      <div className="flex justify-end gap-2">
        <button className="btn" onClick={onClose} disabled={busy}>
          Cancelar
        </button>
        <button className="btn border-0 bg-poke-gold font-bold text-void hover:bg-[#a6d3ce]" onClick={save} disabled={busy}>
          {busy ? "Salvando…" : "Salvar proxy"}
        </button>
      </div>
    </Modal>
  );
}

function ProxyRow({ p, max, onChanged, onEdit }: { p: SavedProxy; max: number; onChanged: () => void; onEdit: () => void }) {
  const [testing, setTesting] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const used = new Set([...p.primary, ...p.backup]).size;

  const test = async () => {
    setTesting(true);
    setError(null);
    try {
      await admin.checkProxy(p.id);
      onChanged();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setTesting(false);
    }
  };
  const remove = async () => {
    setConfirm(false);
    try {
      await admin.removeProxy(p.id);
      onChanged();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="tile p-3 sm:p-4">
      <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
        <div className="min-w-0">
          <p className="truncate text-base font-extrabold">
            {p.label} <span className="tnum text-xs font-normal text-mute">{used}/{max} contas</span>
          </p>
          <p className="break-all font-mono text-xs text-mute">
            {p.scheme}://{p.username ? `${p.username}@` : ""}
            {p.host}:{p.port}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <button className="btn" data-active="true" onClick={test} disabled={testing}>
            {testing ? "Testando…" : "Testar"}
          </button>
          <button className="btn" onClick={onEdit} aria-label={`Editar ${p.label}`}>
            <Pencil className="size-4" aria-hidden />
            <span className="hidden sm:inline">Editar</span>
          </button>
          <DeleteTrigger disabled={used > 0} title={used > 0 ? "Em uso: troque o proxy das contas antes de excluir" : undefined} onClick={() => setConfirm(true)} aria-label={`Excluir ${p.label}`} />
        </div>
      </div>
      <p className="mt-2 break-words text-sm">
        <ProxyCheckLine p={p} />
      </p>
      {!p.hasPassword && p.username && <p className="mt-1 text-sm text-poke-gold">Falta a senha: clique em Editar e preencha.</p>}
      {used > 0 && (
        <p className="mt-1 text-xs text-mute">
          {p.primary.length > 0 && <>Principal de {p.primary.join(", ")}. </>}
          {p.backup.length > 0 && <>Reserva de {p.backup.join(", ")}.</>}
        </p>
      )}
      {error && (
        <div className="mt-2">
          <Notice tone="error">{error}</Notice>
        </div>
      )}
      <ConfirmDialog open={confirm} title={`Excluir ${p.label}?`} message="O proxy e a senha salva são apagados deste computador." bin onCancel={() => setConfirm(false)} onConfirm={remove} />
    </div>
  );
}

export function ProxiesSection({ proxies, max, onChanged }: { proxies: SavedProxy[]; max: number; onChanged: () => void }) {
  const [editing, setEditing] = useState<SavedProxy | "new" | null>(null);
  return (
    <section className="space-y-3" id="proxies">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-extrabold uppercase tracking-wide">Proxies</h2>
        <button className="btn" onClick={() => setEditing("new")}>
          <Plus className="size-4" aria-hidden />
          Novo proxy
        </button>
      </div>
      {proxies.length === 0 && <p className="text-sm text-mute">Nenhum proxy salvo. Sem proxy, as contas saem pelo IP deste computador (até {max} contas).</p>}
      <div className="space-y-2.5">
        {proxies.map((p) => (
          <ProxyRow key={p.id} p={p} max={max} onChanged={onChanged} onEdit={() => setEditing(p)} />
        ))}
      </div>
      <AnimatePresence>{editing && <ProxyDialog proxy={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={onChanged} />}</AnimatePresence>
    </section>
  );
}

// ------------------------------------------------------------------ escolha na conta
/** Principal e reserva de uma conta. `manual` é o formulário de proxy digitado, mostrado quando essa opção é escolhida. */
export function AccountProxyFields({ value, onChange, proxies, max, manual }: { value: ProxyChoice; onChange: (v: ProxyChoice) => void; proxies: SavedProxy[]; max: number; manual: React.ReactNode }) {
  const primaryValue = value.mode === "saved" ? String(value.proxyId) : value.mode;
  const setPrimary = (v: string) => {
    if (v === "none") return onChange({ mode: "none", proxyId: null, backupId: null });
    if (v === "manual") return onChange({ ...value, mode: "manual", proxyId: null });
    const id = Number(v);
    onChange({ mode: "saved", proxyId: id, backupId: value.backupId === id ? null : value.backupId });
  };
  const option = (p: SavedProxy) => (
    <option key={p.id} value={p.id}>
      {p.label} ({proxySeats(proxies, p)}/{max})
    </option>
  );
  return (
    <div className="space-y-2.5">
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <Labeled label="Proxy principal">
          <select className="field w-full" value={primaryValue} onChange={(e) => setPrimary(e.target.value)}>
            <option value="none">Sem proxy (IP deste computador)</option>
            {proxies.map(option)}
            <option value="manual">Digitar um proxy só para esta conta</option>
          </select>
        </Labeled>
        <Labeled label="Proxy reserva">
          <select className="field w-full" value={value.backupId ?? ""} disabled={value.mode === "none"} onChange={(e) => onChange({ ...value, backupId: e.target.value ? Number(e.target.value) : null })}>
            <option value="">Nenhum</option>
            {backupChoices(proxies, value.proxyId).map(option)}
          </select>
        </Labeled>
      </div>
      {value.mode === "none" && <p className="text-xs text-mute">Para usar um reserva, escolha antes o principal.</p>}
      {value.mode !== "none" && <p className="text-xs text-mute">O reserva entra quando o principal falha e ocupa uma vaga mesmo parado. A conta nunca cai para o seu IP.</p>}
      {proxies.length === 0 && <p className="text-xs text-mute">Cadastre proxies em Configurações, na parte Proxies.</p>}
      {value.mode === "manual" && manual}
    </div>
  );
}
