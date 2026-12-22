import type { AccountSnapshot, ConnectionState, SnapshotMessage } from "./types";

/** Gerador de dados falsos (VITE_MOCK=1) para desenvolver a UI sem backend. */
export function startMock(emit: (m: SnapshotMessage) => void, setState: (s: ConnectionState) => void) {
  const D = Math.floor((Date.now() - 10_800_000) / 86_400_000); // dia do passe de hoje (vira à meia-noite de Brasília)
  const names = ["Pikachu", "Charizard", "Gengar", "Snorlax"];
  const statuses: AccountSnapshot["status"][] = ["online", "online", "paused_cooldown", "offline"];
  const accs: AccountSnapshot[] = names.map((p, i) => ({
    id: `acc${i + 1}`,
    nick: `Treinador${i + 1}`,
    level: [2104, 1306, 450, 40][i],
    status: statuses[i],
    pokemon: { name: p, hp: 100, maxHp: 100, level: [565, 487, 333, 21][i], looktype: [60025, 60006, 60094, 60143][i], xp: { atual: 146_290_000_000 + i * 9e9, nivel: 146_121_000_000 + i * 9e9, proximo: 146_334_000_000 + i * 9e9 } },
    xp: { atual: 52_000_000_000 + i * 3e9, nivel: 51_700_000_000 + i * 3e9, proximo: 52_150_000_000 + i * 3e9 },
    pass: [{ ultimo: D - 1, degrau: 6, total: 5, vipAte: 0, ciclos: 0, vipPegos: 0 }, { ultimo: D, degrau: 12, total: 40, vipAte: Date.now() + 9 * 86_400_000, ciclos: 1, vipPegos: 0b11111111111, ultimoVip: D }, { ultimo: D - 3, degrau: 3, total: 3, vipAte: 0, ciclos: 0, vipPegos: 0 }, null][i],
    map: [{ region: "outland", label: "Outland 2", outland: { tier: 2, label: "Outland 2", mult: 1.25 } }, { region: "hoenn", label: "Hoenn", outland: null }, { region: "kanto", label: "Kanto", outland: null }, { region: "outland", label: "Outland 1", outland: { tier: 1, label: "Outland 1", mult: 1 } }][i],
    xpPerHour: 78_000_000 + i * 9_000_000,
    xpBonus: { trainerPct: [138.2, 65, 150, 0][i % 4], pokemonPct: 100, vip: i % 4 !== 3, guildRankPct: 5, guildBoost: i % 4 === 0, twitchPct: i % 4 === 0 ? 25 : 0, eventTrainerPct: i % 4 === 2 ? 10 : 0, eventPokemonPct: 0 },
    goldPerHour: 15_000 + i * 3_000,
    captured: { session: 140 + i * 37, p4: i, p5: i > 1 ? 1 : 0, top: i, good: 20 + i, failed: 3 + i, total: 2_400 + i * 311, shiny: i },
    huntPauseUntil: i === 1 && !location.search.includes("torre") ? Date.now() + 165_000 : null,
    huntPauseKind: i === 1 ? ("centro" as const) : null,
    proxy: i === 2 ? "socks5" : i === 0 ? "http" : null,
    proxyName: i === 2 ? "Proxy 69" : i === 0 ? "Proxy 60" : null,
    proxyBackup: i === 2,
    topCatch: i === 1 && location.search.includes("topcatch") ? { active: true, species: "Zubat", got: 3, caps: 8, leftMin: 41, conflict: null, week: { done: 1, total: 11 } } : i === 0 ? { active: false, species: null, got: 0, caps: 0, leftMin: null, conflict: null, week: { done: 4, total: 11 } } : null,
    prey: i === 0 ? { pk: 19, name: "Rattata", bonus: "captura" as const, stars: 4, value: 8 } : null,
    huntOff: i === 3,
    inCenter: i === 2,
    sellAlerts: i === 2 ? [{ itemId: 1, name: "Fire Stone", price: 100, market: 68_900, moeda: "gold" as const, qty: 12 }] : [],
    gold: 1_200_000 * (i + 1),
    gems: 340 + i * 25,
    potions: 120 - i * 10,
    balls: 500 - i * 40,
    huntMode: i === 0 ? "xp" : i === 1 ? "outland" : "off",
    huntRev: 1,
    huntStatus: i === 0 ? { text: "Caçando Dragonite — Modo: Subir XP (1.250.000 xp/h)", transition: false, mode: "xp", target: "dragonite" }
      : i === 1 ? { text: "Farmando Dragonite, ajustando para caçar Brave A (Farm de Gemas)", transition: true, mode: "outland", target: "out-a" } : null,
    tower: i === 0 && location.search.includes("torre") ? { state: "andamento" as const, at: null, target: 30, busy: true, floor: 7 } : i < 2 ? { state: i === 0 ? "agendada" : "feita", at: new Date().setHours(i === 0 ? 23 : 18, i === 0 ? 33 : 20, 0, 0) + i * 86_400_000, target: i === 0 ? 30 : 10, done: i === 0 ? 0 : 10 } : { state: "off", at: null, target: 10, done: 0 },
    restock: { potion: { on: true, min: 20, qty: 100, max: 100 }, ball: { on: i !== 2, min: 20, qty: 100, max: 100 }, revive: { on: false, min: 5, qty: 20, max: 20 } },
    equipped: {
      potion: { id: 70070, name: ["Golden Potion", "Super Potion", "Hyper Potion", "Potion"][i], qty: 120 - i * 10, icon: "/img/itens/golden-potion.png" },
      ball: { id: 4, name: ["Ultra Ball", "Great Ball", "Poké Ball", "Master Ball"][i], qty: 500 - i * 40, icon: "/assets/site/assets/ui/ball-poke.png" },
    },
    session: {
      startedAt: Date.now() - (3600 + i * 1700) * 1000,
      items: { boss: i, key: 2 + i, shinyStone: i % 2, bike: 1 },
      drops: [
        { key: "bronze", name: "Bronze Boss Token", icon: "https://pokeidle.io/assets/site/assets/items/bronze_boss_token.png", qty: 3 + i },
        { key: "bike", name: "Fragmento de Bicicleta", icon: "https://pokeidle.io/img/itens/fragmento-bicicleta.png", qty: 1 },
        { key: "key", name: "Fragmento de Chave", icon: "https://pokeidle.io/img/itens/fragmento-chave.png", qty: 2 + i },
        { key: "shinyStone", name: "Fragmento de Shiny Stone", icon: "https://pokeidle.io/img/itens/shiny-stone.png", qty: i % 2 },
      ],
    },
    browserOpen: i === 1,
    supplyAlert: i === 2 ? "Sem ouro para comprar Hyper Potion: cada unidade custa 800 e a conta tem 310." : null,
    pokedex: i === 3 ? { target: "Caterpie", missing: 139, skipped: 2 } : null,
    bestiary: i === 1 ? { target: "Caterpie", kills: 18_240, goal: 27_350, missing: 212, skipped: 0 } : null,
    activities: i === 0 ? { pass: true, boss: { key: "suicune", done: 1, perDay: 3 } } : null,
  }));

  // "?huge": números e nomes enormes, para conferir que os cartões não mudam de tamanho.
  if (location.search.includes("huge")) {
    const a = accs[1]!;
    Object.assign(a, { nick: "TreinadorComUmNomeMuitoCompridoDeVerdade", gold: 987_654_321_012_345, gems: 123_456_789, xpPerHour: 9_876_543_210_987, goldPerHour: 8_765_432_109_876, level: 999_999 });
    a.pokemon!.name = "Crabominable Shiny Gigantamax";
    Object.assign(a.captured!, { session: 9_876_543, total: 1_234_567_890, p4: 123_456, shiny: 98_765 });
    a.session!.drops!.forEach((d) => (d.qty = 1_234_567_890));
  }

  const S = "/assets/site/assets";

  // Opções do seletor de poção/bola dos cards + hunt atual de cada conta.
  const POTIONS = [[200, "Small Potion"], [201, "Great Potion"], [202, "Ultra Potion"], [203, "Hyper Potion"], [204, "Ultimate Potion"], [70070, "Golden Potion"]] as const;
  const BALLS = [[1, "Poké Ball"], [2, "Great Ball"], [3, "Super Ball"], [4, "Ultra Ball"], [5, "Beast Ball"]] as const;
  const stock = (i: number, id: number) => (id % 3 === 0 ? 0 : 40 + ((id * 7 + i * 13) % 900));
  accs.forEach((a, i) => {
    const mins = 90 + i * 20;
    a.hunt = { slug: ["bellsprout", "caterpie", "geodude", "magikarp"][i], kills: Math.round((mins / 60) * (780 + i * 65)), minutes: mins };
    a.huntName = ["Bellsprout", "Caterpie", "Geodude", "Magikarp"][i];
    a.equipped!.options = {
      potion: POTIONS.map(([id, name]) => ({ id, name, qty: stock(i, id), icon: `${S}/items/potion.png` })),
      ball: BALLS.map(([id, name]) => ({ id, name, qty: stock(i, id), icon: `${S}/ui/ball-poke.png` })),
    };
  });
  installMockApi(accs);
  // Trava de combate simulada na conta 1: reinicia a cada ~12 s, dura alguns segundos.
  const lockUntil: Record<string, number> = {};
  setInterval(() => {
    lockUntil.acc1 = Date.now() + 4000 + Math.random() * 4000;
  }, 12000);
  lockUntil.acc1 = Date.now() + 6000;
  (window as unknown as { __mockLock: typeof lockUntil }).__mockLock = lockUntil;

  const shared = [
    { id: 70070, name: "Golden Potion", category: "heal", icon: `${S}/items/potion.png` },
    { id: 200, name: "Small Potion", category: "heal", icon: `${S}/markitems/small_potion.png` },
    { id: 70000, name: "Bronze Boss Token", category: "special", rare: true, icon: `${S}/items/bronze_boss_token.png` },
    { id: 70012, name: "Fragmento de Shiny Stone", category: "special", rare: true, icon: "/img/itens/shiny-stone.png" },
  ];
  accs.forEach((a, i) => {
    a.inventory = {
      pokedexSpecies: 200,
      balls: [{ id: 4, name: "Ultra Ball", qty: 500 - i * 40, icon: `${S}/ui/ball-ultra.png` }],
      items: [
        ...shared.filter((_, n) => (n + i) % 3 !== 0).map((it, n) => ({ ...it, qty: 12_000 * (i + 1) + n * 311 })),
        ...(i === 1 ? [{ id: 9001, name: "Item Exclusivo", category: "loot", icon: null, qty: 42 }] : []),
        // Itens do servidor: o nome muda com o idioma escolhido nas Configurações.
        { id: 70080, name: "Bicicleta Comum", category: "special", rare: true, icon: null, qty: 3 + i },
        { id: 70011, name: "Fragmento de Chave", category: "special", rare: true, icon: null, qty: 120 + i * 7 },
        { id: 59194, name: "Fragmento de Z-Move", category: "fragment", icon: "/img/itens/zmove/fragmento.png", qty: 44 + i },
      ],
    };
  });

  setState("open");
  const tick = () => {
    for (const a of accs) {
      if (a.status === "offline") continue;
      const max = a.pokemon!.maxHp;
      a.pokemon!.hp = Math.max(5, Math.min(max, a.pokemon!.hp + Math.round((Math.random() - 0.55) * 20)));
      if (a.status === "online") {
        a.xpPerHour = Math.round(a.xpPerHour * (0.97 + Math.random() * 0.06));
        // XP sobe a cada tick (ritmo acelerado para dar para ver a barra e o "+ganho" andando); o Pokémon passa de nível de vez em quando.
        const gain = Math.round((a.xpPerHour / 3600) * 300);
        if (a.xp && a.xp.atual != null && a.xp.proximo != null) {
          const next = a.xp.atual + gain;
          if (next >= a.xp.proximo) {
            a.level += 1;
            a.xp = { atual: a.xp.proximo, nivel: a.xp.proximo, proximo: a.xp.proximo + 450_000_000 };
          } else a.xp = { ...a.xp, atual: next };
        }
        const px = a.pokemon!.xp;
        if (px && px.atual != null && px.proximo != null) {
          const next = px.atual + Math.round(gain * 0.6);
          if (next >= px.proximo) {
            a.pokemon!.level = (a.pokemon!.level ?? 1) + 1;
            a.pokemon!.xp = { atual: px.proximo, nivel: px.proximo, proximo: px.proximo + 213_000_000 };
          } else a.pokemon!.xp = { ...px, atual: next };
        }
        a.goldPerHour = Math.round(a.goldPerHour * (0.97 + Math.random() * 0.06));
        a.gold += Math.round(a.goldPerHour / 3600);
        if (Math.random() < 0.3) a.balls = Math.max(0, a.balls - 1);
        if (a.hunt) {
          a.hunt = { ...a.hunt, minutes: a.hunt.minutes + 1 / 60, kills: a.hunt.kills + (Math.random() < 0.22 ? 1 : 0) };
        }
      }
    }
    const lock = (window as unknown as { __mockLock?: Record<string, number> }).__mockLock ?? {};
    emit({ type: "snapshot", ts: Date.now(), accounts: accs.map((a) => ({ ...a, pokemon: a.pokemon && { ...a.pokemon }, combatLockMs: Math.max(0, (lock[a.id] ?? 0) - Date.now()) })) });
  };
  tick();
  setInterval(tick, 1000);
}

