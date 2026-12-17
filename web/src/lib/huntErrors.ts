/**
 * Falha do cálculo da hunt automática, em texto curto (cabe numa linha do cartão) e completo (para a dica).
 * O cartão é estreito: uma frase longa era cortada no meio ("Chave do pai…"), sem dizer o que fazer.
 */
export interface HuntFailure {
  /** Cabe numa linha do cartão. */
  short: string;
  /** A frase inteira: o que houve e o que fazer. */
  full: string;
  /** Erro de sessão: tentar de novo agora só repete o 401 (e conta como tentativa errada de login). */
  session: boolean;
}

export function describeHuntError(e: unknown): HuntFailure {
  const msg = e instanceof Error ? e.message : typeof e === "string" ? e : "";
  const name = e instanceof Error ? e.name : "";
  if (name === "AuthError" || /unauthorized|chave do painel|sess[ãa]o do painel/i.test(msg)) {
    return {
      short: "sessão do painel expirada",
      full: "A sessão do painel expirou, então a hunt automática não consegue falar com o servidor. Entre de novo no painel; ela volta a calcular sozinha.",
      session: true,
    };
  }
  if (/conta n[ãa]o encontrada|desligada/i.test(msg)) {
    return { short: "conta desligada", full: "A conta está desligada ou não foi encontrada. Ligue a conta para a hunt automática voltar a calcular.", session: false };
  }
  if (/equipado|ficha completa/i.test(msg)) {
    return { short: "sem Pokémon equipado", full: "A conta não tem um Pokémon equipado com ficha completa. Equipe um Pokémon para calcular a melhor hunt.", session: false };
  }
  if (/n[ãa]o respondeu a tempo|failed to fetch|networkerror|load failed/i.test(msg)) {
    return { short: "servidor sem resposta", full: "O servidor do painel não respondeu. A conta fica onde está e o cálculo é tentado de novo em instantes.", session: false };
  }
  const base = msg.trim() || "falha no cálculo";
  return {
    short: base.length > 44 ? `${base.slice(0, 43).trimEnd()}…` : base,
    full: `${base.replace(/[.\s]+$/, "")}. A conta fica onde está e o cálculo é tentado de novo em instantes.`,
    session: false,
  };
}
