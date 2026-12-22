/**
 * Contrato do backend (telemetry.py).
 *   WS   /ws/telemetry  -> { type:"snapshot", ts, accounts: AccountSnapshot[] }
 *   GET  /api/pokemons  -> { ts, pokemons: PokemonRow[] }   (sob demanda; lista grande)
 */
export type AccountStatus = "online" | "paused_cooldown" | "blocked" | "offline";

/** XP acumulado, XP em que o nível atual começou e XP em que o próximo nível começa. */
export interface XpBar {
  atual?: number | null;
  nivel?: number | null;
  proximo?: number | null;
}

export interface ActivePokemon {
  name: string;
  hp: number;
  maxHp: number;
  level?: number | null;
  xp?: XpBar | null;
  looktype?: number | null;
  shiny?: boolean;
}

export interface InventoryItem {
  id: number;
  name: string;
  qty: number;
  category?: string;
  rare?: boolean;
  icon?: string | null;
}

export interface EquippedItem {
  id: number;
  name: string;
  qty: number;
  icon?: string | null;
}

export interface SessionDrop {
  key: string;
  name: string;
  icon: string | null;
  qty: number;
}

export interface SessionInfo {
  startedAt: number | null;
  items: { boss: number; key: number; shinyStone: number; bike: number };
  shinies?: { seen: number; captured: number } | null;
  /** Boss Tokens e fragmentos que caíram na sessão. */
  drops?: SessionDrop[];
  /** true/false se a hunt atual é de Outland; null se não dá para saber. */
  outland?: boolean | null;
}

/** Mapa onde a conta caça; em Outland traz também o nível (tier) e o multiplicador de itens raros. */
export interface MapInfo {
  region: string;
  /** "Kanto", "Hoenn"... ou "Outland 2" quando é Outland. */
  label: string;
  outland: { tier: number; label: string; mult: number } | null;
}