// ------------------------------------------------------------ chat de mentira (modo de demonstração)
type ChatEvent = { type: string; [k: string]: unknown };
let chatEmit: ((ev: ChatEvent) => void) | null = null;
let chatSeq = 1000;
let lastSendAt = 0;
const pvpAuto = [false, true, false, false];
const mockMsg = (canal: string, de: string, nivel: number | null, text: string, kind = "msg", agoMin = 0, extra: Record<string, unknown> = {}) => ({
  id: ++chatSeq, ts: Date.now() - agoMin * 60_000, canal, de, nivel, cargo: null, guild: null, guildColor: null, ad: null, kind, text, ...extra,
});

// Calculadora da ficha (o exemplo do jogo: Shiny Turtwig Nv 20, nota 6,338; na evolução final, 6,747).
const mockCalc = {
  lendario: false, ivTotal: 153, mercadoMin: 3.5, nota: 6.338, faixa: "poderoso", proxima: { faixa: "mitico", falta: 0.663 }, mercado: true,
  eixos: { iv: 0.29, qualidade: 0.21, potencia: 0, shiny: 0.5 },
  stats: [{ key: "atk", valor: 504, pct: 0.21 }, { key: "hp", valor: 476, pct: 0.19 }, { key: "spDef", valor: 461, pct: 0.19 }, { key: "def", valor: 434, pct: 0.18 }, { key: "speed", valor: 321, pct: 0.13 }, { key: "spAtk", valor: 260, pct: 0.11 }],
  finais: [{ pokeId: 389, name: "Torterra", looktype: 60389, nota: 6.747, faixa: "poderoso", mercado: true }, { pokeId: 3389, name: "Mega Torterra", looktype: 80389, nota: 5.1, faixa: "forte", mercado: false }],
  combate: { mult: 3, potencia: 1, shiny: 3, lendario: null, poderRanking: 118, poderGinasio: 1, nivelGinasio: 20 },
};

export function startMockChat(emit: (ev: ChatEvent) => void) {
  chatEmit = emit;
  const seed = {
    mundo: [
      mockMsg("mundo", "Vanz1n", 539, "brabo, bater em área ajuda mt", "msg", 12, { cargo: "vip", guild: "DL", guildColor: "#4dd0ff" }),
      mockMsg("mundo", "burnato", 4157, "Dúvidas onde farmar? pokeidleguide.io/#hunt Acesse aqui e informe seu pokemon!", "msg", 11, { cargo: "helper", guild: "TFT", guildColor: "#ff9f43" }),
      mockMsg("mundo", "Wakewakee", 1901, "⚔️ Derrotei 31.216 Riolu, ✅ capturei 755, ✨ vi 6 shinys e ✨ capturei 0 shinys!", "msg", 10, { cargo: "compartilhar" }),
      mockMsg("mundo", "Liang", 10, "mostrou o Pokémon Leafeon", "share", 9, { cargo: "compartilhar", pk: { nick: "Liang", id: 5151, label: "Leafeon" } }),
      mockMsg("mundo", "Diule_JR", 1306, "clk", "msg", 9, { guild: "FON", guildColor: "#a3c99a" }),
      mockMsg("mundo", "JalyTorey", 3312, "", "ad", 8, { cargo: "anuncio", ad: { qtd: 1, nome: "Blastoise Nv 80", preco: "450", moeda: "gemas", id: 7 } }),
      mockMsg("mundo", "Benzaquen", 4818, "", "ad", 7, { cargo: "anuncio", ad: { qtd: 1, nome: "Mega Garchomp", preco: "25.999", moeda: "gemas", id: 8888 } }),
      mockMsg("mundo", "Dubas", 2944, "", "ad", 7, { cargo: "anuncio", ad: { qtd: 3, nome: "Rare Candy", preco: "100.000", moeda: "gold", id: 9999 } }),
      mockMsg("mundo", "✨ Shiny", null, "✨ Luskashi33 capturou um Gengar shiny!", "shiny", 5, { cargo: "shiny", pk: { nick: "Luskashi33", id: 4242, label: "Gengar" } }),
      mockMsg("mundo", "🏷️ Tag IDLE", null, "🏷️ O jogador Mhynx resgatou 5 diamantes utilizando a TAG IDLE no Discord, venha receber também!", "msg", 4, { cargo: "anuncio" }),
      mockMsg("mundo", "Noyan", 257, "@Treinador1 saquei, vlw", "msg", 2, { guild: "DL", guildColor: "#4dd0ff" }),
      mockMsg("mundo", "Syfras999", 2110, "@junitsu bora trocar aquela Rare Candy?", "msg", 1),
    ],
    comercio: [mockMsg("comercio", "Dubas", 2944, "vendo Sun Stone 69k cada, chama no privado", "msg", 5), mockMsg("comercio", "Ana", 1200, "compro Leaf Stone até 49k", "msg", 3)],
    duvidas: [mockMsg("duvidas", "Novato", 45, "como eu troco de hunt quando está em combate?", "msg", 7)],
  };
  emit({ type: "init", messages: seed });
  const pool = ["alguém sabe quando abre a próxima raid?", "boa noite, treinadores", "vendi meu Dragonite por 30k", "esse mapa de Outland tá rendendo muito", "compro Revive em quantidade"];
  let n = 0;
  setInterval(() => emit({ type: "chat", msg: mockMsg("mundo", ["Pedro", "Marina", "Kaue"][n % 3], 500 + n * 13, pool[n++ % pool.length]) }), 9000);
}

const MOCK_OPTS = { hunt_slug: "", auto_catch: true, ball_priority: [], auto_potion: true, potion_id: null, potion_restock_threshold: 10, potion_restock_qty: 100, auto_ball_restock: true, ball_id: null, ball_restock_threshold: 10, ball_restock_qty: 100, potion_restock_max: 0, ball_restock_max: 0, auto_revive_restock: false, revive_restock_threshold: 5, revive_restock_max: 20 };
const mockOpts: Record<number, typeof MOCK_OPTS> = {};
const mockCap = { mode: "all", species: [] as string[] };
const mockAlerts = { on: false, species: [] as string[], p4: false, shiny: false, minGrade: null as number | null };
const mockSell: { on: boolean; rules: unknown[] } = { on: false, rules: [] };
/** Agenda da Prey por conta (modo demonstração): horários em minutos desde as 18:00. */
const mockPreySchedule: Record<number, { armed: boolean; windows: { from: number; to: number }[]; noTopCatch: boolean; noTower: boolean; card: number | null }> = {};
const preyScheduleOf = (n: number) => (mockPreySchedule[n] ??= { armed: false, windows: [{ from: 360, to: 480 }], noTopCatch: true, noTower: false, card: null });
let mockPreyAreas: string[] = [];
let mockLayout: { order: string[]; breaks: string[] } = { order: [], breaks: [] };
const mockTopCatch = { on: true, species: ["Pidgey", "Rattata", "Zubat"], start: "11:29", end: "12:31", durMin: 30, durMax: 90, capMin: 5, capMax: 10, maxDeaths: 3, scheduleMode: "window", until: 600, rateUnit: "min", rateMin: 0, missing: false };
const mockBoss = () => ({ on: false, order: ["reviver", "curar", "aoe"], revive: { slots: [], order: [1, 2, 3, 4, 5] }, heal: { slots: [1, 2, 3, 4, 5], pct: 100 }, aoe: { slots: [], order: [1, 2, 3, 4, 5], limit: 5 } });
const mockTower = { raid: false, tower: false, target: 10, hour: 18, minute: 20, jitter: 0, keepRaidToken: true, onShortage: "skip", maxTokenPrice: 0 };
const mockEvolve = { on: false, minPotency: 0, includeTeam: false, buyStones: false, maxStonePrice: 0 };
const mockHuntMode: Record<string, { mode: "off" | "xp" | "outland"; maxDeaths: number }> = {};
const mockProfiles: { id: number; name: string; summary: string }[] = [
  { id: 1, name: "Farm XP", summary: "hunt onix · poção até 40% HP · Revive · rota (3)" },
  { id: 2, name: "Farm Gemas Outland", summary: "hunt lapras · venda automática" },
];
const mockActive: Record<string, number> = { acc1: 1 };
const mockFocus: Record<string, { focusId: number | null; mode: string }> = {};

