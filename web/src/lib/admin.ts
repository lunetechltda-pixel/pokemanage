import { httpBase, panelKey } from "./api";

/** Erro de autenticação: a chave do painel falta ou está errada. */
export class AuthError extends Error {
  name = "AuthError";
}

export interface ProxyView {
  scheme: string;
  host: string;
  port: number;
  username: string;
  hasPassword: boolean;
}
export interface AccountOptions {
  hunt_slug: string;
  auto_catch: boolean;
  ball_priority: number[];
  auto_potion: boolean;
  potion_id: number | null;
  potion_restock_threshold: number;
  potion_restock_qty: number;
  auto_ball_restock: boolean;
  ball_id: number | null;
  ball_restock_threshold: number;
  ball_restock_qty: number;
  potion_restock_max: number;
  ball_restock_max: number;
  auto_revive_restock: boolean;
  revive_restock_threshold: number;
  revive_restock_max: number;
}
export interface AdminAccount {
  id: string;
  numericId: number;
  nick: string;
  tokenHint: string;
  deviceHint: string;
  enabled: boolean;
  proxy: ProxyView | null;
  proxyId?: number | null;
  backupProxyId?: number | null;
  proxyLabel?: string;
  backupLabel?: string;
  onBackup?: boolean;
  options: AccountOptions;
  tokenStatus: string;
  tokenDetail: string;
  state: string;
  lastReason: string;
  blocked: { kind: string; detail: string } | null;
}
export interface ProxyInput {
  scheme: string;
  host: string;
  port: number;
  username: string;
  password?: string | null;
}
export interface SavedProxyInput {
  label: string;
  scheme: string;
  host: string;
  port: number;
  username: string;
  password: string;
}
/** Proxy salvo, como o servidor devolve (a senha nunca vem). */
export interface ProxyList {
  proxies: SavedProxy[];
  maxPerProxy: number;
  /** Contas sem proxy (saem pelo IP deste computador). */
  direct?: string[];
  /** Contas com um proxy digitado só para elas. */
  loose?: { nick: string; host: string }[];
}
export interface ImportedProxy {
  /** Número da linha colada. */
  line: number;
  ok: boolean;
  /** O teste passou. */
  working?: boolean;
  error?: string;
  proxy?: SavedProxy;
}
export interface SavedProxy {
  /** Contas que ocupam vaga neste IP, contando reservas. */
  seats?: number;
  id: number;
  label: string;
  scheme: string;
  host: string;
  port: number;
  username: string;
  hasPassword: boolean;
  lastCheckAt: number | null;
  lastCheckOk: boolean | null;
  lastIp: string | null;
  lastLatencyMs: number | null;
  lastProvider: string | null;
  lastVerdict: string | null;
  lastError: string | null;
  primary: string[];
  backup: string[];
}
export interface TestResult {
  ok: boolean;
  kind: string;
  detail: string;
  nick?: string;
  level?: number;
  live?: boolean;
}
export interface ImportResult {
  ok: boolean;
  stage?: string;
  test?: TestResult | null;
  account?: AdminAccount;
  updated?: boolean;
  generatedDevice?: boolean;
  warnings?: string[];
}
export interface GlobalSettings {
  ws_url: string;
  report_hour: number;
  report_tz: string;
  public_url: string;
  hasWebhook: boolean;
  webhookHint: string;
  alert_sell: boolean;
  alert_sell_pct: number;
  alert_sold: boolean;
  /** Minutos de espera antes de reconectar uma conta aberta em outro lugar. */
  external_login_wait_min: number;
  /** Minutos sem caçar depois de "Desistir do combate" na janela do jogo (0 desliga). */
  surrender_pause_min: number;
  /** Modo economia: o painel só recebe o que mudou, a aba oculta fica em repouso e o bot dorme até haver trabalho. */
  economy_mode: boolean;
  defaultWsUrl: string;
}

export interface UpdateState {
  enabled: boolean;
  current: string;
  latest: string | null;
  available: boolean;
  notes: string;
  url: string;
  checkedAt: number | null;
  error: string;
  canApply: boolean;
  cannotApplyReason: string;
  supervised: boolean;
  step: string;
  doneMessage: string;
}
export interface UpdateResult {
  ok: boolean;
  restarting: boolean;
  message: string;
}

/** Tempo máximo de espera por uma resposta do servidor. Uma chamada que nunca responde trava quem a espera (ex.: o cálculo das hunts). */
const CALL_TIMEOUT_MS = 120_000;