export interface AccountSnapshot {
  id: string;
  nick: string;
  level: number;
  status: AccountStatus;
  state?: string;
  blocked?: { kind: string; detail: string } | null;
  lastReason?: string;
  vip?: boolean;
  /** Tipo do proxy desta conta (socks5, http...), ou null quando ela sai pelo IP desta máquina. Host e senha nunca vêm. */
  proxy?: string | null;
  /** Nome (ou endereço) do proxy em uso agora, e se é o reserva. */
  proxyName?: string | null;
  proxyBackup?: boolean;
  session?: SessionInfo;
  pokemon: ActivePokemon | null;
  xpPerHour: number;
  /** Bônus de XP ativo (VIP, guilda, boost, Twitch, evento): a tag em cima do Pokémon mostra só `trainerPct`. */
  xpBonus?: import("@/lib/xpBonus").XpBonus;
  /** False no 1º minuto da hunt: as taxas ainda estão sendo medidas. */
  ratesReady?: boolean;
  /** A janela do jogo desta conta está aberta no computador. */
  browserOpen?: boolean;
  /** Queda inesperada: o bot já está refazendo a conexão. `until` (ms) marca o fim do aviso de 30 s. */
  reconnect?: { text: string; since: number; until: number } | null;
  /** Problema de reposição em aberto (ex.: sem ouro para a poção). */
  supplyAlert?: string | null;
  /** Modo Auto-Pokédex: alvo atual e quantas espécies faltam. */
  pokedex?: { target: string | null; missing: number; skipped: number } | null;
  /** Modo Bestiário: alvo atual, abates dele, a meta sorteada e quantas espécies faltam. */
  bestiary?: { target: string | null; kills: number; goal: number | null; missing: number; skipped: number } | null;
  /** Passe e Boss automáticos (perfil de atividades). */
  activities?: { pass: boolean; boss: { key: string; done: number; perDay: number } | null } | null;
  /** Barra de XP do treinador (o do Pokémon equipado vem em `pokemon.xp`). */
  xp?: XpBar | null;
  goldPerHour: number;
  hunt?: { slug: string | null; kills: number; minutes: number } | null;
  map?: MapInfo | null;
  /** Estado do Passe de Batalha da conta (null até o jogo mandar). */
  pass?: import("./pass").PassRaw | null;
  huntName?: string | null;
  /** Em combate a conta não troca de hunt: tempo (ms) até poder, e a hunt que está esperando na fila. */
  combatLockMs?: number;
  huntPending?: { slug: string; name: string } | null;
  /** Rota de evolução por nível (null se a conta não tem executor). */
  route?: import("./route").RouteStatus | null;
  /** Opções do jogo que o painel edita: poção por HP e Revive ao desmaiar. */
  automation?: {
    autoPotion: boolean;
    hpLimiar: number | null;
    autoRevive: boolean;
    autoBallAteCapturar: boolean;
    autoBallSemParar: boolean;
    autoVoltarHunt: boolean;
    autoVendaDepot: boolean;
    reviveIds: number[];
  };
  /** Pokémon Foco da conta e o modo da proteção anti-wipe (null = sem Foco). */
  focus?: import("./focus").FocusCard | null;
  /** Modo automático de hunt: sempre a melhor XP, ou a melhor área de Outland. */
  huntMode?: import("./huntMode").HuntModeId;
  /** Muda a cada troca de modo: o painel recalcula o ranking na hora. */
  huntRev?: number;
  /** O que a conta faz no modo automático (já em texto) e se está trocando de alvo. */
  huntStatus?: { text: string; transition: boolean; mode: import("./huntMode").HuntModeId; target: string | null } | null;
  /** Próxima Torre diária da conta (null = servidor antigo). */
  tower?: (import("./towerRaid").TowerNext & { target: number; busy?: boolean; floor?: number | null; done?: number }) | null;
  /** Top Catch: run em andamento (active) e/ou choque de horário com a Torre (conflict). */
  topCatch?: { active: boolean; species: string | null; got: number; caps: number; leftMin: number | null; conflict: string | null; week?: { done: number; total: number }; wait?: string | null } | null;
  /** Compra automática de poção e de ball (liga, mínimo e quantidade por compra). */
  restock?: Record<"potion" | "ball" | "revive", { on: boolean; min: number; qty: number; max: number }>;
  /** Volta à última hunt quando a conta morre ou reseta. */
  returnToHunt?: boolean;
  /** Perfil de Hunt em "Nenhum": a conta não caça. */
  huntOff?: boolean;
  /** Pausa por "Desistir do combate" na janela do jogo: hora (ms) em que a hunt volta. */
  huntPauseUntil?: number | null;
  /** Por que a hunt está em pausa: foi ao Centro Pokémon ou desistiu do combate. */
  huntPauseKind?: "centro" | "desistir" | null;
  /** A Prey que a conta está caçando (null = não está em modo Prey). */
  prey?: { pk: number | null; name: string | null; bonus: "dano" | "defesa" | "captura" | "spawn" | null; stars: number | null; value: number | null; armed?: boolean } | null;
  /** Vendas seguradas pela trava de 70% do mercado. */
  sellAlerts?: import("./sales").SellAlert[];
  gold: number;
  gems: number;
  diamonds?: number;
  potions: number;
  balls: number;
  equipped?: {
    potion: EquippedItem | null;
    ball: EquippedItem | null;
    /** Tudo que dá para equipar (com o estoque da conta): alimenta o seletor do card. */
    options?: { potion: EquippedItem[]; ball: EquippedItem[] };
  };
  /** `p4` = quatro IVs 32; `good` = nota acima de 4 (capturas da sessão). */
  captured?: { session: number; p4?: number; p5?: number; top?: number; good?: number; alert?: number; failed: number; total: number; shiny: number };
  /** Parado no Centro Pokémon (não está caçando nada). */
  inCenter?: boolean;
  inventory?: {
    balls: { id: number; name: string; qty: number; icon?: string | null }[];
    items: InventoryItem[];
    pokedexSpecies: number;
  };
}

export interface SnapshotMessage {
  type: "snapshot";
  ts: number;
  /** Ids das contas, na ordem. Mensagens "delta" só trazem, em `accounts`, as contas que mudaram. */
  order?: string[];
  /** true: cada item de `accounts` leva só o `id` e as chaves que mudaram (junte com o que já tem). */
  delta?: boolean;
  /** Modo economia ligado no servidor (Configurações). */
  economy?: boolean;
  accounts: (AccountSnapshot | (Partial<AccountSnapshot> & { id: string }))[];
}

export interface PokemonRow {
  id: number;
  account: string;
  speciesId: number;
  name: string;
  types: string[];
  level: number;
  shiny: boolean;
  quality: number | null;
  power: number | null;
  grade: number | null;
  slot: number | null;
  /** É o Pokémon principal (o que lidera a equipe). */
  active?: boolean;
  ivTotal: number;
  caughtAt: number | null;
  looktype?: number | null;
  /** Potência (1 a 5). */
  potency?: number | null;
}

export type ConnectionState = "connecting" | "open" | "reconnecting";

/** Resultado de POST /api/sell-depot (shop.sellAllPokemons), por conta. */
export interface SellDepotResult {
  account: string;
  nick: string;
  ok: boolean;
  label?: string;
  qty?: number;
  gained?: number;
  error?: string;
}