/** Simula as rotas de ação do backend (equipar, caçar, mapa) para o modo de dados falsos. */
function installMockApi(accs: AccountSnapshot[]) {
  const routes: Record<number, { enabled: boolean; returnToHunt: boolean; steps: { id: number; level: number; slug: string; done: boolean }[] }> = {};
  const SPECIES = [
    ["Bellsprout", ["GRASS", "POISON"], 69], ["Caterpie", ["BUG"], 10], ["Geodude", ["ROCK", "GROUND"], 74], ["Magikarp", ["WATER"], 129],
    ["Oddish", ["GRASS", "POISON"], 43], ["Paras", ["BUG", "GRASS"], 46], ["Pidgey", ["NORMAL", "FLYING"], 16], ["Poliwag", ["WATER"], 60],
    ["Rattata", ["NORMAL"], 19], ["Weedle", ["BUG", "POISON"], 13], ["Abra", ["PSYCHIC"], 63], ["Diglett", ["GROUND"], 50],
    ["Goldeen", ["WATER"], 118], ["Horsea", ["WATER"], 116], ["Krabby", ["WATER"], 98], ["Slowpoke", ["WATER", "PSYCHIC"], 79],
  ] as const;
  const creatures: Record<string, unknown> = {};
  SPECIES.forEach(([n, t, id]) => (creatures[String(id)] = { n, t, l: [{ n: "Leaf Stone", p: 0.2, i: "/assets/site/assets/items/leaf_stone.gif" }, { n: "Fire Stone", p: 0.35, i: "/assets/site/assets/items/fire_stone.gif" }, { n: "Boss Token", p: 0.01, i: "/img/itens/boss-token.png", r: true }], lk: 25 + id }));
  const regions: [string, number][] = [["kanto", 1], ["outland", 150], ["johto", 200], ["hoenn", 500], ["sinnoh", 1000], ["unova", 5000]];
  const hunts = regions.flatMap(([area, base], r) =>
    SPECIES.map(([n, , id], k) => ({
      slug: k < 4 && r === 0 ? n.toLowerCase() : `${area}-${n.toLowerCase()}`,
      nome: r === 1 ? `Brave ${n}` : n, area: area === "kanto" || area === "outland" ? area : "orre", regiao: area, nivel: base + k * 10, totalSpawns: 15, looktype: null,
      especies: [{ pokeId: id, nome: n, pontos: 15 }],
    })),
  );
  const mockSettings = { ws_url: "wss://pokeidle.io", report_hour: 0, report_tz: "America/Sao_Paulo", public_url: "", hasWebhook: true, webhookHint: "abc…", alert_sell: true, alert_sell_pct: 30, alert_sold: true, external_login_wait_min: 5, surrender_pause_min: 3, economy_mode: false, defaultWsUrl: "wss://pokeidle.io" };
  const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status, headers: { "content-type": "application/json" } });
  const real = window.fetch.bind(window);
  let realHunts: Promise<unknown[]> | null = null;
  let mockSaleEnabled = true;
  const mockSaleActive: Record<string, number> = { acc1: 1 };
  let mockArb = { on: false, accounts: [1], reserveGold: 2_000_000, maxQty: 10, feePct: 5 as number | null, deals: [{ itemId: 70014, period: "24h", buyUpTo: 4_000_000, sellFor: 4_800_000 }] };
  const mockArbLog = [{ ts: Date.now() - 120_000, text: "Treinador1: comprei 3× Boss Token por 12.000.000 ouro. Lucro líquido esperado: 1.680.000 ouro (14%) já descontando a taxa de 5%." }, { ts: Date.now() - 118_000, text: "Treinador1: anunciei 3× Boss Token a 4.800.000 ouro cada." }];
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const path = new URL(url, location.href).pathname;
    const wait = () => new Promise((r) => setTimeout(r, 350));
    const mockForm = {
      potion: { use: true, id: null, hp: 40, buy: true, min: 20, max: 200 },
      revive: { use: true, protect: "revive", buy: false, min: 5, max: 20 },
      ball: { id: 4, buy: true, min: 20, max: 200, mode: "bot" },
      keepPlaying: true,
      hunt: { mode: "xp", species: "", drop: "", maxDeaths: 1, bestiaryMin: 25_000, bestiaryMax: 30_000, regions: ["kanto", "johto", "outland"] },
    };
    const teamM = path.match(/^\/api\/accounts\/(\d+)\/(team|lead)$/);
    if (teamM) {
      const a = accs[Number(teamM[1]) - 1];
      if (teamM[2] === "lead") {
        await wait();
        return json({ ok: true });
      }
      const mates: [string, number, number][] = [["Dragonite", 410, 60149], ["Gengar", 388, 60094], ["Lapras", 120, 60131], ["Mewtwo", 2600, 60150]];
      return json({
        team: [
          { id: 1, name: a?.pokemon?.name ?? "Pikachu", level: a?.pokemon?.level ?? 1, hp: 100, maxHp: 100, shiny: false, looktype: a?.pokemon?.looktype ?? 60025, active: true, usable: true },
          ...mates.map(([name, level, looktype], k) => ({ id: k + 2, name, level, hp: k === 2 ? 0 : 100, maxHp: 100, shiny: k === 0, looktype, active: false, usable: level <= (a?.level ?? 0) + 5 })),
        ],
      });
    }
    if (path === "/api/activities/profiles" && (!init?.method || init.method === "GET")) {
      const data = {
        tower: { on: true, target: 30, hour: 18, minute: 30, jitter: 10, onShortage: "buy", maxTokenPrice: 60_000, choices: { chefe: ["cura"], comum: ["dano"] }, smart: false, boss: { on: true, order: ["reviver", "curar", "aoe"], revive: { slots: [2, 1, 3, 4], order: [2, 1, 3, 4, 5] }, heal: { slots: [1, 2, 3, 4, 5], pct: 50 }, aoe: { slots: [1, 3, 2, 5, 4], order: [1, 3, 2, 5, 4], limit: 3 } } },
        topCatch: { on: true, species: ["Pidgey", "Rattata", "Zubat"], start: "11:29", end: "12:31", durMin: 30, durMax: 90, capMin: 5, capMax: 10, maxDeaths: 3, scheduleMode: "window", until: 600, rateUnit: "min", rateMin: 0 },
        raid: { on: true, keepToken: true },
        boss: { on: true, key: "suicune", perDay: 3, keepTokens: 2, buyRevive: false },
        pass: { on: true },
        pvp: { on: false },
      };
      return json({ profiles: [{ id: 1, name: "Rotina diária", summary: "Torre 30 · Raid · Boss 3×/dia · Passe", data }], active: { acc1: 1 }, custom: ["acc2"], default: data, targets: [10, 20, 30, 40, 50], towerOptions: ["dano", "cura", "reviver", "aoe"], bosses: [{ key: "suicune", name: "Suicune", level: 100 }, { key: "raikou", name: "Raikou", level: 100 }] });
    }
    if (path.startsWith("/api/activities/") || /\/activity-profile$/.test(path)) return json({ ok: true });
    if (path === "/api/dashboard/layout") {
      if (init?.method === "PUT") mockLayout = JSON.parse(String(init.body));
      return json(mockLayout);
    }
    const catalog0 = [{ id: 70013, minGold: 9_000_000 }, { id: 70014, minGold: 4_000_000 }, { id: 70011, minGold: 11_000_000 }, { id: 23, minGold: 2_000_000 }];
    if (path === "/api/market/arbitrage") {
      if (init?.method === "PUT") {
        mockArb = JSON.parse(String(init.body));
        return json({ ok: true, config: mockArb, log: mockArbLog });
      }
      const catalog = [{ id: 70013, name: "Fragmento de Bicicleta", icon: null, minGold: 9_000_000 }, { id: 70014, name: "Boss Token", icon: null, minGold: 4_000_000 }, { id: 70011, name: "Fragmento de Chave", icon: null, minGold: 11_000_000 }, { id: 23, name: "Cocoon Stone", icon: null, minGold: 2_000_000 }];
      return json({ ts: Date.now(), catalog, detectedFee: 5, accounts: accs.slice(0, 3).map((a, k) => ({ id: k + 1, nick: a.nick, gold: a.gold ?? 0, online: true })), config: mockArb, log: mockArbLog });
    }
    if (path === "/api/market/arbitrage/quote") {
      const q = new URL(url, "http://x").searchParams;
      const base = catalog0.find((c) => c.id === Number(q.get("itemId")))?.minGold ?? 1_000_000;
      return json({ itemId: Number(q.get("itemId")), period: q.get("period"), retained: { price: Math.round(base * 0.8), qty: 2 }, available: { price: base, qty: 5 }, avg: { avg: base * 1.15, sales: 18, dropped: 2 } });
    }
    if (path === "/api/profiles/options")
      return json({ species: SPECIES.map(([n]) => n), drops: ["Leaf Stone", "Small Stone", "Strange Pheromone"], potions: [{ id: 200, name: "Small Potion" }, { id: 201, name: "Great Potion" }, { id: 202, name: "Hyper Potion" }, { id: 204, name: "Ultra Potion" }], balls: [{ id: 1, name: "Poké Ball", icon: "/assets/site/assets/ui/ball-poke.png" }, { id: 2, name: "Great Ball", icon: "/assets/site/assets/ui/ball-great.png" }, { id: 4, name: "Ultra Ball", icon: "/assets/site/assets/ui/ball-ultra.png" }], revives: [{ id: 205, name: "Revive" }, { id: 206, name: "Max Revive" }], regions: [["kanto", "Kanto"], ["outland", "Outland"], ["johto", "Johto"], ["hoenn", "Hoenn"], ["sinnoh", "Sinnoh"], ["unova", "Unova"], ["kalos", "Kalos"], ["alola", "Alola"], ["galar", "Galar"], ["paldea", "Paldea"], ["orre", "Orre"]].map(([id, label]) => ({ id, label })), defaults: mockForm });
    const read = path.match(/^\/api\/profiles\/(\d+)$/);
    if (read && (!init?.method || init.method === "GET")) {
      const p = mockProfiles.find((x) => x.id === Number(read[1]));
      return p ? json({ ...p, form: mockForm }) : json({ error: "perfil não encontrado" }, 404);
    }
    if (/\/captured-listed$/.test(path)) return json({ items: [{ id: 1, speciesId: 147, name: "Dratini", grade: 4.6, shiny: false, ts: Date.now() }, { id: 2, speciesId: 16, name: "Pidgey", grade: 4.1, shiny: true, ts: Date.now() }] });
    if (/\/top-catch$/.test(path)) {
      if (init?.method === "PUT") Object.assign(mockTopCatch, JSON.parse(String(init.body)));
      return json({ ...mockTopCatch, conflict: null, running: false, week: { done: 4, total: 11 }, pending: [{ id: 25, name: "Pikachu" }, { id: 74, name: "Geodude" }, { id: 66, name: "Machop" }, { id: 92, name: "Gastly" }, { id: 133, name: "Eevee" }, { id: 143, name: "Snorlax" }, { id: 147, name: "Dratini" }], log: [{ ts: Date.now() - 30000, text: "Alvo: Pikachu (ainda sem taxa medida)." }], rates: [{ name: "Zubat", perMin: 14.5, hunt: "zubat" }, { name: "Pidgey", perMin: null, hunt: "pidgey" }] });
    }
    if (path === "/api/top-catch/species") {
      const names = ["Pidgey", "Rattata", "Zubat", "Pikachu", "Geodude", "Machop", "Gastly", "Eevee", "Snorlax", "Dratini", "Magikarp", "Psyduck"];
      return json({ species: names.map((name, k) => ({ id: [16, 19, 41, 25, 74, 66, 92, 133, 143, 147, 129, 54][k], name, level: 5 + k * 12 })) });
    }
    const preyM = path.match(/^\/api\/accounts\/(\d+)\/(prey(\/(roll|choose|hunt|schedule|launch|area))?|hunt-pause\/resume|market-sell\/confirm)$/);
    if (preyM) {
      const a = accs[Number(preyM[1]) - 1];
      if (preyM[2] === "hunt-pause/resume") {
        if (a) a.huntPauseUntil = null;
        return json({ ok: true });
      }
      if (preyM[2] === "market-sell/confirm") {
        if (a) a.sellAlerts = [];
        return json({ ok: true });
      }
      const hunt = (name: string, level: number) => ({ slug: name.toLowerCase(), name, level, allowed: level <= (a?.level ?? 0) });
      const card = { regions: ["Kanto", "Hoenn", "Sinnoh"], pk: 19, name: "Rattata", bonus: "captura" as const, stars: 4, value: 8, options: SPECIES.slice(0, 9).map(([n, , id], k) => ({ id, name: n, hunt: hunt(n, 10 + k * 40), areas: k % 2 ? ["hoenn"] : ["kanto"] })), areas: mockPreyAreas, rollCost: { pokemon: 1_000_000, bonus: 2_000_000, estrelas: 1_000_000 }, hunt: hunt("Rattata", 20) };
      if (preyM[2] === "prey/hunt" && a) a.prey = init?.method === "DELETE" ? null : { pk: 19, name: "Rattata", bonus: "captura", stars: 4, value: 8 };
      const sched = preyScheduleOf(Number(preyM[1]));
      if (preyM[2] === "prey/area") mockPreyAreas = JSON.parse(String(init?.body)).areas;
      if (preyM[2] === "prey/schedule" && init?.method === "PUT") {
        const b = JSON.parse(String(init.body));
        sched.windows = (b.windows ?? []).map((w: { from?: number; start?: number; to: number }) => ({ from: w.from ?? w.start ?? 0, to: w.to }));
        sched.noTopCatch = !!b.noTopCatch;
        sched.noTower = !!b.noTower;
      }
      if (preyM[2] === "prey/launch") {
        sched.armed = init?.method !== "DELETE";
        if (a) a.prey = sched.armed ? { pk: 19, name: "Rattata", bonus: "captura", stars: 4, value: 8, armed: true } : null;
      }
      const cycleStart = new Date().setHours(18, 0, 0, 0) - (new Date().getHours() < 18 ? 86_400_000 : 0);
      const cycleMinute = Math.floor((Date.now() - cycleStart) / 60_000);
      return json({ ok: true, prey: {
        schedule: { ...sched, inWindow: sched.armed && sched.windows.some((w) => cycleMinute >= w.from && cycleMinute < w.to), cycleMinute, cycleStart }, maps: ["Kanto", "Johto", "Hoenn", "Sinnoh", "Unova", "Kalos", "Alola", "Galar", "Paldea"].map((label) => ({ id: label.toLowerCase(), label })), day: new Date().toISOString().slice(0, 10), resetsAt: Date.now() + 5 * 3_600_000 + 754_000, unlocked: 1, gold: 5_300_000, bonusTable: { dano: [10, 20, 30, 40, 50], defesa: [10, 20, 30, 40, 50], captura: [2, 4, 6, 8, 10], spawn: [1, 2, 3, 4, 5] }, cards: [card, null], hunting: { on: !!a?.prey, card: 0, back: true }, holding: null } });
    }
    if (path === "/api/sales/catalog") {
      const item = (id: number, name: string, category: string, file: string, gold: number | null, orb: number | null, stock: number) => ({ id, name, category, groups: [...(id < 5 ? ["dashboard"] : []), ...(category === "stones" ? ["stones"] : []), ...(/fragmento/i.test(name) ? ["fragments"] : []), ...(/token/i.test(name) ? ["tokens"] : []), ...(gold || orb ? ["market"] : []), ...(category !== "stones" && id >= 9 ? ["other"] : [])], icon: `https://pokeidle.io/assets/site/assets/items/${file}.png`, gold, orb, stock, minGold: gold && Math.round(gold * 0.97), minOrb: orb, listed: id % 3 === 0 ? 4 : 0, accounts: stock > 0 ? [{ id: 1, nick: "Treinador1", stock: Math.ceil(stock / 2), listed: 0 }, { id: 2, nick: "Treinador2", stock: Math.floor(stock / 2), listed: id % 3 === 0 ? 4 : 0 }] : [], avgs: { "24h": { gold: gold && Math.round(gold * 0.98), orb }, "3d": { gold: gold && Math.round(gold * 0.96), orb }, "7d": { gold, orb } } });
      return json({
        pricesOk: true,
        categories: [{ id: "stones", label: "Pedras elementais" }, { id: "tokens", label: "Boss Tokens" }, { id: "fragments", label: "Fragmentos" }, { id: "rare", label: "Itens raros" }, { id: "other", label: "Outros itens" }],
        items: [
          item(1, "Fire Stone", "stones", "fire_stone", 68900, 12, 54),
          item(2, "Leaf Stone", "stones", "leaf_stone", 41200, 8, 17),
          item(3, "Thunder Stone", "stones", "thunder_stone", 73500, 14, 0),
          item(4, "Water Stone", "stones", "water_stone", 39800, null, 102),
          item(5, "Moon Stone", "stones", "moon_stone", 91000, 19, 3),
          item(6, "Bronze Boss Token", "tokens", "bronze_boss_token", 250000, 45, 23),
          item(7, "Fragmento de Chave", "fragments", "bronze_boss_token", 4_100_000, 30, 4),
          item(8, "Fragmento de Mega Stone", "fragments", "bronze_boss_token", 2_900_000, 22, 0),
          item(9, "Bat Wing", "other", "bat_wing", 900, null, 310),
        ],
      });
    }
    const switchP = path.match(/^\/api\/sales\/profiles\/\d+\/enabled$/);
    if (switchP) {
      mockSaleEnabled = JSON.parse(String(init?.body ?? "{}")).on !== false;
      return json({ ok: true, profile: { id: 1, name: "Venda rápida 99%", rules: [], enabled: mockSaleEnabled } });
    }
    if (path.startsWith("/api/sales/profiles"))
      return json({
        ok: true,
        profile: { id: 1, name: "Venda rápida 99%", rules: [] },
        profiles: [{ id: 1, name: "Venda rápida 99% + Tokens em Gemas", enabled: mockSaleEnabled, rules: [{ itemId: 1, strategy: "market_pct", value: 99, reserve: 0, minPrice: 0, moeda: "gold" }, { itemId: 6, strategy: "fixed", value: 45, reserve: 10, minPrice: 0, moeda: "orb" }] }],
        active: mockSaleActive,
        custom: [],
      });
    const saleP = path.match(/^\/api\/accounts\/(\d+)\/sale-profile$/);
    if (saleP && init?.method === "POST") {
      await wait();
      mockSaleActive[`acc${saleP[1]}`] = JSON.parse(String(init.body)).profileId;
      return json({ ok: true });
    }
    if (path === "/api/profiles") {
      if (init?.method === "POST") {
        const b = JSON.parse(String(init.body));
        const p = { id: mockProfiles.length + 1, name: b.name, summary: "hunt onix · poção até 40% HP · Revive" };
        mockProfiles.push(p);
        return json({ ok: true, profile: p });
      }
      return json({ profiles: mockProfiles, active: mockActive, max: 20 });
    }
    const prof = path.match(/^\/api\/profiles\/(\d+)$/);
    if (prof) {
      const i = mockProfiles.findIndex((p) => p.id === Number(prof[1]));
      if (init?.method === "DELETE") mockProfiles.splice(i, 1);
      else if (init?.method === "PATCH") mockProfiles[i].name = JSON.parse(String(init.body)).name;
      return json({ ok: true });
    }
    const applyP = path.match(/^\/api\/accounts\/(\d+)\/profile$/);
    if (applyP && init?.method === "POST") {
      await wait();
      mockActive[`acc${applyP[1]}`] = JSON.parse(String(init.body)).profileId;
      return json({ ok: true, restart: true, warnings: [] });
    }
    if (/^\/api\/accounts\/\d+\/capture-filter$/.test(path)) {
      if (init?.method === "PUT") Object.assign(mockCap, JSON.parse(String(init.body)));
      return json({ ...mockCap, suggestions: ["Dratini", "Pidgey", "Pikachu", "Rattata", "Charmander", "Eevee"] });
    }
    if (/^\/api\/accounts\/\d+\/capture-alerts$/.test(path)) {
      if (init?.method === "PUT") {
        const b = JSON.parse(String(init.body));
        const g = String(b.minGrade ?? "").trim().replace(",", ".");
        if (b.on && !b.species.length && !b.p4 && !b.shiny && !g) return json({ error: "Marque ao menos um critério (espécie, Shiny, P4+ ou nota) para ligar o aviso." }, 400);
        Object.assign(mockAlerts, { on: b.on, species: b.species, p4: b.p4, shiny: b.shiny, minGrade: g ? Number(g) : null });
      }
      return json({ ...mockAlerts, suggestions: ["Dratini", "Pidgey", "Pikachu", "Rattata", "Charmander", "Eevee", "Mew", "Dragonair"] });
    }
    if (/^\/api\/accounts\/\d+\/market-sell$/.test(path)) {
      if (init?.method === "PUT") Object.assign(mockSell, JSON.parse(String(init.body)));
      return json({ ...mockSell, log: mockSell.on ? [{ ts: Date.now() - 30000, text: "Anunciei 40× Sun Stone a 68999 cada (reserva 10)." }] : [] });
    }
    const hm = path.match(/^\/api\/accounts\/(\d+)\/hunt-mode$/);
    if (hm) {
      const cur = (mockHuntMode[hm[1]] ??= { mode: "off", maxDeaths: 1 });
      if (init?.method === "PUT") {
        Object.assign(cur, JSON.parse(String(init.body)));
        const acc = accs.find((a) => a.id === `acc${hm[1]}`);
        if (acc) {
          acc.huntMode = cur.mode;
          acc.huntRev = (acc.huntRev ?? 0) + 1;
          acc.huntStatus = cur.mode === "off" ? null : cur.mode === "outland"
            ? { text: "Farmando Dragonite, ajustando para caçar Brave A (Farm de Gemas)", transition: true, mode: cur.mode, target: "out-a" }
            : { text: `Caçando Dragonite — Modo: ${cur.mode === "xp" ? "Subir XP (1.250.000 xp/h)" : "Farmar Ouro"}`, transition: false, mode: cur.mode, target: "dragonite" };
        }
      }
      return json({ ...cur, last: null, log: cur.mode === "off" ? [] : [{ ts: Date.now() - 45000, text: "Modo XP: indo para Dragonite (+23% XP/h)." }] });
    }
    const game = path.match(/^\/api\/accounts\/(\d+)\/(open|close)-game$/);
    if (game) {
      const acc = accs.find((a) => a.id === `acc${game[1]}`);
      if (acc) acc.browserOpen = game[2] === "open";
      return json({ ok: true, closed: true });
    }
    if (path === "/api/item-holdings") {
      const row = (id: number, nick: string, inventory: number, listed: number, guarded: number) => {
        const surplus = Math.max(0, inventory - guarded);
        return { id, nick, online: true, inventory, listed, listedKnown: true, total: inventory + listed, guarded: Math.min(inventory, guarded), saleReserve: guarded, activityKeep: 0, surplus, reason: surplus ? "pausa de 30 min entre anúncios do mesmo item: anuncio de novo em cerca de 18 min" : null };
      };
      const accounts = [row(1, "Treinador1", 2, 6, 2), row(2, "Treinador2", 10, 23, 6)];
      const sum = (k: "inventory" | "listed" | "total" | "guarded") => accounts.reduce((s, a) => s + a[k], 0);
      return json({ item: { id: 70000, name: "Bronze Boss Token" }, accounts, totals: { inventory: sum("inventory"), listed: sum("listed"), total: sum("total"), guarded: sum("guarded") } });
    }
    if (path === "/api/item-log") {
      const now = Math.floor(Date.now() / 1000);
      const labels = { drop: "Dropou de abate", anunciado: "Anunciado no Market", vendido: "Vendido", retornou: "Voltou da loja (não vendeu)", comprado: "Comprado no Market", outro: "Entrou sem abate" };
      const row = (id: number, ago: number, kind: string, qty: number, name: string, text: string, nick = "Treinador1") => ({ id, ts: now - ago, accountId: 1, nick, kind, itemId: 70000, name, qty, text });
      return json({ labels, entries: [
        row(7, 120, "retornou", 2, "Bronze Boss Token", "voltou da loja: o anúncio acabou sem vender"),
        row(6, 3300, "vendido", 1, "Bronze Boss Token", "vendido por 48.000 Gold"),
        row(5, 7200, "anunciado", 3, "Bronze Boss Token", "anunciado a 48000 Gold cada"),
        row(4, 7260, "drop", 1, "Bronze Boss Token", "dropou de um abate"),
        row(3, 9000, "drop", 1, "Fragmento de Shiny Stone", "dropou de um abate"),
        row(2, 15000, "comprado", 2, "Bronze Boss Token", "entrou por compra no Market"),
        row(1, 20000, "drop", 1, "Fragmento de Chave", "dropou de um abate"),
      ] });
    }
    if (path === "/api/core") return json({ version: "6.10.18", supported: true, pending: location.search.includes("update") ? ["demo.zip"] : [], restartNeeded: false, ui: "demo", newVersion: location.search.includes("update") ? "4.1.0" : null });
    if (path === "/api/core/update") return json({ applied: [], version: "6.10.18", restarting: false, message: "Tela recarregada. As contas continuam conectadas." });
    if (path === "/api/logs") {
      const ev = (s: number, nick: string, account: string, source: string, text: string) => ({ ts: Date.now() - s * 1000, nick, account, source, text });
      const a = accs[0], b = accs[1] ?? accs[0];
      return json({
        events: [
          ev(12, a.nick, a.id, "Hunt automática", "Modo XP: indo para Dragonite (+23% XP/h)."),
          ev(95, b.nick, b.id, "Torre e Raid", "Comprei 2 Boss Token a 48000 de ouro cada para a Torre."),
          ev(240, a.nick, a.id, "Auto-evolução", "Evoluindo Pidgey → Pidgeotto (Feather Stone)."),
          ev(610, b.nick, b.id, "Venda no Market", "Anunciei 3× Boss Fragment a 39 Gemas cada (reserva 10)."),
          ev(900, a.nick, a.id, "Anti-wipe", "O Foco morreu: voltando ao Center."),
        ],
      });
    }
    if (/^\/api\/accounts\/\d+\/tower-raid\/copy$/.test(path)) return json({ ok: true });
    if (/^\/api\/accounts\/\d+\/tower-raid$/.test(path)) {
      if (init?.method === "PUT") {
        const sent = JSON.parse(String(init.body));
        if (sent.bossBlocks) sent.bossBlocks = { ...(mockTower as any).bossBlocks, ...sent.bossBlocks };
        Object.assign(mockTower, sent);
        const at = new Date().setHours(mockTower.hour, mockTower.minute, 0, 0);
        for (const acc of accs) acc.tower = { state: mockTower.tower ? "agendada" : "off", at: at < Date.now() ? at + 86_400_000 : at, target: mockTower.target };
      }
      const towerBlocks = Object.fromEntries(Array.from({ length: mockTower.target / 10 }, (_, i) => [String((i + 1) * 10), (mockTower as any).bossBlocks?.[String((i + 1) * 10)] ?? mockBoss()]));
      return json({ strategy: null, floors: {}, choices: { chefe: ["cura"], comum: ["dano"] }, smart: false, ...mockTower, bossBlocks: towerBlocks, targets: {}, frames: { reviver: "pokemonId" }, options: [{ id: "dano", seen: false }, { id: "cura", seen: false }, { id: "reviver", seen: true }, { id: "aoe", seen: true }],
        team: [{ id: 1, name: "Tyranitar", level: 90, hp: 100, maxHp: 100, slot: 1, speciesId: 248, types: ["ROCK", "DARK"] }, { id: 2, name: "Enraged Typhlosion", level: 95, hp: 0, maxHp: 100, slot: 2, speciesId: 157, types: ["FIRE"] }, { id: 3, name: "Blastoise", level: 92, hp: 60, maxHp: 100, slot: 3, speciesId: 9, types: ["WATER"] }, { id: 4, name: "Gengar", level: 90, hp: 100, maxHp: 100, slot: 4, speciesId: 94, types: ["GHOST", "POISON"] }],
        tokens: 21, busy: false, log: mockTower.tower ? [{ ts: Date.now() - 60000, text: "Entrando na Torre até o andar 30 (custo 3 token)." }, { ts: Date.now() - 40000, text: "Andar 10 limpo: escolhi cura." }] : [] });
    }
    if (/^\/api\/accounts\/\d+\/evolve$/.test(path)) {
      if (init?.method === "PUT") Object.assign(mockEvolve, JSON.parse(String(init.body)));
      return json({ ...mockEvolve, log: mockEvolve.on ? [{ ts: Date.now() - 20000, text: "Evoluindo Pidgey → Pidgeotto (Feather Stone)." }, { ts: Date.now() - 9000, text: "2 Pokémon prontos para evoluir, mas faltam Sun Stone." }] : [] });
    }
    const fm = path.match(/^\/api\/accounts\/(\d+)\/focus$/);
    if (fm) {
      const acc = accs.find((a) => a.id === `acc${fm[1]}`);
      const team = [
        { id: 1, name: "Charizard", level: 100, hp: 400, maxHp: 500, shiny: false, looktype: acc?.pokemon?.looktype ?? null },
        { id: 2, name: "Rattata", level: 5, hp: 20, maxHp: 20, shiny: false, looktype: null },
      ];
      if (init?.method === "PUT") {
        const b = JSON.parse(String(init.body));
        const f = team.find((t) => t.id === b.focusId);
        mockFocus[fm[1]] = { focusId: b.focusId, mode: b.mode };
        if (acc) acc.focus = f ? { ...f, inTeam: true, mode: b.mode, state: "idle" } : null;
        return json({ ok: true });
      }
      const cur = mockFocus[fm[1]] ?? { focusId: null, mode: "off" };
      return json({ ...cur, team, state: "idle", log: cur.focusId ? [{ ts: Date.now() / 1000 - 30, text: "O Foco morreu: voltando ao Center." }, { ts: Date.now() / 1000 - 20, text: "Chegou ao Center: curando o time." }, { ts: Date.now() / 1000 - 8, text: "Time curado: voltando para a hunt onix." }] : [] });
    }
    const sell = path.match(/^\/api\/accounts\/(\d+)\/auto-sell$/);
    if (sell && init?.method === "POST") {
      const acc = accs.find((a) => a.id === `acc${sell[1]}`);
      if (acc?.automation) acc.automation = { ...acc.automation, autoVendaDepot: JSON.parse(String(init.body)).on };
      return json({ ok: true });
    }
    if (/^\/api\/accounts\/\d+\/center$/.test(path) && init?.method === "POST") return json({ ok: true });
    const rm = path.match(/^\/api\/accounts\/(\d+)\/(route|automation|return-to-hunt)(\/copy)?$/);
    if (rm) {
      // Rotas de evolução, poção por HP, Revive e voltar à hunt (estado só na memória, para testar a aba Rotas).
      const n = Number(rm[1]);
      const acc = accs.find((x) => x.id === `acc${n}`);
      const r = (routes[n] ??= { enabled: false, returnToHunt: false, steps: [] });
      const body = init?.body ? JSON.parse(String(init.body)) : {};
      const level = acc?.pokemon?.level ?? 0;
      const sync = () => {
        if (!acc) return;
        const nx = r.steps.find((x) => !x.done);
        acc.route = { enabled: r.enabled, blocked: null, next: nx ? { level: nx.level, slug: nx.slug, remaining: Math.max(0, nx.level - level) } : null };
        acc.returnToHunt = r.returnToHunt;
      };
      await wait();
      if (rm[2] === "automation" && acc) {
        acc.automation = { autoPotion: true, hpLimiar: 0.4, autoRevive: false, autoBallAteCapturar: false, autoBallSemParar: true, autoVoltarHunt: false, autoVendaDepot: false, ...acc.automation, ...body };
        if (body.autoBallAteCapturar) acc.automation!.autoBallSemParar = false;
        if (body.autoBallSemParar) acc.automation!.autoBallAteCapturar = false;
        return json({ ok: true, sent: Object.keys(body) });
      }
      if (rm[2] === "return-to-hunt") {
        r.returnToHunt = !!body.on;
        sync();
        return json({ ok: true, on: r.returnToHunt });
      }
      if (rm[3]) {
        for (const t of body.targets as number[]) routes[t] = { ...(routes[t] ?? { enabled: false, returnToHunt: false }), steps: r.steps.map((x) => ({ ...x, done: false })) };
        return json({ ok: true, copied: (body.targets as number[]).length });
      }
      if (init?.method === "PUT") {
        r.enabled = !!body.enabled;
        r.steps = (body.steps as { level: number; slug: string }[]).map((x, i) => ({ id: n * 100 + i, level: x.level, slug: x.slug, done: false }));
        sync();
        return json({ ok: true });
      }
      sync();
      return json({ enabled: r.enabled, returnToHunt: r.returnToHunt, steps: r.steps, pokemonLevel: level || null, status: acc?.route ?? { enabled: r.enabled, next: null, blocked: null } });
    }
    if (path === "/api/hunts") {
      // Dev: usa as hunts reais do Hub (mesmos slugs do jogo), para a "Melhor hunt" casar com o mapa. Sem rede, cai nas de mentira.
      realHunts ??= real("https://pokeidleguide.io/data/jogo/hunts.json")
        .then((r) => r.json())
        .then((d: { hunts: { slug: string; nome: string; regiao: string; nivel: number; especies: { pokeId: number; pontos: number }[] }[] }) =>
          d.hunts.map((h) => ({ slug: h.slug, nome: h.nome, area: h.regiao === "kanto" || h.regiao === "outland" ? h.regiao : "orre", regiao: h.regiao, nivel: h.nivel, totalSpawns: 15, looktype: null, especies: h.especies.map((e) => ({ ...e, nome: h.nome })) })))
        .catch(() => hunts);
      const list = await realHunts;
      const tiers = [[1, 150, 1], [2, 1000, 1.25], [3, 2000, 1.5], [4, 4000, 2], [5, 8000, 3], [6, 16000, 4], [7, 24000, 6], [8, 36000, 8]].map(([tier, nivel, m]) => ({ tier, rotulo: `Outland ${tier}`, nivel, mult: m }));
      return json({ account: "acc1", level: 2104, current: "bellsprout", hunts: list, outland: { tiers, tier: accs[0].map?.outland?.tier ?? 1 } });
    }
    if (path === "/api/market/rules") {
      // Sniper do mock: uma regra antiga (1 conta) e uma com as contas todas.
      return json({
        sniperEnabled: true,
        rules: [
          { id: 1, kind: "snipe", enabled: true, label: "Sun Stone", lastFire: null, spentToday: 12000, spec: { target: "item", item_id: 23, moeda: "gold", max_price: 800, below_avg_pct: 0, account_id: 1, qty_max: 0, budget_daily: 0, poll_s: 10 } },
          { id: 2, kind: "snipe", enabled: true, label: "Rare Candy", lastFire: null, spentToday: 2400000, spec: { target: "item", item_id: 24, moeda: "gold", max_price: 100000, below_avg_pct: 0, account_id: 1, account_ids: accs.map((a) => Number(a.id.replace(/\D/g, ""))), qty_max: 0, budget_daily: 1000000, poll_s: 10 } },
          { id: 3, kind: "alert", enabled: true, label: "Pikachu shiny", lastFire: null, spentToday: 0, spec: { target: "pokemon", busca: "Pikachu", so_shiny: true, moeda: "gold", max_price: 5000, below_avg_pct: 0 } },
          { id: 4, kind: "snipe", enabled: true, label: "Qualquer Pokémon shiny", lastFire: null, spentToday: 0, spec: { target: "pokemon", busca: "", so_shiny: true, moeda: "gold", max_price: 100000000, below_avg_pct: 0, account_id: 1, account_ids: [1, 2, 3, 4], qty_max: 0, budget_daily: 0, poll_s: 10 } },
        ],
      });
    }
    if (path === "/api/browser") {
      const choice = init?.method === "PUT" ? (JSON.parse(String(init.body)) as { kind: string }).kind : "brave";
      return json({
        kind: choice, custom: "", using: choice,
        options: [
          { id: "brave", name: "Brave", path: "C:\\Program Files\\BraveSoftware\\Brave-Browser\\Application\\brave.exe", found: true },
          { id: "chrome", name: "Google Chrome", path: null, found: false },
          { id: "edge", name: "Microsoft Edge", path: "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe", found: true },
          { id: "custom", name: "Outro navegador (escolher o .exe)", path: null, found: false },
          { id: "embedded", name: "Janela do próprio app", path: null, found: true },
        ],
      });
    }
    if (path === "/api/market/valuation") {
      const items: Record<string, { gems: number; sold: number }> = {};
      for (const acc of accs) for (const i of acc.inventory?.items ?? []) if (i.rare) items[String(i.id)] = { gems: 14, sold: 30 };
      return json({ usdPerGem: 0.012, days: 7, items, shinies: [{ account: 1, id: 1, name: "Gyarados", gems: 900 }], pending: 0 });
    }
    if (path === "/api/market/stats") {                    // análise do mercado do modo de demonstração
      const q = new URL(url, "http://x").searchParams;
      const days = q.get("period") === "24h" ? 1 : q.get("period") === "30d" ? 30 : 7;
      const orb = q.get("moeda") === "orb";
      const hub = days > 1;
      const wave = (i: number) => 0.6 + 0.4 * Math.sin(i * 1.3) + (i % 5) * 0.08;
      const sparse = location.search.includes("sparse");   // simula uma coleta recente: vendas só nas últimas horas
      const series = hub ? [] : Array.from({ length: 24 }, (_, i) => {
        const iv = Math.round((orb ? 900 : 4_800_000) * wave(i)), pv = Math.round((orb ? 2400 : 21_000_000) * wave(i + 2));
        const d = new Date(Date.now() - 3 * 3_600_000 - (23 - i) * 3_600_000).toISOString();
        return { k: `${d.slice(0, 10)} ${d.slice(11, 13)}:00`, sales: Math.round(60 * wave(i)), volume: iv + pv, itemVolume: iv, pokemonVolume: pv };
      }).filter((_, i) => !sparse || i >= 20);
      const k = orb ? 1 / 12000 : 1;
      const g = (name: string, kind: "item" | "pokemon", sales: number, avg: number, change: number | null, extra: object = {}) => ({ name, kind, shiny: false, look: null, icon: null, sales, units: sales * 4, volume: Math.round(sales * 4 * avg), typical: avg, low: Math.round(avg * 0.88), high: Math.round(avg * 1.12), change, spark: change === null ? [] : Array.from({ length: 7 }, (_, i) => Math.round(avg * (1 - (change / 100) * (1 - i / 6) + 0.02 * Math.sin(i * 2)))), ...extra });
      const groups = [g("Earth Stone", "item", 412, 49_600 * k, 3.2), g("Rock Stone", "item", 368, 60_500 * k, -2.1), g("Cocoon Stone", "item", 290, 18_800 * k, 0.4), g("Fire Stone", "item", 190, 97_300 * k, 12.9), g("Furious Scizor", "pokemon", 141, 47_800_000 * k, null, { look: 60212 }), g("Sun Stone", "item", 96, 88_100 * k, -11.3), g("Garchomp", "pokemon", 88, 42_000_000 * k, 3.1, { look: 60445 }), g("Moon Stone", "item", 61, 81_000 * k, null), g("Pikachu", "pokemon", 44, 5_200_000 * k, -8.7, { shiny: true, look: 60003 }), g("Leaf Stone", "item", 40, 84_700 * k, 1.5), g("Water Stone", "item", 33, 118_600 * k, 0.2), g("Metal Stone", "item", 28, 31_400 * k, -0.8)];
      const idx = Array.from({ length: Math.max(days, 7) }, (_, i) => { const d = new Date(Date.now() - 3 * 3_600_000 - (Math.max(days, 7) - 1 - i) * 86_400_000).toISOString().slice(0, 10); return { day: d, index: Math.round((100 + i * 0.35 + 3 * Math.sin(i / 2)) * 10) / 10 }; });
      const hours = Array.from({ length: 24 }, (_, h) => ({ h, sales: Math.round(40 * (0.5 + 0.5 * Math.sin((h - 6) / 3.8)) + 8), volume: 0 }));
      return json({ source: hub ? "hub" : "local", priceKind: hub ? "median" : "avg", moeda: orb ? "orb" : "gold", period: q.get("period") ?? "7d", days, now: Date.now(), coverage: { first: Date.now() - (location.search.includes("sparse") ? 4 * 3_600_000 : 43 * 86_400_000), last: Date.now() - 40_000, count: 1_670_971 }, totals: { sales: 64_000 * days, volume: orb ? 3_000_000 * days / 7 : 1_400_000_000_000 * days / 7, prevSales: 60_000 * days, prevVolume: orb ? 3_300_000 * days / 7 : 1_250_000_000_000 * days / 7 }, series, hoursFrom: Date.now() - 2 * 86_400_000, hourly: !hub, index: hub && !orb ? { points: idx, change: Math.round((idx[idx.length - 1].index / idx[0].index - 1) * 1000) / 10 } : null, hours, groups, up: [groups[3], groups[6], groups[9]], down: [groups[5], groups[8], groups[1]] });
    }
    if (path === "/api/market/stats/detail") {
      const q = new URL(url, "http://x").searchParams;
      const days = q.get("period") === "24h" ? 1 : q.get("period") === "30d" ? 30 : 7;
      const n = days === 1 ? 24 : days;
      return json({ kind: q.get("kind"), name: q.get("name"), shiny: false, hourly: days === 1, source: days === 1 ? "local" : "hub", points: Array.from({ length: n }, (_, i) => {
        const d = new Date(Date.now() - 3 * 3_600_000 - (n - 1 - i) * (days === 1 ? 3_600_000 : 86_400_000)).toISOString();
        const avg = Math.round(70_000 + 9_000 * Math.sin(i / 2));
        return { k: days === 1 ? `${d.slice(0, 10)} ${d.slice(11, 13)}:00` : d.slice(0, 10), sales: 12 + (i % 7), units: 40, volume: avg * 40, avg, min: Math.round(avg * 0.88), max: Math.round(avg * 1.12) };
      }) });
    }
    if (path === "/api/market/log") {
      const st = ["comprado", "perdeu_sorteio", "perdeu_sorteio", "comprado", "recusado"];
      return json({
        log: Array.from({ length: 28 }, (_, i) => ({
          id: 100 - i, ts: Date.now() / 1000 - i * 95, accountId: (i % 4) + 1, ruleId: 2, status: st[Math.floor(i / 4) % 5],
          text: `${6 - (i % 3)}× Rare Candy a ${Math.floor(i / 4) % 2 ? 490 : 100000} ${Math.floor(i / 4) % 2 ? "Gemas" : "Gold"} (#${1129124 - Math.floor(i / 4)})` + (st[Math.floor(i / 4) % 5] === "recusado" ? " — saldo insuficiente" : ""),
        })),
      });
    }
    if (path === "/api/market/overview") {
      const it = (id: number, name: string, minGold: number | null, minOrb: number | null, avgGold: number | null, avgOrb: number | null) => ({ id, name, category: "stone", icon: null, ads: 3, units: 12, minGold, minOrb, avgGold, avgOrb, fav: false });
      return json({ ts: Date.now(), days: 7, online: [1], items: [{ ...it(59194, "Fragmento de Z-Move", 850000000, 152, 700000000, 131), category: "fragment" }, it(23, "Sun Stone", 68999, 410, 74500, 450), it(24, "Rare Candy", 100000, null, 112000, null), it(25, "Leaf Stone", 49005, 300, 52000, 320), it(26, "Fire Stone", 51000, 310, 55000, 330), it(27, "Moon Stone", null, null, 80000, null)] });
    }
    if (path.startsWith("/api/bosses")) {
      if (init?.method === "POST") return json({ ok: true });
      const ic = (f: string) => `https://pokeidle.io/assets/site/assets/items/${f}`;
      const drop = (name: string, icon: string, chance: number | null, itemId: number, qty: [number, number] | null = null) => ({ itemId, name, icon: ic(icon), chance, qty });
      const prizes = {
        tm: [drop("TM Disk Piece", "tm_disk_elemental.png", 0.02, 59194, [1, 3]), drop("TM Elemental", "tm_disk_elemental.png", 0.001, 59195)],
        mega: [drop("Fragmento de MEGA Stone", "bronze_boss_token.png", 0.013, 59300), drop("Fragmento de MEGA Shiny Stone", "bronze_boss_token.png", 0.01, 59301)],
        tickets: [drop("Safari Ticket", "bronze_boss_token.png", 0.005, 59400), drop("Mystic Ticket", "bronze_boss_token.png", 0.00001, 59401)],
      };
      const order = ["tm", "mega", "tickets"] as const;
      const w = window as unknown as { __bossEnded?: number };
      const ended = (w.__bossEnded ??= Date.now() - 60_000);
      const mk = (key: string, name: string, pokeId: number, looktype: number, region: string, trio: string, position: number, level: number, types: string[], playable = true) => ({
        key, name, level, region, regionName: region[0].toUpperCase() + region.slice(1), trio, position, looktype, img: null, pokeId, types, playable, minTrainerLevel: level,
        teamLevel: playable ? level : null, idealTeam: playable ? 5 : null,
        entry: playable ? { itemId: 70000, name: "Bronze Boss Token", icon: ic("bronze_boss_token.png"), qty: 1 } : null,
        days: [0, 1, 2].map((d) => { const prize = order[(position - d + 9) % 3]; return playable ? { prize, drops: prizes[prize] } : { prize: null, drops: [] }; }),
        dropNames: playable ? [] : ["Rare Candy", "Mega Stone"],
      });
      const catalog = [
        mk("articuno", "Articuno", 144, 60144, "kanto", "Trio Aves Lendárias", 0, 300, ["ICE", "FLYING"]),
        mk("moltres", "Moltres", 146, 60146, "kanto", "Trio Aves Lendárias", 1, 300, ["FIRE", "FLYING"]),
        mk("zapdos", "Zapdos", 145, 60145, "kanto", "Trio Aves Lendárias", 2, 300, ["ELECTRIC", "FLYING"]),
        mk("suicune", "Suicune", 245, 60245, "johto", "Trio Bestas Lendárias", 0, 650, ["WATER"]),
        mk("entei", "Entei", 244, 60244, "johto", "Trio Bestas Lendárias", 1, 650, ["FIRE"]),
        mk("raikou", "Raikou", 243, 60243, "johto", "Trio Bestas Lendárias", 2, 650, ["ELECTRIC"]),
        mk("groudon", "Groudon", 383, 60383, "hoenn", "Trio Climático", 0, 3100, ["GROUND"]),
        mk("dialga", "Dialga", 483, 60483, "sinnoh", "Trio da Criação", 0, 9750, ["STEEL", "DRAGON"], false),
      ];
      return json({
        ts: Date.now(), nextRotation: Date.now() + 14.5 * 3600_000, catalog,
        revive: { itemId: 205, name: "Revive", icon: "https://pokeidle.io/assets/site/assets/markitems/revive.png" },
        raid: {
          agora: Date.now(), offset: 0, hasResult: false, inscritos: 2897, maxEquipe: 5, token: { itemId: 70000, qtd: 1 },
          edicao: { id: "gx-2026-11-30", numero: 6, dia: "2026-11-30", inscricoesDe: Date.now() - 86_400_000, inscricoesAte: Date.now() + (5 * 24 + 12.6) * 3600_000, equipeAte: Date.now() + 6 * 86_400_000, batalhaEm: Date.now() + 6 * 86_400_000, transmissaoEm: Date.now() + 6 * 86_400_000 + 60_000, fimEm: Date.now() + 7 * 86_400_000 },
          gigantamax: { dex: 892, nome: "Urshifu Single Strike", tipos: ["FIGHTING", "DARK"], sprite: "/img/gigantamax/892.png", hpMax: 309_600_000, golpes: { gmax: { n: "G-Max One Blow", t: "DARK" }, max: { n: "Max Knuckle", t: "FIGHTING" }, onda: { n: "Gigantamax Roar", t: "DARK" } } },
          bonus: { max: 25, xpMax: 20, farmMax: 5, horas: 12, tabela: [100, 90, 80, 70, 60, 50, 40, 30, 20, 10, 0].map((resto, i) => ({ resto, bonus: Math.round(i * 2.5), xp: i * 2, farm: Math.round(i / 2) })) },
        },
        accounts: accs.map((a, i) => ({
          id: i + 1, nick: a.nick, level: a.level * 5, online: a.status !== "offline", items: { "70000": 21 - i * 7, "59194": i, "59300": 0 },
          arena: i === 1 ? { key: "suicune", name: "Suicune" } : null, auto: i === 1, autoKey: i === 1 ? "suicune" : null,
          wins: { suicune: 191, kyogre: 324, articuno: 12 }, session: { wins: i === 1 ? 4 : 0, losses: i === 1 ? 1 : 0 },
          team: [60003, 60248, 60094, 60130, 60025].slice(0, 4 + (i % 2)).map((looktype, k) => ({ id: k + 1, name: "Pokémon", level: k === 1 ? 1055 : 100 + k * 40, looktype, shiny: false, hp: k === 2 ? 0 : 900, maxHp: 1000 })),
          raid: { inscrito: i === 2 },
          active: i <= 2, buyRevive: i === 1, revives: i === 1 ? 37 : 0,
          run: i === 1 ? { key: "suicune", phase: "fighting", error: null, returnSlug: "shellder", stopping: false, finished: false, startedAt: Date.now() - 600_000 } : i === 2 ? { key: "entei", phase: "healing", error: null, returnSlug: "shellder", stopping: false, finished: false, startedAt: Date.now() } : null,
          hp: i === 1 ? { hp: 61_200_000, maxHp: 309_600_000, name: "Suicune" } : null,
          series: i === 1 ? { key: "suicune", name: "Suicune", startedAt: Date.now() - 600_000, wins: 83, losses: 2, entries: 85, tokens: 85, revives: 6, items: [{ itemId: 59300, name: "Fragmento de MEGA Stone", icon: ic("bronze_boss_token.png"), qty: 2 }] } : i === 2 ? { key: "entei", name: "Entei", startedAt: Date.now(), wins: 0, losses: 0, entries: 0, tokens: 0, revives: 0, items: [] } : null,
          summary: i === 3 ? { key: "suicune", name: "Suicune", startedAt: Date.now() - 900_000, endedAt: ended, reason: "done", wins: 83, losses: 0, entries: 83, tokens: 83, revives: 12, items: [{ itemId: 59194, name: "Fragmento de Z-Move", icon: ic("tm_disk_elemental.png"), qty: 2 }, { itemId: 59300, name: "TM AoE Piece", icon: ic("bronze_boss_token.png"), qty: 1 }] } : null,
          recent: i === 1 ? [{ won: true, key: "suicune", name: "Suicune", at: Date.now() - 90_000, auto: true, drops: [{ itemId: 59300, name: "Fragmento de MEGA Stone", qty: 1 }] }, { won: false, key: "suicune", name: "Suicune", at: Date.now() - 400_000, auto: false, drops: [] }] : [],
        })),
      });
    }
    if (path === "/api/creatures") return json(creatures);
    if (path === "/api/pvp" && (!init?.method || init.method === "GET")) {
      const tiers = [["bronze", "I", 40, 5], ["ouro", "II", 745, 41], ["diamante", "III", 1390, 120], ["bronze", "I", 0, 0]] as const;
      return json({
        ts: Date.now(),
        accounts: accs.map((a, i) => {
          const [tierId, divisaoNum, pontos, partidas] = tiers[i];
          return {
            id: i + 1, nick: a.nick, level: a.level, online: a.status !== "offline", vip: i === 1, auto: pvpAuto[i], nativeAuto: false, levelMin: 150,
            blocker: a.status === "offline" ? "offline" : i === 3 ? "team" : null, blockerText: i === 3 ? "Monte a equipe de PVP no jogo antes de entrar na fila." : null,
            rank: { pontos, pico: pontos, vitorias: Math.round(partidas * 0.55), derrotas: Math.round(partidas * 0.45), partidas, tierId, divisaoNum, de: 600, ate: 700, progresso: 0.45, naFaixa: 45, larguraFaixa: 100, escudo: i === 2 ? 1 : 0 },
            position: i === 2 ? 4212 : null, finalPosition: i === 2 ? 9618 : null, finalCut: 7341, totalRanked: 13509,
            team: i === 3 ? [] : [60003, 60248, 60094, 60130, 60025].slice(0, 5 - (i % 2)).map((looktype, k) => ({ id: k + 1, name: "Pokémon", level: 800 + k * 130, looktype, shiny: false, types: [], power: 3000 })),
            queue: { on: i === 0, since: Date.now() - 42_000, size: 6386, waitMs: i === 1 ? 12_000 : 0 },
            refusal: null,
            session: { wins: i === 1 ? 4 : 0, losses: i === 1 ? 2 : 0, delta: i === 1 ? 31 : 0, matches: i === 1 ? [10, 11, -8, 9, 10, -7].map((d, k) => ({ id: k, won: d > 0, delta: d, opponent: `Rival${k}`, at: Date.now() })) : [] },
            history: [10, 11, 11, -9].map((d, k) => ({ id: 100 + k, won: d > 0, delta: d, opponent: `Selux${k}`, at: "2026-11-14T19:33:33Z" })),
          };
        }),
      });
    }
    if (path === "/api/market/vitrine") {                  // vitrine de Pokémon do modo de demonstração (formato real do servidor)
      const ficha = { id: 176926002, xp: 15694800, ivs: { hp: 31, atk: 25, def: 28, spAtk: 11, spDef: 19, speed: 8 }, nome: "Furious Scizor", nota: 3.58, level: 100, maxHp: 2808, poder: 366, shiny: false, stats: { hp: 234, atk: 294, def: 254, spAtk: 126, spDef: 192, speed: 143 }, tipos: ["BUG", "STEEL"], refino: { hp: 0, atk: 0, def: 0, spAtk: 0, spDef: 0 }, apelido: null, ivTotal: 122, quality: 1.734, caughtAt: 1795130280057, looktype: 60212, potencia: 2, lookShiny: null, speciesId: 2050, refinoTotal: 0, tmElemental: null, caughtBy: "Nitrixon04" };
      const listings = [0, 1, 2].map((i) => ({ id: 1691538 + i, expiraEm: Date.now() + 86_400_000, dias: 1, vendedor: ["Nitrixon04", "Dubas", "Ana"][i], vendedorId: 135408 + i, tipo: "pokemon", itemId: null, pokemonId: 176926002 + i, qtd: 1, ficha: { ...ficha, id: 176926002 + i, level: 100 + i * 40, ...(i === 1 ? { nome: "Mega Tyranitar", shiny: true, looktype: 80248, lookShiny: 85248 } : {}) }, preco: 39_000_000 - i * 4_000_000, moeda: "gold", estado: "aberto", criadoEm: Date.now() - 600_000, compravelEm: Date.now() - 1000, editavelEm: Date.now() + 600_000, comprador: null, favoritos: 0 }));
      return json({ now: Date.now(), total: 3, page: 0, perPage: 20, listings });
    }
    if (path === "/api/sprite-atlas") return json({ cell: 64, cols: 16, rows: 1, version: "mock", image: "https://pokeidle.io/assets/site/assets/maps/marker-atlas.png", slots: {} });
    if (path.startsWith("/api/sprite/")) {                // sprite de outfit (Mega/shiny): o servidor real devolve o quadro da página do jogo
      const lt = Number(path.split("/").pop());
      if (lt === 1) return json({ error: "esse looktype não tem sprite" }, 404);
      // Demonstração: o looktype 60000+N é a espécie N; usa o sprite dela no pokeidleguide.io (folha de 3 quadros quadrados).
      const image = `https://pokeidleguide.io/assets/sprites/${lt - 60000}.png`;
      const dims = await new Promise<{ w: number; h: number } | null>((ok) => {
        const im = new Image();
        im.onload = () => ok({ w: im.naturalWidth, h: im.naturalHeight });
        im.onerror = () => ok(null);
        im.src = image;
      });
      if (!dims) return json({ error: "sem sprite" }, 404);
      return json({ image, pageW: dims.w, pageH: dims.h, x: 0, y: 0, w: dims.h, h: dims.h });
    }
    if (path === "/api/pokemons") {                       // inventário de Pokémon do modo de demonstração
      const names = ["Tyranitar", "Venusaur", "Gengar", "Mamoswine", "Dragonite", "Scizor"];
      const looks = [60248, 60003, 60094, 60473, 60149, 60212];
      const pokemons = Array.from({ length: 24 }, (_, i) => ({ id: 3289961 + i, account: accs[i % accs.length].id, speciesId: 248, name: names[i % 6], types: ["ROCK", "DARK"], level: 2100 - i * 31, shiny: i % 7 === 3, quality: [1.0, 1.28, 1.578, 1.45, 1.72, 0.95][i % 6], power: 82000 - i * 1500, grade: 4.6 - i * 0.05, slot: i < 3 ? i : null, ivTotal: [60, 98, 132, 156, 178, 188][i % 6], potency: 1 + (i % 5), caughtAt: 1789099341577, looktype: looks[i % 6], active: i < accs.length }));
      return json({ pokemons });
    }
    if (path.startsWith("/api/pokemon/")) {                // ficha de Pokémon de outros jogadores (chat e mercado)
      await wait();
      const q = new URL(url, location.href).searchParams;
      if (path.startsWith("/api/pokemon/listing/") && path.endsWith("/9999")) return json({ error: "Esse anúncio é de item, não de Pokémon.", code: "item" }, 422);
      const sent = path.endsWith("/sheet") && init?.body ? (JSON.parse(String(init.body)) as { pokemon?: { dono?: string }; listing?: unknown }) : null;
      if (path.endsWith("/8888")) {                          // forma Mega: o catálogo de espécies não tem
        return json({ owner: "Benzaquen", listing: { id: 8888, price: 25999, currency: "orb", qty: 1 }, species: null, range: 1, evolution: { prev: null, next: null, level: 0, prevLevel: 0 }, pokedex: { defeated: null, captured: null }, foundIn: [], bases: null,
          pokemon: { id: 1, speciesId: 9999, nome: "Mega Garchomp", looktype: 60212, lookShiny: null, tipos: ["DRAGON", "GROUND"], level: 400, xp: 15694800, quality: 1.9, potencia: 3, shiny: false, slot: null, maxHp: 9000, poder: 5000, nota: 5.2, ivs: { hp: 31, atk: 25, def: 28, spAtk: 11, spDef: 19, speed: 8 }, stats: { hp: 900, atk: 994, def: 754, spAtk: 426, spDef: 592, speed: 543 }, refino: {}, refinoTotal: 0, tmElemental: null, caughtAt: 1795130280057, caughtBy: "Benzaquen" },
          combatHp: 10800, pvpPower: 0, pvpLevel: 300, pvePower: 0 });
      }
      const owner = sent?.pokemon?.dono ?? (path.endsWith("/public") ? q.get("nick") : "JalyTorey");
      const sp = { pokeId: 2050, name: "Scizor", looktype: 60212, type1: "BUG", type2: "STEEL", rarity: "RARE", baseHp: 70, baseAtk: 130, baseDef: 100, baseSpAtk: 55, baseSpDef: 80, baseSpeed: 65, huntLevel: 90, evolvesToId: 0, evolveLevel: 0, sellValue: 9000, experience: 1200, loot: [], attacks: [{ name: "Fury Cutter", type: "BUG", power: 80, category: "PHYSICAL", cooldownMs: 22000, learnLevel: 1 }] };
      return json({
        owner, ...(path.startsWith("/api/pokemon/listing/") ? { listing: { id: 7, price: 450, currency: "orb", qty: 1 } } : sent?.listing ? { listing: sent.listing } : {}),
        species: sp, range: 1, evolution: { prev: null, next: null, level: 0, prevLevel: 0 }, pokedex: { defeated: null, captured: null }, foundIn: [{ slug: "scizor", name: "Scizor", level: 90, points: 12 }],
        pokemon: { id: 176926002, speciesId: 2050, nome: "Furious Scizor", looktype: 60212, lookShiny: null, tipos: ["BUG", "STEEL"], level: 100, xp: 15694800, quality: 1.734, potencia: 2, shiny: false, slot: null, maxHp: 2808, poder: 366, nota: 3.58, ivs: { hp: 31, atk: 25, def: 28, spAtk: 11, spDef: 19, speed: 8 }, stats: { hp: 234, atk: 294, def: 254, spAtk: 126, spDef: 192, speed: 143 }, refino: { hp: 0, atk: 0, def: 0, spAtk: 0, spDef: 0 }, refinoTotal: 0, tmElemental: null, caughtAt: 1795130280057, caughtBy: owner },
        calc: mockCalc, combatHp: 2808, pvpPower: 3116, pvpLevel: 100, pvePower: 366000, bases: { hp: 70, atk: 130, def: 100, spAtk: 55, spDef: 80, speed: 65 },
      });
    }
    const pvpApiM = path.match(/^\/api\/pvp\/(\d+)\/(roster|team-view|team|pokemon\/\d+)$/);
    if (pvpApiM || path.startsWith("/api/pvp/species/")) {
      const row = (i: number) => ({ id: 1000 + i, speciesId: 1 + (i % 150), name: ["Tyranitar", "Venusaur", "Gengar", "Mamoswine", "Dragonite", "Lapras", "Barboach", "Togekiss"][i % 8], level: 2100 - i * 53, looktype: [60248, 60003, 60094, 60473, 60149, 60131, 60339, 60468][i % 8], shiny: i % 9 === 4, types: [["ROCK", "DARK"], ["GRASS", "POISON"], ["GHOST", "POISON"], ["ICE", "GROUND"], ["DRAGON", "FLYING"], ["WATER", "ICE"], ["WATER", "GROUND"], ["FAIRY", "FLYING"]][i % 8], pvpPower: 82000 - i * 2300, pvpLevel: 480 - i * 6, power: 8000 - i * 150, quality: [1.0, 1.28, 1.578, 1.45, 1.72, 0.95][i % 6], potency: 1 + (i % 5), grade: [2.4, 3.3, 3.457, 5.7, 7.2, 8.8][i % 6], ivTotal: [60, 98, 132, 156, 178, 188][i % 6], range: [1, 2, 4, 1, 1, 3, 1, 4][i % 8], hunting: i < 3, inTeam: i < 3, refined: false });
      if (path.endsWith("/roster")) { await wait(); const rows = Array.from({ length: 140 }, (_, i) => row(i)); const sp = new URL(url, location.href).searchParams; const off = Number(sp.get("offset") || 0); return json({ total: rows.length, owned: rows.length, offset: off, items: rows.slice(off, off + 60) }); }
      if (path.endsWith("/team-view")) return json({ ids: [1000, 1001, 1002], casas: { "1000": 2, "1001": 8, "1002": 23 }, members: [row(0), row(1), row(2)] });
      if (path.endsWith("/team") && init?.method === "POST") { await wait(); return json({ ok: true }); }
      const atk = (name: string, type: string, power: number, category: string, cd: number) => ({ name, type, power, category, cooldownMs: cd, learnLevel: 1 });
      const species = { pokeId: 248, name: "Tyranitar", looktype: 416, type1: "ROCK", type2: "DARK", rarity: "EPIC", baseHp: 100, baseAtk: 134, baseDef: 110, baseSpAtk: 95, baseSpDef: 100, baseSpeed: 61, huntLevel: 100, evolvesToId: 0, evolveLevel: 0, sellValue: 62500, experience: 6008, loot: [{ name: "Rock Stone", chance: 143, minCount: 1, maxCount: 1 }, { name: "Small Stone", chance: 45961, minCount: 1, maxCount: 5 }], attacks: [atk("Rock Throw", "ROCK", 96, "PHYSICAL", 29100), atk("Bite", "DARK", 72, "PHYSICAL", 23400), atk("Crumbling Rain", "ROCK", 600, "PHYSICAL", 60000)] };
      const common = { species, range: 1, evolution: { prev: { pokeId: 247, name: "Pupitar", looktype: 401 }, next: null, level: 0, prevLevel: 100 }, pokedex: { defeated: 25, captured: 1 }, foundIn: [{ slug: "tyranitar", name: "Tyranitar", level: 470, points: 15 }] };
      if (path.startsWith("/api/pvp/species/")) return json(common);
      await wait();
      return json({ ...common, pokemon: { id: 3289961, speciesId: 248, nome: "Tyranitar", looktype: 60248, lookShiny: null, tipos: ["ROCK", "DARK"], level: 2064, xp: 146304204535, xpNivel: 146121877400, xpProximo: 146334572800, quality: 1.711, potencia: 1, shiny: false, slot: 2, hp: 48190, maxHp: 55284, poder: 8479, nota: 3.651, ivs: { hp: 17, atk: 23, def: 20, spAtk: 28, spDef: 32, speed: 32 }, stats: { hp: 4607, atk: 5741, def: 4758, spAtk: 4789, spDef: 5202, speed: 4297 }, refino: { hp: 0, atk: 1, def: 0, spAtk: 0, spDef: 0 }, refinoTotal: 1, tmElemental: null, caughtAt: 1789099341577, caughtBy: true }, calc: mockCalc, combatHp: 55284, pvpPower: 82354, pvpLevel: 488, pvePower: 26161752, bases: { hp: 100, atk: 135, def: 110, spAtk: 95, spDef: 100, speed: 61 } });
    }
    if (path === "/api/pvp/monthly") {
      await wait();
      const pg = Number(new URL(url, location.href).searchParams.get("pagina") || 0);
      const linhas = Array.from({ length: 100 }, (_, k) => { const pos = pg * 100 + k + 1; return [pos, pos <= 2000 ? pos : 0, k === 3 && pg === 0 ? "Treinador3" : `Jogador${pos}`, 25700 - pos * 9, 4800 - pos, 2500 - pos, 7300 - pos * 2, pos <= 2000 ? "" : "p"]; });
      const faixas = [{ de: 1, ate: 100, bp: 2500, porPosicao: 20508 }, { de: 101, ate: 500, bp: 1250, porPosicao: 2563 }, { de: 501, ate: 2000, bp: 1250, porPosicao: 683 }];
      return json({ account: 1, mes: "2026-11", arrecadado: 8203342, vendas: 240591, pool: 4101669, pctBp: 5000, partidasMin: 10, contaDiasMin: 7, faixas, eu: { pos: 2314, vaga: null, pontos: 7288, validas: 6318, motivo: null }, tabela: { pagina: pg, porPagina: 100, total: 2500, linhas }, anterior: null, at: Date.now() });
    }
    if (path === "/api/pvp/ladder") {
      const pg = Number(new URL(url, location.href).searchParams.get("pagina") || 1);
      const rows = Array.from({ length: 100 }, (_, k) => ({ pos: (pg - 1) * 100 + k + 1, nick: k === 3 ? "Treinador3" : `Jogador${(pg - 1) * 100 + k + 1}`, tier: pg > 2 ? "diamante" : "mestre", division: pg > 2 ? "III" : "", points: 6200 - (pg - 1) * 90 - k, wins: 1600 - k, losses: 1500 + k }));
      return json({ page: pg, pages: 10, week: "2026-11-15", rows, at: Date.now() });
    }
    const pvpAutoM = path.match(/^\/api\/pvp\/(\d+)\/(auto|queue)$/);
    if (pvpAutoM && init?.method === "POST") {
      await wait();
      if (pvpAutoM[2] === "auto") pvpAuto[Number(pvpAutoM[1]) - 1] = JSON.parse(String(init.body)).on;
      return json({ ok: true });
    }
    if (path === "/api/pvp/auto" && init?.method === "POST") {
      await wait();
      pvpAuto.fill(JSON.parse(String(init.body)).on);
      return json({ ok: true, accounts: 4 });
    }
    if (path === "/api/community") return json({ url: "https://discord.gg/pFVashEjtH", name: "Pokeidle Manager", online: 8, members: 32 });
    if (path === "/api/chat/send" && init?.method === "POST") {
      await wait();
      const b = JSON.parse(String(init.body)) as { account: number; canal: string; texto: string };
      if (Date.now() - lastSendAt < 3000) return json({ error: "Calma: aguarde 3 s para enviar de novo.", code: "rate", wait: 3 }, 429);
      if (/https?:\/\/|www\./i.test(b.texto)) return json({ error: "Links não são permitidos no chat.", code: "link", wait: 0 }, 400);
      lastSendAt = Date.now();
      const a = accs[b.account - 1];
      chatEmit?.({ type: "chat", msg: mockMsg(b.canal, a?.nick ?? "Você", a?.level ?? 1, b.texto) });
      return json({ ok: true });
    }
    const sheetM = path.match(/^\/api\/accounts\/(\d+)\/sheet$/);
    if (sheetM) {
      await wait();
      // A ficha do exemplo do jogo (Scizor Nv 100), a mesma para todas as contas do mock.
      return json({
        id: 1, speciesId: 212, nome: "Scizor", looktype: 370, level: 100, shiny: false, quality: 1.796, potencia: 3, tmAoe: false, trainerLevel: 300,
        stats: { hp: 188, atk: 264, def: 190, spAtk: 202, spDef: 218, speed: 175 }, ivs: { hp: 14, atk: 10, def: 4, spAtk: 30, spDef: 22, speed: 13 },
      });
    }
    const passClaim = path.match(/^\/api\/accounts\/(\d+)\/pass\/claim$/);
    if (passClaim && init?.method === "POST") {
      await wait();
      return json({ ok: true, confirmed: true, claim: { degrau: 7, premios: [{ trilha: "free", tipo: "coins", qtd: 1_000_000 }, { trilha: "free", tipo: "boost", boost: "loot", horas: 1 }] } });
    }
    if (path === "/api/proxies") {
      const base = { scheme: "http", port: 1337, lastProvider: null, lastError: null, backup: [] as string[] };
      return json({ maxPerProxy: 4, direct: ["Treinador2"], loose: [], proxies: [
        { ...base, id: 1, label: "Proxy 60", host: "proxy60.exemplo.net", username: "usuario60", hasPassword: true, lastCheckAt: Date.now() / 1000, lastCheckOk: true, lastIp: "203.0.113.60", lastLatencyMs: 182, lastProvider: "AS64500 Exemplo", lastVerdict: "ok", primary: ["Treinador1"] },
        { ...base, id: 2, label: "Proxy 69", host: "proxy69.exemplo.net", username: "usuario69", hasPassword: false, lastCheckAt: null, lastCheckOk: null, lastIp: null, lastLatencyMs: null, lastVerdict: null, primary: [] },
      ] });
    }
    if (path === "/api/accounts" && (!init?.method || init.method === "GET")) {
      return json({ max: 16, accounts: [1, 2].map((n) => ({ id: `acc${n}`, numericId: n, nick: `Treinador${n}`, enabled: true, tokenStatus: "ok", state: "ONLINE", lastReason: "", blocked: null,
        proxy: n === 1 ? { scheme: "http", host: "proxy60.exemplo.net", port: 1337, username: "usuario60", hasPassword: true } : null,
        proxyId: n === 1 ? 1 : null, backupProxyId: n === 1 ? 2 : null, proxyLabel: n === 1 ? "Proxy 60" : "", backupLabel: n === 1 ? "Proxy 69" : "",
        options: mockOpts[n] ?? (mockOpts[n] = { ...MOCK_OPTS }) })) });
    }
    const accPatch = path.match(/^\/api\/accounts\/(\d+)$/);
    if (accPatch && init?.method === "PATCH") {
      await wait();
      const n = Number(accPatch[1]);
      const body = JSON.parse(String(init.body ?? "{}"));
      mockOpts[n] = { ...(mockOpts[n] ?? MOCK_OPTS), ...(body.options ?? {}) };
      return json({ ok: true, account: { id: `acc${n}`, numericId: n, nick: `Treinador${n}`, enabled: true, options: mockOpts[n] } });
    }
    if (path === "/api/login-window") {
      if (init?.method === "POST") {
        await wait();
        return json({ ok: true, nick: "Ash_Ketchum", loginId: "mock-login" });
      }
      return json({ available: true });
    }
    const tierRoute = path.match(/^\/api\/accounts\/(\d+)\/outland-tier$/);
    if (tierRoute && init?.method === "POST") {
      await wait();
      const tier = JSON.parse(String(init.body)).tier as number;
      const a = accs[Number(tierRoute[1]) - 1];
      if (a?.map?.outland) a.map = { region: "outland", label: `Outland ${tier}`, outland: { tier, label: `Outland ${tier}`, mult: 1 + (tier - 1) * 0.25 } };
      return json({ ok: true, confirmed: true, tier });
    }
    if (path === "/api/settings") {
      if (init?.method === "PUT") Object.assign(mockSettings, JSON.parse(String(init.body)));
      return json(mockSettings);
    }
    if (path === "/api/session/reset" && init?.method === "POST") {
      await wait();
      for (const a of accs) a.session = { startedAt: Date.now(), items: { boss: 0, key: 0, shinyStone: 0, bike: 0 } };
      return json({ ok: true, reset: accs.map((a) => a.id) });
    }
    let m = path.match(/^\/api\/accounts\/(\d+)\/equip$/);
    if (m && init?.method === "POST") {
      await wait();
      const { kind, id } = JSON.parse(String(init.body)) as { kind: "ball" | "potion"; id: number };
      const a = accs[Number(m[1]) - 1];
      const opt = a.equipped!.options![kind].find((o) => o.id === id)!;
      a.equipped![kind] = { ...opt };
      return json({ ok: true, stock: opt.qty, willBuy: opt.qty < 100, restockEnabled: true, buyable: id !== 5 });
    }
    m = path.match(/^\/api\/accounts\/(\d+)\/hunt\/queue$/);
    if (m && init?.method === "DELETE") {
      accs[Number(m[1]) - 1].huntPending = null;
      return json({ ok: true });
    }
    m = path.match(/^\/api\/accounts\/(\d+)\/hunt$/);
    if (m && init?.method === "POST") {
      await wait();
      const { slug } = JSON.parse(String(init.body)) as { slug: string };
      const a = accs[Number(m[1]) - 1];
      if (slug.includes("hoenn")) return json({ ok: true, confirmed: false, slug });
      const h = hunts.find((x) => x.slug === slug);
      const until = (window as unknown as { __mockLock?: Record<string, number> }).__mockLock?.[a.id] ?? 0;
      if (until > Date.now()) {
        // Em combate: entra na fila e troca sozinho quando a trava acabar.
        a.huntPending = { slug, name: h?.nome ?? slug };
        setTimeout(() => {
          if (a.huntPending?.slug !== slug) return;
          a.hunt = { slug, kills: 0, minutes: 0 };
          a.huntName = h?.nome ?? slug;
          a.huntPending = null;
        }, until - Date.now() + 300);
        return json({ ok: true, confirmed: false, queued: true, waitMs: until - Date.now(), slug });
      }
      a.hunt = { slug, kills: 0, minutes: 0 };
      a.huntName = h?.nome ?? slug;
      return json({ ok: true, confirmed: true, slug });
    }
    return real(input, init);
  };
}