/** `timeoutMs`: 0 = sem limite (só para operações longas de verdade, como baixar uma atualização). */
export async function call<T>(method: string, path: string, body?: unknown, timeoutMs = CALL_TIMEOUT_MS): Promise<T> {
  const key = panelKey();
  const ctl = new AbortController();
  const timer = timeoutMs > 0 ? setTimeout(() => ctl.abort(), timeoutMs) : null;
  let r: Response;
  let j: any;
  try {
    r = await fetch(`${httpBase()}${path}`, {
      method,
      headers: {
        ...(key ? { Authorization: `Bearer ${key}` } : {}),
        ...(body !== undefined ? { "content-type": "application/json" } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: ctl.signal,
    });
    j = await r.json().catch(() => null);
  } catch (e) {
    if (ctl.signal.aborted) throw new Error("O servidor não respondeu a tempo.");
    throw e;
  } finally {
    if (timer) clearTimeout(timer);
  }
  if (r.status === 401) throw new AuthError("A sessão do painel expirou. Entre de novo.");
  if (!r.ok) {
    // `body` leva o JSON do erro inteiro (ex.: `code` e `wait` do chat) para quem precisar além da mensagem.
    throw Object.assign(new Error(j?.error || (Array.isArray(j?.detail) ? "Dados inválidos" : `HTTP ${r.status}`)), { body: j });
  }
  return j as T;
}

export interface AuthStatus {
  mode: "setup" | "login";
  authenticated: boolean;
  needsCode: boolean;
  passwordSet: boolean;
  minPassword: number;
  /** O app do Windows pede o login por IP (e a Kami administra os IPs). */
  ipGate?: boolean;
  /** Só no app do Windows: se a senha para abrir o painel está ligada. */
  locked?: boolean;
}

export interface IpInfo {
  ip: string;
  registered: boolean;
  hasPassword: boolean;
  needsCode: boolean;
  minPassword: number;
}

export interface IpUser {
  ip: string;
  role: "user" | "admin";
  hasPassword: boolean;
  createdAt: number;
  lastLogin: number | null;
}

export interface AdminStatus {
  kamiSet: boolean;
  /** A lista de usuários é a do banco na nuvem (todas as instalações). */
  cloud?: boolean;
  isAdmin: boolean;
  needsCode: boolean;
  minPassword: number;
}

/** Chamadas de autenticação: erros (401/403/429) viram mensagens legíveis, não AuthError. */
async function authCall<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(`${httpBase()}${path}`, {
    method,
    headers: body !== undefined ? { "content-type": "application/json" } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  const j = await r.json().catch(() => null);
  if (!r.ok) throw new Error(j?.error || (Array.isArray(j?.detail) ? "Dados inválidos" : `HTTP ${r.status}`));
  return j as T;
}

export const authApi = {
  status: () => authCall<AuthStatus>("GET", "/api/auth/status"),
  setup: (password: string, code?: string) => authCall<{ ok: boolean }>("POST", "/api/auth/setup", { password, code: code ?? null }),
  login: (password: string) => authCall<{ ok: boolean }>("POST", "/api/auth/login", { password }),
  logout: () => authCall<{ ok: boolean }>("POST", "/api/auth/logout"),
  lock: (enabled: boolean, current: string | null, password: string | null) =>
    authCall<{ ok: boolean }>("POST", "/api/auth/lock", { enabled, current, password }),
  changePassword: (current: string | null, next: string) =>
    authCall<{ ok: boolean }>("POST", "/api/auth/password", { current, new: next }),
};

export const ipApi = {
  info: () => authCall<IpInfo>("GET", "/api/auth/ip"),
  register: (password: string, confirm: string, code?: string) =>
    authCall<{ ok: boolean; ip: string }>("POST", "/api/auth/ip/register", { password, confirm, code: code ?? null }),
  login: (password: string, remember: boolean) =>
    authCall<{ ok: boolean; ip: string }>("POST", "/api/auth/ip/login", { password, remember }),
};

export const kamiApi = {
  status: () => authCall<AdminStatus>("GET", "/api/admin/status"),
  setup: (password: string, code?: string) => authCall<{ ok: boolean }>("POST", "/api/admin/kami/setup", { password, code: code ?? null }),
  login: (password: string) => authCall<{ ok: boolean }>("POST", "/api/admin/kami/login", { password }),
  logout: () => authCall<{ ok: boolean }>("POST", "/api/admin/logout"),
  users: () => authCall<{ users: IpUser[] }>("GET", "/api/admin/users"),
  reset: (ip: string, change: { newPassword: string } | { clear: true }) =>
    authCall<{ ok: boolean }>("POST", "/api/admin/users/reset", { ip, ...change }),
};

export const admin = {
  accounts: () => call<{ max: number; accounts: AdminAccount[] }>("GET", "/api/accounts"),
  loginWindowStatus: () => call<{ available: boolean }>("GET", "/api/login-window"),
  openLoginWindow: (at?: { cx: number; cy: number; dpr: number; proxy_id?: number | null; proxy?: ProxyInput | null }) =>
    call<{ ok: boolean; nick: string; loginId: string }>("POST", "/api/login-window", at ?? {}, 0),   // fica aberta o tempo que a pessoa quiser
  loginWindowState: () => call<{ open: boolean; nick: string | null }>("GET", "/api/login-window/state"),
  finishLoginWindow: () => call<{ ok: boolean }>("POST", "/api/login-window/finish"),
  importAccount: (b: {
    login_id?: string;
    text?: string;
    nick?: string;
    token?: string;
    device_id?: string;
    proxy?: ProxyInput | null;
    proxy_id?: number | null;
    backup_proxy_id?: number | null;
    skip_test?: boolean;
  }) => call<ImportResult>("POST", "/api/accounts/import", b),
  patch: (id: number, b: Record<string, unknown>) => call<{ ok: boolean; account: AdminAccount }>("PATCH", `/api/accounts/${id}`, b),
  remove: (id: number) => call<{ ok: boolean }>("DELETE", `/api/accounts/${id}`),
  openGame: (id: number) => call<{ ok: boolean }>("POST", `/api/accounts/${id}/open-game`),
  closeGame: (id: number) => call<{ ok: boolean; closed: boolean }>("POST", `/api/accounts/${id}/close-game`),
  restart: (id: number) => call<{ ok: boolean }>("POST", `/api/accounts/${id}/restart`),
  test: (id: number) => call<TestResult>("POST", `/api/accounts/${id}/test`),
  proxies: () => call<ProxyList>("GET", "/api/proxies"),
  importProxies: (text: string) => call<{ ok: boolean; results: ImportedProxy[] }>("POST", "/api/proxies/import", { text }, 90000),
  addProxy: (p: SavedProxyInput) => call<{ ok: boolean; proxy: SavedProxy }>("POST", "/api/proxies", p),
  editProxy: (id: number, p: SavedProxyInput) => call<{ ok: boolean; proxy: SavedProxy }>("PATCH", `/api/proxies/${id}`, p),
  removeProxy: (id: number) => call<{ ok: boolean }>("DELETE", `/api/proxies/${id}`),
  checkProxy: (id: number) => call<{ ok: boolean; proxy: SavedProxy }>("POST", `/api/proxies/${id}/test`, undefined, 45000),
  testProxy: (proxy: ProxyInput, accountId?: number) =>
    call<{ ok: boolean; ip?: string; detail?: string }>("POST", "/api/proxy/test", { proxy, account_id: accountId ?? null }),
  settings: () => call<GlobalSettings>("GET", "/api/settings"),
  saveSettings: (b: Record<string, unknown>) => call<GlobalSettings>("PUT", "/api/settings", b),
  testWebhook: () => call<{ ok: boolean }>("POST", "/api/settings/test-webhook"),
  update: () => call<UpdateState>("GET", "/api/update"),
  checkUpdate: () => call<UpdateState>("POST", "/api/update/check"),
  applyUpdate: () => call<UpdateResult>("POST", "/api/update/apply", undefined, 0), // baixa e instala: pode demorar
};

/**
 * Código que lê a sessão do jogo (localStorage do pokeidle.io) e copia
 * {nick, token, dispositivo} para a área de transferência. Roda só na máquina da
 * pessoa, na aba do jogo; nada é enviado a lugar nenhum.
 */
export const SNIPPET =
  "(()=>{try{const s=JSON.parse(localStorage.getItem('sessao')||'null');" +
  "if(!s||!s.token){alert('Entre na sua conta no jogo primeiro.');return}" +
  "const o=JSON.stringify({nick:s.nick,token:s.token,dispositivo:localStorage.getItem('id-dispositivo')||''});" +
  "const ok=()=>alert('Conta '+s.nick+' copiada! Volte ao painel e cole.');" +
  "navigator.clipboard.writeText(o).then(ok,()=>{prompt('Copie (Ctrl+C) e cole no painel:',o)})" +
  "}catch(e){alert('Não consegui ler a sessão: '+e.message)}})()";

export const BOOKMARKLET = "javascript:" + encodeURIComponent(SNIPPET);
