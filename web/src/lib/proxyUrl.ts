/** Lê um endereço de proxy colado de uma vez: `tipo://usuario:senha@host:porta` (tipo e login são opcionais). */
export interface ParsedProxy {
  scheme: string;
  host: string;
  port: string;
  username: string;
  password: string;
}

/** Os tipos que o bot e a janela do jogo sabem usar. `https` fica de fora: o jogo não o aceita. */
export const PROXY_SCHEMES = ["socks5", "socks5h", "http", "socks4"];

const FORMAT = "Use tipo://usuario:senha@host:porta, por exemplo socks5://usuario:senha@proxy.exemplo.com:1080 ou http://proxy.exemplo.com:8080.";

function unescape(part: string | undefined): string {
  if (!part) return "";
  try {
    return decodeURIComponent(part);
  } catch {
    return part;
  }
}

export function parseProxyUrl(raw: string, fallbackScheme = "socks5"): ParsedProxy | { error: string } {
  const text = raw.trim();
  if (!text) return { error: "Cole o endereço do proxy." };
  // host:porta:usuario:senha (como os vendedores entregam): sem tipo, é http; a senha pode ter ":".
  const four = /^(?:([a-z0-9]+):\/\/)?(\[[^\]\s]+\]|[^:@/\s]+):(\d{1,5}):([^:\s]*):(\S*)$/i.exec(text);
  if (four) {
    const base = parseProxyUrl(`${four[1] ?? "http"}://${four[2]}:${four[3]}`);
    return "error" in base ? base : { ...base, username: four[4], password: four[5] };
  }
  const m = /^(?:([a-z0-9]+):\/\/)?(?:([^:@/\s]*)(?::([^@/\s]*))?@)?(\[[^\]\s]+\]|[^:@/\s]+):(\d{1,5})\/?$/i.exec(text);
  if (!m) return { error: `Não reconheci o formato. ${FORMAT}` };
  const scheme = (m[1] ?? fallbackScheme).toLowerCase();
  if (scheme === "https") return { error: "O tipo https não é aceito pelo jogo. Use http (ele também leva o tráfego seguro) ou socks5." };
  if (!PROXY_SCHEMES.includes(scheme)) return { error: `O tipo ${scheme} não é aceito. Use socks5, socks5h, socks4 ou http.` };
  const port = Number(m[5]);
  if (!(port >= 1 && port <= 65535)) return { error: "A porta precisa estar entre 1 e 65535." };
  return { scheme, host: m[4].replace(/^\[|\]$/g, ""), port: String(port), username: unescape(m[2]), password: unescape(m[3]) };
}
