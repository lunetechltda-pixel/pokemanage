"""Gerenciador de conexão WebSocket por conta, sempre via proxy ISP dedicado.

Estratégia de proxy: `python-socks` (dependência do aiohttp-socks) abre um túnel
TCP (HTTP CONNECT ou SOCKS5, com autenticação) até o host do jogo; o socket já
tunelado é entregue ao `websockets` via `sock=`. Nada sai pelo IP da VPS: se o
túnel falhar, a conta NÃO conecta (sem fallback direto).

Protocolo (spec do protocolo): hello -> welcome (-> amigos, ignorado aqui).
"""
from __future__ import annotations

import asyncio
import enum
import json
import logging
import random
import ssl
import time
from dataclasses import replace
from urllib.parse import urlparse

import aiohttp
import browser_proxy
import holdings
from aiohttp_socks import ProxyConnector
from python_socks import ProxyError
from python_socks.async_.asyncio import Proxy  # v1: connect() devolve um socket.socket
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

import config
from balls import BallManager
from tasks import spawn, supervise
from capture_tracker import CaptureTracker
from config import AccountConfig, Settings
from hunt import HuntManager
from inventory import InventoryView
from battle_pass import PASSE_NIVEL_MIN, dia_do_passe, pode_resgatar
from maps import effective_tier, normalize_tiers
from market import MarketClient
from boss import BossManager
from pvp import PvpManager
from notify import GOLD, GREEN, RED, DailyStats, Notifier, fmt_duration, rare_icon_url
from item_labels import item_name
from drop_gate import DropGate
from session_stats import ITEM_LABELS, TRACKED, SessionDrops, SessionItems, SessionStore, ShinyTracker
from shop import (AutoRestock, ShopManager, ball_ids_resolver, potion_ids_resolver, restock_cycle,
                  revive_ids_resolver)

log = logging.getLogger("conn")


class State(enum.Enum):
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"
    AUTHENTICATING = "AUTHENTICATING"
    ONLINE = "ONLINE"
    PAUSED_COOLDOWN = "PAUSED_COOLDOWN"
    BLOCKED = "BLOCKED"   # precisa de ação do usuário (token inválido, ban...): não reconecta sozinho
    BROWSER = "BROWSER"   # a conta está aberta numa janela do navegador: o bot espera, sem tomar a conta de volta


QUICK_RETRY_S = 15          # conta tomada por login externo sem o painel ter aberto a janela: tenta voltar logo
QUICK_RETRIES = 3           # quantas vezes seguidas dentro de QUICK_WINDOW_S; depois volta a espera configurada
QUICK_WINDOW_S = 900        # (senão o bot e a outra pessoa ficariam se derrubando sem parar)
NOTICE_S = 30               # quanto tempo o painel mostra o aviso de "sem conexão, reconectando"


class AuthRejected(Exception):
    """Servidor rejeitou credenciais (401/403) ou sessão tomada por login externo."""


class AccountBlocked(Exception):
    """O jogo recusou a conta por um motivo que não some sozinho (token inválido, ban...)."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(detail)
        self.kind = kind
        self.detail = detail


class NetworkFull(Exception):
    """Rede/IP no limite de contas online: tentar de novo em instantes."""


# Frames {t:'erro', chave:...} do jogo que significam "esta conta/rede não entra".
# Chaves observadas no cliente web (ALERTAS_DO_SOCKET).
BLOCKING_KEYS: dict[str, tuple[str, str]] = {
    "auth.sessaoInvalida": ("invalid", "Sessão inválida ou expirada: reimporte a conta"),
    "auth.precisaLogin": ("invalid", "Sessão inválida ou expirada: reimporte a conta"),
    "auth.contaBanida": ("banned", "Conta banida pelo jogo"),
    "auth.ipBanido": ("net_banned", "Rede (IP) banida pelo jogo"),
    "auth.provedorBanido": ("net_banned", "Provedor de rede banido pelo jogo"),
    "auth.contaExcluida": ("deleted", "Conta excluída"),
    "login.precisaNick": ("needs_nick", "A conta precisa escolher um nick dentro do jogo"),
}
NETWORK_FULL_KEYS = {"login.limiteOnlineIp", "login.limiteOnlineIpLista"}
NETWORK_FULL_RETRY_S = 30


PRIMARY_CHECK_S = 300       # usando a reserva: de quanto em quanto tempo testa o proxy principal
PROXY_BACKOFF_MAX_S = 300   # teto da espera quando nenhum proxy da conta responde


class ProxyDown(OSError):
    """O túnel pelo proxy da conta não abriu (recusou, credenciais, tempo esgotado)."""


RECONNECT_MAX_S = 60


def friendly_reason(e: BaseException) -> str:
    """Motivo da queda em linguagem simples (vai para o Discord e o painel; o detalhe técnico fica só no log)."""
    if isinstance(e, ConnectionClosed):
        code = e.rcvd.code if e.rcvd else None
        if code == 1012:
            return "O jogo reiniciou o servidor."
        return "A conexão com o jogo foi interrompida."
    if isinstance(e, ProxyDown):
        return f"O proxy da conta não respondeu. {e}"
    if isinstance(e, ProxyError):
        return "O proxy da conta não respondeu."
    if isinstance(e, ValueError) and "scheme" in str(e).lower():
        return "O proxy da conta usa um formato que o bot não suporta (use http, socks5 ou socks4)."
    if isinstance(e, (asyncio.TimeoutError, TimeoutError, ConnectionError)):
        return "O jogo demorou demais para responder."
    if isinstance(e, (OSError, aiohttp.ClientError)):
        return "Sem conexão com o jogo (rede instável ou servidor fora do ar)."
    return "Erro inesperado na conexão; reconectando."


def build_hello(acc: AccountConfig) -> str:
    return json.dumps({
        "t": "hello",
        "nick": acc.nick,
        "token": acc.token,
        "delta": 1,                    # função desconhecida; valor observado
        "dispositivo": acc.device_id,
    })


async def open_tunnel(acc: AccountConfig, ws_url: str):
    """Abre socket TCP até o servidor do jogo via proxy da conta (só quando há proxy)."""
    u = urlparse(ws_url)
    port = u.port or (443 if u.scheme == "wss" else 80)
    proxy = Proxy.from_url(acc.proxy.url)
    return await proxy.connect(dest_host=u.hostname, dest_port=port, timeout=20)


async def probe_exit_ip(acc_proxy) -> str:
    """IP de saída real (via proxy, ou direto se proxy=None)."""
    connector = ProxyConnector.from_url(acc_proxy.url) if acc_proxy is not None else None
    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as s:
        async with s.get("https://api.ipify.org") as r:
            return (await r.text()).strip()


async def probe_account(acc: AccountConfig, ws_url: str, timeout: float = 25.0) -> dict:
    """Testa uma conta: hello -> welcome. Devolve {ok, kind, detail, nick?, level?, hunts?}.

    ATENÇÃO: conecta de verdade com o token. Se o mesmo token estiver aberto em outro
    lugar (navegador, outro bot), o jogo derruba o outro (close 4001)."""
    u = urlparse(ws_url)
    ssl_ctx = ssl.create_default_context() if u.scheme == "wss" else None
    kwargs: dict = {}
    try:
        if acc.proxy is not None:
            sock = await open_tunnel(acc, ws_url)
            kwargs = {"sock": sock, "server_hostname": u.hostname if ssl_ctx else None}
        async with connect(ws_url, ssl=ssl_ctx, max_size=None, open_timeout=20, **kwargs) as ws:
            await ws.send(build_hello(acc))

            async def _wait() -> dict:
                async for raw in ws:
                    msg = _parse(raw)
                    if msg.get("t") == "welcome":
                        est = msg.get("estado") or {}
                        return {"ok": True, "kind": "ok", "detail": "", "nick": est.get("nick"),
                                "level": est.get("level"),
                                "hunts": [h.get("slug") for h in msg.get("hunts", []) if isinstance(h, dict)]}
                    if msg.get("t") == "erro":
                        chave = msg.get("chave") or ""
                        if chave in BLOCKING_KEYS:
                            kind, detail = BLOCKING_KEYS[chave]
                            return {"ok": False, "kind": kind, "detail": detail}
                        if chave in NETWORK_FULL_KEYS:
                            return {"ok": False, "kind": "net_full",
                                    "detail": "Rede no limite de contas online: tente de novo em instantes"}
                return {"ok": False, "kind": "closed", "detail": "O servidor fechou a conexão sem welcome"}

            try:
                return await asyncio.wait_for(_wait(), timeout)
            except asyncio.TimeoutError:
                return {"ok": False, "kind": "timeout", "detail": f"welcome não recebido em {timeout:.0f}s"}
    except ConnectionClosed as e:
        code = e.rcvd.code if e.rcvd else None
        if code == 4001:                                   # confirmado por teste real: login em outro lugar
            return {"ok": False, "kind": "conflict",
                    "detail": "Conflito de sessão: esta conta está aberta em outro lugar (navegador, celular ou outro "
                              "bot). Feche lá e tente de novo."}
        return {"ok": False, "kind": "closed", "detail": f"Conexão fechada (code {code})"}
    except InvalidStatus as e:
        return {"ok": False, "kind": "http", "detail": f"HTTP {e.response.status_code} no upgrade"}
    except (ProxyError, OSError, aiohttp.ClientError) as e:
        return {"ok": False, "kind": "network", "detail": f"Falha de proxy/rede: {type(e).__name__}"}


def should_start_hunt(estado: dict, slug: str | None) -> bool:
    """Hunt ao conectar: só entra nela se a conta estiver parada (Center ou sem hunt).
    Conta que já está caçando continua onde está."""
    if not slug:
        return False
    return bool(estado.get("noCentro")) or not estado.get("huntSlug")


class AccountConnection:
    def __init__(self, account: AccountConfig, settings: Settings,
                 notifier: Notifier | None = None, daily: DailyStats | None = None):
        self.acc = account
        self.settings = settings
        self.notifier = notifier or Notifier("")
        self.daily = daily
        self._was_online = False          # já esteve ONLINE (evita alertar falha de 1ª conexão)
        self._down_since: float | None = None
        self._down_alerted = False
        self._silent_close = False                # o vigia de frames fechou a sessão (motivo próprio no aviso)
        self._online_since: float | None = None   # quando a sessão atual ficou ONLINE (None = não chegou)
        self._down_timer = None            # alerta de queda agendado (cancelado se a conta voltar logo)
        self._down_reason = ""
        self.state = State.DISCONNECTED
        self._hold = False                # a conta está aberta numa janela do navegador (ver hold_for_browser)
        self._released = asyncio.Event()  # a janela fechou: o bot pode voltar
        self._hold_set = asyncio.Event()  # a janela abriu: interrompe qualquer espera de reconexão
        self._browser_ws = None           # ligação com a janela aberta (browser_tap): por ela o bot segue jogando
        self._browser_tasks: list = []    # automações rodando pela janela
        self._sent_seen: set[str] = set() # tipos de comando da janela que já foram ao log (um por tipo)
        self._quick: list[float] = []     # quando foram as últimas reconexões rápidas (login externo inesperado)
        self._notice: dict | None = None  # aviso do painel: queda inesperada, reconectando
        self.block: dict | None = None    # {kind, detail} quando BLOCKED
        self.last_reason = ""             # último motivo de queda/pausa, para o painel
        self.on_auth_status = None        # callback(acc_id, status, detail): painel/banco
        self.on_token_renewed = None      # callback(acc_id, novo_token)
        self.on_chat = None               # callback(conn, frame): frames de chat (ChatHub)
        self.on_ficha = None              # callback(conn, frame): ficha pública de um Pokémon (chat.verPokemon)
        self.on_pvp_month = None          # callback(conn, frame): Top PVP mensal (pvpMensal)
        self.on_pvp_table = None          # callback(conn, frame): página da tabela do PVP (Top 1.000)
        self.on_online = None             # async callback(conn): a conta acabou de ficar online
        self.chat_mute_until = 0.0        # ms epoch: mute de chat aplicado pelo jogo
        self.exit_ip = "?"
        self._last_frame = time.monotonic()
        self._no_proxy = account.proxy is None
        self.proxy = account.proxy        # o proxy em uso agora: o principal ou, se ele falhar, o reserva
        self._proxy_failures = 0          # falhas seguidas de proxy (zera ao ficar online)
        self.estado: dict = {}   # snapshot do welcome, mutado pelo HuntManager
        self.hunts: list = []
        self.mercado_cfg: dict = {}               # welcome.mercado (catálogo, preços mínimos...)
        self._rare_last: dict[int, int] | None = None   # baseline dos itens raros do servidor (ids >= 70000)
        self.pass_claim: dict | None = None        # último resgate do passe (resposta do jogo)
        self.pass_claim_seq = 0
        self.outland_tiers: list[dict] = normalize_tiers(None)   # welcome.outlandTiers (nível de cada tier de Outland)
        self.itens_nossos: dict[int, dict] = {}   # welcome.itensNossos: itens só do servidor (nome/ícone)
        self.session_started: float | None = None  # epoch do 1º ONLINE deste processo
        self._failed_tries = 0                     # reconexões seguidas sem voltar a ficar online
        self.drop_gate = DropGate()                # só vale como drop o que o jogo avisou num abate (não compra/devolução)
        self.session_items = SessionItems(self.drop_gate)
        self.drops = SessionDrops(self.drop_gate)  # Boss Tokens e fragmentos da sessão (aba Sessão)
        self.itemlog = None                        # histórico de itens da conta (o AccountManager liga)
        self._last_buy_at = float("-inf")          # última compra no Market desta conta (para explicar um aumento sem abate)
        self.shinies = ShinyTracker()
        self.captures = CaptureTracker()           # capturas da sessão: todas, P4 e nota acima de 4
        self._catalog_task: asyncio.Task | None = None
        # sessão persistida: sobrevive a reinícios do bot (início + itens coletados)
        self._session_key = f"acc{account.index}"
        self.session_store = SessionStore.shared()
        saved = self.session_store.get(self._session_key)
        if saved:
            if isinstance(saved.get("started_at"), (int, float)):
                self.session_started = float(saved["started_at"])
            for k, v in (saved.get("gained") or {}).items():
                if k in self.session_items.gained and isinstance(v, int):
                    self.session_items.gained[k] = v
            self.drops.load(saved.get("drops"), legacy=saved.get("gained"))
            self.captures.load(saved.get("captures"))
        if saved:
            shiny_saved = saved.get("shinies") or {}
            for key in ("seen", "captured"):
                value = shiny_saved.get(key)
                if type(value) is int and value >= 0:
                    setattr(self.shinies, key, value)
        self.hunt = HuntManager(account.name, self.estado, self.hunts)
        if self.daily:
            self.hunt.on_kill = lambda xp, gold: self.daily.add_kill(self.acc.nick, xp, gold)
        self.balls = BallManager(account.name, self.estado, account.ball_priority)
        self.shop = ShopManager(account.name, self.estado)
        self.market = MarketClient(account.name, self.estado)
        self.market.events.append(self._on_market_event)
        self.market.on_listing = self._on_listing
        self.market.on_listing_reply = self._on_listing_reply
        self.pending_hunt: str | None = None      # hunt pedida no painel, aguardando a trava de combate acabar
        self._force_slug: str | None = None       # hunt a reenviar mesmo que a sessão diga que já está nela
        self.center_hold = False                  # foi ao Centro a pedido: o vigia não puxa de volta
        self.antistuck = None                     # AntiStuck, posto pelo AccountManager
        self.tower_busy = False                   # Torre em andamento: fila de hunt e anti-wipe esperam
        self.capfilter = None                     # CaptureFilter, posto pelo AccountManager
        self.capalerts = None                     # CaptureAlerts (aviso de Shiny, P4+, nota), posto pelo AccountManager
        self.autosell = None                      # AutoSell (Market), posto pelo AccountManager
        self.huntmode = None                      # HuntMode (modos XP / Gemas), posto pelo AccountManager
        self.towerraid = None                     # TowerRaid, posto pelo AccountManager
        self.autoevo = None                       # AutoEvolve, posto pelo AccountManager
        self.antiwipe = None                      # AntiWipe (Pokémon Foco), posto pelo AccountManager
        self.leadguard = None                     # LeadGuard (devolve o principal quando o jogo o tira), posto pelo AccountManager
        self.route = None                         # RouteRunner (rota de evolução por nível), posto pelo AccountManager
        self.return_to_hunt = None                # ReturnToHunt (voltar à hunt ao morrer/resetar), posto pelo AccountManager
        self.pokedex = None                       # PokedexHunter (completar a Pokédex), posto pelo AccountManager
        self.bestiary = None                      # BestiaryHunter (meta de abates por espécie), idem
        self.topcatch = None                      # TopCatch (run diária das espécies da semana), idem
        self.control = None                       # HuntControl ("Nenhum", pausa manual, Prey), posto pelo AccountManager
        self.prey = None                          # PreyManager, idem
        self.pending_source = "auto"              # quem pediu a hunt da fila
        self.pending_center = False               # ir ao Center assim que a trava de combate deixar
        self.activities = None                    # Activities (Passe e Boss automáticos), idem
        self.frames = 0                           # frames recebidos do jogo (aparece no log de status: mede o ritmo por conta)
        self._hunt_wake = asyncio.Event()         # acorda o laço da fila quando há hunt nova (sem ficar conferindo de 0,25 em 0,25 s)
        self.restockers: list[AutoRestock] = []
        if account.auto_potion:
            self.restockers.append(AutoRestock(
                account.name, self.estado, self.shop, kind="item",
                get_ids=potion_ids_resolver(self.estado, self.hunt.active_pokemon, lambda: self.acc.potion_id),
                threshold=account.potion_restock_threshold, qty=account.potion_restock_qty,
                max_qty=account.potion_restock_max))
        if account.auto_ball_restock:
            self.restockers.append(AutoRestock(
                account.name, self.estado, self.shop, kind="ball",
                get_ids=ball_ids_resolver(self.estado, account.ball_priority, lambda: self.acc.ball_id),
                threshold=account.ball_restock_threshold, qty=account.ball_restock_qty,
                max_qty=account.ball_restock_max))
        if account.auto_revive_restock:
            self.restockers.append(AutoRestock(
                account.name, self.estado, self.shop, kind="item",
                get_ids=revive_ids_resolver(self.estado),
                threshold=account.revive_restock_threshold, qty=account.revive_restock_max,
                max_qty=account.revive_restock_max))
        self.inventory = InventoryView(self.estado)
        self.pvp = PvpManager(account.name, self.estado, auto=account.pvp_auto)
        self.boss = BossManager(account.name, self.estado, conn=self, buy_revive=account.boss_revive)
        self.boss_catalog: list[dict] = []     # welcome.bossesCatalogo (todos os bosses)
        self.boss_playable: list[dict] = []    # welcome.bossesJogaveis (os que já têm arena)
        self._log = logging.LoggerAdapter(log, {})

    # ------------------------------------------------------------------ logs
    def _set(self, state: State, msg: str = "", reason: str = "") -> None:
        self.state = state
        self._update_notice(state)
        # Nunca logar token/credenciais de proxy.
        proxy_label = "DIRETO (sem proxy)" if self._no_proxy else self.proxy.label
        log.info("[%s] %-15s ip=%s proxy=%s %s", self.acc.name, state.value,
                 self.exit_ip, proxy_label, msg)
        self._alert_state(state, reason)

    def _update_notice(self, state: State) -> None:
        """Queda inesperada de uma conta que estava funcionando: o painel mostra o aviso por NOTICE_S segundos.
        Não vale para a primeira conexão (ainda nem funcionou) nem para a conta que foi para o navegador."""
        now = time.time()
        if state in (State.DISCONNECTED, State.PAUSED_COOLDOWN) and self._was_online and not self._hold:
            self._notice = {"since": now, "text": f"Conta {self.acc.nick} sem conexão — Executando auto-refresh e reconexão..."}
        elif state == State.ONLINE and self._notice is not None:
            self._notice = {**self._notice, "text": f"Conta {self.acc.nick} reconectada."}

    def reconnect_notice(self) -> dict | None:
        """{text, since, until} (ms) enquanto o aviso vale; None depois."""
        n = self._notice
        if n is None:
            return None
        if time.time() - n["since"] >= NOTICE_S:
            self._notice = None
            return None
        return {"text": n["text"], "since": int(n["since"] * 1000), "until": int((n["since"] + NOTICE_S) * 1000)}

    # ------------------------------------------------------- janela do navegador
    def hold_for_browser(self) -> None:
        """A conta vai para uma janela do navegador: o jogo só aceita uma sessão por conta, então o bot espera
        (sem reconectar, que derrubaria a janela) até release_browser()."""
        self._hold = True
        self._released.clear()
        self._hold_set.set()

    def release_browser(self) -> None:
        """A janela fechou: o bot volta na hora."""
        self._hold = False
        self._hold_set.clear()
        self._released.set()

    @property
    def on_browser(self) -> bool:
        return self._hold

    async def _wait_release(self) -> None:
        if self.state != State.BROWSER:
            self._set(State.BROWSER, "conta aberta no navegador", "Conta aberta no navegador.")
        await self._released.wait()
        await self.detach_browser()           # a janela fechou: o bot larga a janela e volta à própria conexão

    # ---------------------------------------------- jogar pela janela do navegador aberta
    async def attach_browser(self, ws) -> None:
        """A conta está aberta numa janela e `ws` manda frames por ela (browser_tap). O bot não larga a conta:
        os mesmos gerenciadores (bola, hunt, compras...) passam a mandar pela janela, e dá para ver o bot jogando."""
        await self.detach_browser()
        self._browser_ws = ws
        self._drive_browser()

    def _drive_browser(self) -> None:
        """Liga as automações à janela. Só com a conta conhecida (retrato do jogo): sem ele o bot não manda
        nada às cegas, e espera o welcome da janela."""
        if self._browser_ws is None or self._browser_tasks or not self.estado.get("level"):
            return
        self._bind_managers(self._browser_ws)
        self._browser_tasks = self._background_tasks(self._browser_ws, watchdog=False)
        log.info("[%s] automação ativa pela janela do navegador", self.acc.name)

    async def detach_browser(self, ws=None) -> None:
        """A janela fechou (ou perdeu a ligação): para as automações dela. Se `ws` for dado e não for o atual,
        não faz nada (uma ligação antiga terminando não derruba a nova)."""
        if ws is not None and ws is not self._browser_ws:
            return
        self._browser_ws = None
        tasks, self._browser_tasks = self._browser_tasks, []
        if tasks:
            self._unbind_managers()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _nap(self, seconds: float) -> None:
        """Espera, mas acorda na hora se a conta for aberta no navegador."""
        try:
            await asyncio.wait_for(self._hold_set.wait(), seconds)
        except asyncio.TimeoutError:
            pass

    def _pause_wait(self, externo: bool) -> float:
        """Quanto esperar depois de uma recusa. Login externo que o painel não causou: algumas tentativas rápidas
        (a conta não fica parada); passando do limite, volta à espera configurada para não brigar com o outro login."""
        if not externo:
            return config.COOLDOWN_SECONDS
        now = time.monotonic()
        self._quick = [x for x in self._quick if now - x < QUICK_WINDOW_S]
        if len(self._quick) < QUICK_RETRIES:
            self._quick.append(now)
            return min(QUICK_RETRY_S, config.external_login_wait_s())
        return config.external_login_wait_s()

    def tap_frame(self, raw) -> None:
        """Frame lido da janela do navegador (a sessão é do navegador, o bot só acompanha): alimenta os mesmos
        contadores de XP, ouro e itens. Frame ruim é ignorado, e erro do jogo aqui não derruba nada."""
        msg = _parse(raw)
        if not msg:
            return
        try:
            if msg.get("t") == "welcome":                 # janela aberta ou recarregada: retrato novo da conta
                self._apply_welcome(msg)
                self.session_items.reset(self.estado)
                self.drops.reset(self.estado, self.itens_nossos)
                self.captures.reset(self.estado)
                self._drive_browser()
                return
            self._dispatch(msg)
        except Exception:  # noqa: BLE001 - acompanhar a janela nunca pode quebrar o bot
            log.debug("[%s] frame da janela ignorado", self.acc.name, exc_info=True)

    # Comandos que o próprio bot manda: não precisam ir ao log quando saem pela janela.
    _KNOWN_COMMANDS = frozenset({"ball.throw", "hunt.select", "outland.tier", "centro.ir", "centro.curar", "centro.desistir",
                                 "shop.buy", "shop.sellAllPokemons", "shop.autoVendaDepot", "team.active", "auto.set",
                                 "passe.resgatar", "pokemon.evoluir", "hello", "ping", "pong"})
    _KNOWN_PREFIXES = ("market.", "boss.", "raid.", "torre.", "pvp.", "chat.", "orbs.", "ranking.")
    _TEAMISH = ("team", "equipe", "time", "depot", "pc", "box", "pokemon")

    def tap_sent(self, raw) -> None:
        """Comando que a própria janela mandou ao jogo (o usuário clicou em algo nela). Serve para aprender o que o
        cliente do jogo envia e o bot ainda não conhece: uma linha no log por tipo de comando, só com os nomes dos
        campos (comandos de equipe/Pokémon mostram o frame inteiro, sem segredos). O login nunca é registrado."""
        msg = _parse(raw)
        kind = msg.get("t") if isinstance(msg, dict) else None
        if kind == "centro.desistir":       # os comandos do próprio bot não chegam aqui (ver browser_tap)
            self.on_surrender()
            return
        if kind == "torre.escolher" and isinstance(msg, dict):      # a pessoa escolheu uma vantagem: aprende o formato
            tower = getattr(self, "towerraid", None)
            if tower is not None:
                tower.learn_frame(msg)
        if kind == "torre.entrar" and self.control is not None and self.control.prey_on:
            log.info("[%s] Você entrou na Torre com a Prey ativa: se quiser evitar conflito, cancele a Prey na aba Prey.", self.acc.name)
        if kind in ("centro.ir", "hunt.select"):     # a pessoa foi ao Centro (ou voltou a caçar) pela janela
            self.center_hold = kind == "centro.ir"
            if kind == "centro.ir":
                self.on_center_click()
        if not isinstance(kind, str) or kind in self._KNOWN_COMMANDS or kind.startswith(self._KNOWN_PREFIXES):
            return
        if kind in self._sent_seen or len(self._sent_seen) >= 200:
            return
        self._sent_seen.add(kind)
        keys = ", ".join(sorted(str(k) for k in msg if k != "t"))
        full = ""
        if kind.lower().startswith(self._TEAMISH):
            safe = {k: v for k, v in msg.items() if k not in ("token", "deviceId", "senha")}
            full = " " + json.dumps(safe, ensure_ascii=False)[:300]
        log.info("[%s] comando da janela: %s (campos: %s)%s", self.acc.name, kind, keys or "nenhum", full)

    def _alert_state(self, state: State, reason: str) -> None:
        """Avisa no Discord a queda (1x por queda) e a volta, com o tempo fora.
        Título = nick da conta (sem o prefixo ACCn: usado só nos logs)."""
        if state == State.ONLINE:
            self._cancel_down_timer()
            if self._down_alerted and self._down_since is not None:
                self.notifier.send(
                    self.acc.nick, "🟢 Voltou ao ar.", GREEN,
                    [("Tempo fora", fmt_duration(time.time() - self._down_since), True)])
            self._was_online, self._down_since, self._down_alerted = True, None, False
        elif state in (State.DISCONNECTED, State.PAUSED_COOLDOWN, State.BLOCKED) and self._was_online:
            if self._down_since is None:
                self._down_since = time.time()
            if self._down_alerted:
                return
            # Queda comum (o jogo reinicia o servidor e a conta volta em ~10s): só avisa se continuar fora depois de
            # DOWN_ALERT_DELAY_S. Pausa e bloqueio precisam do usuário: avisam na hora.
            if state == State.DISCONNECTED and config.down_alert_delay() > 0:
                self._down_reason = reason
                if self._down_timer is None:
                    try:
                        loop = asyncio.get_running_loop()
                    except RuntimeError:
                        loop = None
                    if loop is not None:
                        self._down_timer = loop.call_later(config.down_alert_delay(), self._send_down_alert)
                        return
            self._send_down_alert(reason)

    def _send_down_alert(self, reason: str | None = None) -> None:
        self._cancel_down_timer()
        if self._down_alerted:
            return
        self._down_alerted = True
        motivo = reason or self._down_reason or "queda de conexão"
        self.notifier.send(self.acc.nick, "🔴 Caiu.", RED, [("Motivo", motivo, False)])

    def _cancel_down_timer(self) -> None:
        if self._down_timer is not None:
            self._down_timer.cancel()
            self._down_timer = None

    # ----------------------------------------------------------- proxy utils
    async def _probe_exit_ip(self) -> str:
        """Descobre o IP de saída real (via proxy, ou direto se não configurado)."""
        if self._no_proxy:
            return await probe_exit_ip(None)
        try:
            return await probe_exit_ip(self.proxy)
        except Exception:  # noqa: BLE001 - a consulta de IP não decide nada: quem decide é o túnel até o jogo
            return "?"

    async def _open_tunnel(self):
        """Abre socket TCP até o servidor do jogo via proxy. Só chamada quando há proxy."""
        try:
            return await open_tunnel(replace(self.acc, proxy=self.proxy), self.settings.ws_url)
        except Exception as e:  # noqa: BLE001 - conta com proxy nunca cai para a conexão direta
            raise ProxyDown(browser_proxy.failure_reason(e)[1]) from e

    # ----------------------------------------------------------- proxy principal e reserva
    @property
    def on_backup(self) -> bool:
        return self.acc.backup_proxy is not None and self.proxy == self.acc.backup_proxy

    def _proxy_failed(self, reason: str) -> None:
        """Proxy em uso falhou: a próxima reconexão usa o outro proxy da conta (se houver)."""
        self._proxy_failures += 1
        spare = self.acc.proxy if self.on_backup else self.acc.backup_proxy
        if spare is None:
            log.warning("[%s] proxy com falha (%s); tento de novo no mesmo proxy, a conta não conecta direto",
                        self.acc.name, reason)
            return
        log.warning("[%s] proxy com falha (%s); a próxima reconexão usa o outro proxy da conta (%s)",
                    self.acc.name, reason, spare.label)
        self.proxy = spare

    async def check_primary(self) -> bool:
        """Usando a reserva: testa o principal e volta para ele se responder."""
        try:
            sock = await open_tunnel(self.acc, self.settings.ws_url)
        except Exception:  # noqa: BLE001 - ainda fora
            return False
        sock.close()
        self.proxy = self.acc.proxy
        log.info("[%s] o proxy principal voltou (%s)", self.acc.name, self.proxy.label)
        return True

    async def _watch_primary(self, ws) -> None:
        while self.on_backup:
            await asyncio.sleep(PRIMARY_CHECK_S)
            if self.may_hunt() and await self.check_primary():     # no meio da Torre/Centro, espera
                await ws.close()                                    # reconecta já pelo principal
                return

    # ----------------------------------------------------------- handshake
    def _hello(self) -> str:
        return build_hello(self.acc)

    def _check_erro(self, msg: dict) -> None:
        """Transforma frames de recusa do jogo em exceções: o bot para (ou espera) em vez de
        ficar reconectando sem adiantar. Não loga o token."""
        if msg.get("t") != "erro":
            return
        chave = msg.get("chave") or ""
        if chave in BLOCKING_KEYS:
            kind, detail = BLOCKING_KEYS[chave]
            if kind == "banned" and msg.get("motivoBan"):
                detail = f"{detail}: {msg['motivoBan']}"
            raise AccountBlocked(kind, detail)
        if chave in NETWORK_FULL_KEYS:
            raise NetworkFull(chave)

    async def _wait_welcome(self, ws) -> dict:
        """Aguarda 'welcome' por até 15s; ignora frames de outro tipo antes dele."""
        async def _loop():
            async for raw in ws:
                msg = _parse(raw)
                self._check_erro(msg)
                if msg.get("t") == "welcome":
                    return msg
        try:
            return await asyncio.wait_for(_loop(), config.WELCOME_TIMEOUT)
        except asyncio.TimeoutError:
            raise ConnectionError(f"welcome não recebido em {config.WELCOME_TIMEOUT}s")

    # ----------------------------------------------------------- sessão
    async def _session(self) -> None:
        self._set(State.CONNECTING, "abrindo túnel" if not self._no_proxy else "conectando direto")
        self.exit_ip = await self._probe_exit_ip()

        u = urlparse(self.settings.ws_url)
        ssl_ctx = ssl.create_default_context() if u.scheme == "wss" else None
        # Sem proxy: deixa o websockets abrir a conexão TCP/TLS ele mesmo.
        # Com proxy: o túnel já chega conectado via Proxy.connect(), então
        # passamos o socket pronto com sock= e pulamos a resolução de host.
        sock = None if self._no_proxy else await self._open_tunnel()
        connect_kwargs = {}
        if sock is not None:
            connect_kwargs["sock"] = sock
            connect_kwargs["server_hostname"] = u.hostname if ssl_ctx else None
        try:
            async with connect(
                self.settings.ws_url,
                ssl=ssl_ctx,
                **connect_kwargs,
                # Heartbeat: ping a cada 30s; sem pong em 90s => ConnectionClosed.
                ping_interval=config.PING_INTERVAL,
                ping_timeout=config.PING_TIMEOUT,
                max_size=None,             # 'welcome' é um snapshot grande
                open_timeout=20,
            ) as ws:
                self._set(State.AUTHENTICATING, "hello enviado")
                await ws.send(self._hello())
                welcome = await self._wait_welcome(ws)
                self._apply_welcome(welcome)
                if self.session_started is None:
                    self.session_started = time.time()
                    self._save_session()
                if isinstance(self.estado.get("servidorAgora"), (int, float)):
                    self.market.note_server_time(self.estado["servidorAgora"])
                self.session_items.reset(self.estado)
                self.drops.reset(self.estado, self.itens_nossos)
                self.captures.reset(self.estado)
                self._rare_last = self._rare_counts()
                self.block = None
                self.last_reason = ""
                self._proxy_failures = 0
                self._online_since = time.monotonic()
                self._set(State.ONLINE, f"welcome ok level={self.estado.get('level')}")
                if self.on_auth_status:
                    self.on_auth_status(self.acc.index, "ok", "")

                self.hunt.on_welcome()
                self._bind_managers(ws)
                spawn(self.boss.request_raid(), f"raid:{self.acc.name}")
                if should_start_hunt(self.estado, self.acc.hunt_slug) and self.may_hunt():
                    await self.hunt.select_hunt(self.acc.hunt_slug)
                if self.on_online:
                    try:
                        await self.on_online(self)
                    except Exception:           # o chat é acessório: nunca derruba a conta
                        log.exception("[%s] falha ao preparar o chat", self.acc.name)

                # Tarefas de background rodam em paralelo só enquanto a conexão
                # viver; quando a sessão acaba (com ou sem erro), são canceladas.
                background = self._background_tasks(ws)
                if self.on_backup:
                    background.append(asyncio.create_task(self._watch_primary(ws)))

                recv_task = asyncio.create_task(self._recv_loop(ws))
                try:
                    await recv_task
                finally:
                    self.market.unbind()
                    self.pvp.unbind()
                    self.boss.unbind()
                    for t in background:
                        t.cancel()
                    await asyncio.gather(*background, return_exceptions=True)
        except InvalidStatus as e:  # rejeição HTTP no upgrade
            code = e.response.status_code
            if code in (401, 403):
                raise AuthRejected(f"HTTP {code}") from e
            raise

    def _apply_welcome(self, welcome: dict) -> None:
        """Guarda o retrato da conta que o jogo manda ao abrir a sessão (do bot ou da janela do navegador)."""
        # in-place: self.estado/self.hunts são os mesmos objetos que o
        # HuntManager já referencia (passados por self.hunt no __init__).
        self.estado.clear()
        self.estado.update(welcome.get("estado", {}))
        self.hunts.clear()
        self.hunts.extend(welcome.get("hunts", []))
        self.itens_nossos = {int(i["id"]): i for i in welcome.get("itensNossos", [])
                             if isinstance(i, dict) and "id" in i}
        self.outland_tiers = normalize_tiers(welcome.get("outlandTiers"))
        self.boss_catalog = [b for b in (welcome.get("bossesCatalogo") or []) if isinstance(b, dict)]
        self.boss_playable = [b for b in (welcome.get("bossesJogaveis") or []) if isinstance(b, dict)]
        log.info("[%s] bosses: %d no catálogo, %d com arena", self.acc.name, len(self.boss_catalog), len(self.boss_playable))
        m = welcome.get("mercado")  # catálogo da vitrine + limites (preço mínimo, espera de compra)
        self.mercado_cfg = m if isinstance(m, dict) else {}

    def _bind_managers(self, ws) -> None:
        """Liga os gerenciadores (hunt, bola, loja, mercado, PvP, boss) à conexão por onde eles mandam frames:
        o WebSocket do bot ou, com a conta aberta no navegador, a janela (qualquer objeto com `send`)."""
        self.hunt.bind(ws)
        self.balls.bind(ws)
        self.shop.bind(ws)
        self.market.bind(ws)
        self.pvp.bind(ws)
        self.boss.bind(ws)

    def _unbind_managers(self) -> None:
        self.market.unbind()
        self.pvp.unbind()
        self.boss.unbind()
        self.hunt.bind(None)
        self.balls.bind(None)
        self.shop.bind(None)

    def _background_tasks(self, ws, *, watchdog: bool = True) -> list:
        """As automações que rodam enquanto a conta está conectada (no bot ou pela janela do navegador)."""
        def go(name, factory):
            # Um laço que cai por erro é registrado no log e recomeça, em vez de sumir calado até a conta reconectar.
            return asyncio.create_task(supervise(f"{self.acc.name}:{name}", factory), name=f"{self.acc.name}:{name}")

        background = [
            go("status", lambda: self._status_logger()),
            *([asyncio.create_task(self._frame_watchdog(ws))] if watchdog else []),
            go("inventário", lambda: self._inventory_logger()),
            go("fila-hunt", lambda: self._hunt_queue_loop()),
            *([go("vigia", lambda: self.antistuck.run_forever())] if self.antistuck is not None else []),
            *([go("pausa", lambda: self._pause_loop())] if self.control is not None else []),
            *([go("prey", lambda: self.prey.run_forever())] if self.prey is not None else []),
            go("pvp", lambda: self.pvp.run_forever(lambda: int(self.estado.get("level") or 0))),
        ]
        if self.route is not None:
            background.append(go("rota", lambda: self.route.run_forever()))
        if self.antiwipe is not None:
            background.append(go("anti-wipe", lambda: self.antiwipe.run_forever()))
        if self.leadguard is not None:
            background.append(go("principal", lambda: self.leadguard.run_forever()))
        if self.autosell is not None:
            background.append(go("venda", lambda: self.autosell.run_forever()))
        if self.towerraid is not None:
            if self.tower_busy:
                self.towerraid._log("A conexão com o jogo caiu durante a Torre; reconectei.")
            self.tower_busy = False
            background.append(go("torre", lambda: self.towerraid.run_forever()))
        if self.autoevo is not None:
            background.append(go("evolução", lambda: self.autoevo.run_forever()))
        if self.return_to_hunt is not None:
            background.append(go("retorno", lambda: self.return_to_hunt.run_forever()))
        if self.pokedex is not None:
            background.append(go("pokédex", lambda: self.pokedex.run_forever()))
        if self.bestiary is not None:
            background.append(go("bestiário", lambda: self.bestiary.run_forever()))
        if self.topcatch is not None:
            background.append(go("top catch", lambda: self.topcatch.run_forever()))
        if self.activities is not None:
            background.append(go("atividades", lambda: self.activities.run_forever()))
        if self.acc.auto_catch:
            background.append(go("bolas", lambda: self.balls.run_forever()))
        if self.restockers:
            background.append(go("reposição", lambda: self._auto_restock_loop()))
        return background

    async def _recv_loop(self, ws) -> None:
        """Loop de leitura. Frames de hunt/combate/estado vão para o HuntManager;
        futuros handlers (inventário, balls, etc.) plugam aqui do mesmo jeito."""
        self._last_frame = time.monotonic()
        try:
            async for raw in ws:
                self._last_frame = time.monotonic()
                self.frames += 1
                msg = _parse(raw)
                self._check_erro(msg)
                self._dispatch(msg)
        except ConnectionClosed as e:
            code = e.rcvd.code if e.rcvd else None
            if code in self.settings.external_login_codes:
                # 4001 confirmado por teste real = login externo; os demais códigos
                # desse conjunto (ex. 4003 "provedor-banido") têm outra causa, não
                # documentada como "login externo" — não generalizar o motivo.
                sufixo = " (login externo)" if code == 4001 else ""
                raise AuthRejected(f"close code {code}{sufixo}") from e
            raise

    def _dispatch(self, msg: dict) -> None:
        """Entrega um frame do jogo a quem acompanha (hunt, bolas, loja, mercado...)."""
        if msg.get("t") == "sessao.renovada" and msg.get("token"):
            # O jogo renova o token da sessão; sem guardar o novo, o antigo vence.
            self.acc = replace(self.acc, token=str(msg["token"]))
            if self.on_token_renewed:
                self.on_token_renewed(self.acc.index, self.acc.token)
            return
        if msg.get("t") == "passe":
            self._on_pass(msg)
        if self.on_chat and str(msg.get("t", "")).startswith("chat"):
            self.on_chat(self, msg)
        self._track_shinies(msg)
        self._credit_drops(msg)
        self.hunt.handle_frame(msg)
        caught = self.balls.caught
        self.balls.handle_frame(msg)
        caught = self.balls.caught - caught
        self._track_captures(msg, caught)
        self.shop.handle_frame(msg)
        self.market.handle_frame(msg)
        self.pvp.handle_frame(msg)
        self.boss.handle_frame(msg)
        if self.prey is not None:
            self.prey.handle_frame(msg)
        if self.antiwipe is not None:
            self.antiwipe.handle_frame(msg)
        if self.towerraid is not None:
            self.towerraid.handle_frame(msg)
        if self.pokedex is not None:
            self.pokedex.handle_frame(msg)
        if self.bestiary is not None:
            self.bestiary.handle_frame(msg)
        if self.topcatch is not None:
            self.topcatch.handle_frame(msg)
        if msg.get("t") == "ranking.ficha" and self.on_ficha:
            self.on_ficha(self, msg)
        if msg.get("t") == "pvpMensal" and self.on_pvp_month:
            self.on_pvp_month(self, msg)
        if msg.get("t") == "pvpTabela" and self.on_pvp_table:
            self.on_pvp_table(self, msg)
        self._check_server_rares()
        before = dict(self.session_items.gained)
        self.session_items.update(self.estado)
        dropped = self.drops.update(self.estado, self.itens_nossos)
        self._log_item_history()
        self._log_refused()
        if self.session_items.gained != before:
            self._on_rare_items(before)
        if dropped or self.session_items.gained != before:
            self._save_session()

    def _credit_drops(self, msg: dict) -> None:
        """Cada abate (e cada boss vencido) diz o que dropou: vira ficha para os contadores da sessão."""
        if msg.get("t") != "batalha":
            return
        for ev in msg.get("ev") or []:
            if not isinstance(ev, dict):
                continue
            k = ev.get("k")
            if (k == "morte" and ev.get("quem") == "selvagem") or k == "bossMorto":
                self.drop_gate.credit(ev.get("drops"))

    def _log_item_history(self) -> None:
        """Passa para o histórico da conta o que acabou de ser contado como drop e o que ficou de fora."""
        if self.itemlog is None:
            return
        for key, n in self.drops.last_settled.items():
            self.itemlog.record("drop", SessionDrops._item_id(key), self.drops.name_of(key), n,
                                "dropou de um abate")
        gains = self.drops._gains
        if gains is not None:
            recent_buy = time.monotonic() - self._last_buy_at < 90
            for key, name, n in gains.refused:
                self.itemlog.returned_or_other(SessionDrops._item_id(key), name, n, recent_buy)

    def _on_market_event(self, ev: dict) -> None:
        if ev.get("k") == "marketComprado":
            self._last_buy_at = time.monotonic()

    def _on_listing(self, item_id, qty: int, price, moeda) -> None:
        """O bot anunciou um item no Market: entra no histórico (o desfecho vem depois: vendido ou voltou da loja)."""
        if self.itemlog is None or not isinstance(item_id, int) or qty <= 0:
            return
        coin = "Gemas" if moeda == "orb" else "Gold"
        keep = max(holdings.sell_reserve(self, item_id), holdings.activity_keep(self, item_id))
        guard = f", guardando {keep} na conta" if keep else ""
        self.itemlog.record("anunciado", item_id, item_name(item_id), qty, f"anunciado a {price} {coin} cada{guard}")

    def _on_listing_reply(self, item_id, qty: int, text: str, refused: bool) -> None:
        """O jogo respondeu logo depois de um anúncio: vai ao bot.log, e uma recusa vira o motivo do item parado."""
        name = item_name(item_id)
        if refused:
            log.warning("[%s] o jogo RECUSOU o anúncio de %s× %s: %s", self.acc.name, qty, name, text)
            if self.autosell is not None:
                self.autosell.refused(item_id, text)
        else:
            log.info("[%s] o jogo avisou logo depois do anúncio de %s× %s: %s", self.acc.name, qty, name, text)

    def _log_refused(self) -> None:
        """Aumento de item sem drop de abate (compra no Market, anúncio devolvido...): fica fora, e o log diz quais."""
        for gains in (self.drops._gains, self.session_items._gains):
            if gains is not None and gains.refused:
                for key, name, n in gains.refused:
                    log.info("[%s] +%s %s no inventário sem drop de abate: não conta como drop (compra ou devolução)",
                             self.acc.name, n, name)
                gains.refused.clear()

    async def _frame_watchdog(self, ws) -> None:
        """Reconecta uma sessão "zumbi": o servidor do jogo continua respondendo ao ping, mas para de mandar
        frames (a conta fica ONLINE e sem farmar, sem nenhum erro). Com hunt ativa o jogo manda frames o tempo
        todo; passando FRAME_SILENCE_S sem nenhum, fecha o socket e o supervisor reconecta (novo welcome)."""
        while True:
            await asyncio.sleep(config.FRAME_CHECK_S)
            if not self.estado.get("huntSlug"):
                self._last_frame = time.monotonic()      # sem hunt não há o que esperar
                continue
            quiet = time.monotonic() - self._last_frame
            if quiet >= config.FRAME_SILENCE_S:
                log.warning("[%s] sem frames do jogo há %.0fs (sessão travada); reconectando", self.acc.name, quiet)
                self.last_reason = "O jogo parou de responder; reconectando."
                self._silent_close = True
                await ws.close(code=4000, reason="sem frames")
                return

    def _on_pass(self, msg: dict) -> None:
        r = msg.get("resgate")
        if isinstance(r, dict):
            self._mark_pass_claimed(r.get("degrau"))
            self.pass_claim = {"degrau": r.get("degrau"), "premios": r.get("premios") or []}
            self.pass_claim_seq += 1
            log.info("[%s] passe resgatado: dia %s", self.acc.name, r.get("degrau"))

    def _mark_pass_claimed(self, step) -> None:
        """Anota que o dia de hoje já foi pego (o jogo confirma o resgate, mas não reenvia o estado do passe)."""
        now = self.server_now_ms()
        today = dia_do_passe(now)
        state = dict(self.estado.get("passe") or {})
        state.update(ultimo=today, degrau=step or state.get("degrau") or 1)
        if (state.get("vipAte") or 0) > now:           # o premium sai junto com o resgate
            state["ultimoVip"] = today
        self.estado["passe"] = state

    def server_now_ms(self) -> int:
        return self.market.server_now_ms()

    def pass_status(self) -> str:
        """'ok' se dá para resgatar agora; senão o motivo ('nivel', 'ja_resgatado')."""
        if (self.estado.get("level") or 0) < PASSE_NIVEL_MIN:
            return "nivel"
        return "ok" if pode_resgatar(self.estado.get("passe"), self.server_now_ms()) else "ja_resgatado"

    async def claim_pass(self) -> None:
        if not self.can_send:
            raise RuntimeError("conta offline")
        await self.hunt._ws.send(json.dumps({"t": "passe.resgatar"}))
        log.info("[%s] passe.resgatar enviado", self.acc.name)

    def outland_tier(self) -> dict:
        """O tier de Outland em vigor nesta conta (o escolhido, limitado pelo nível do treinador)."""
        return effective_tier(self.outland_tiers, self.estado.get("outlandTier"), self.estado.get("level"))

    def _save_session(self) -> None:
        self.session_store.save(self._session_key, self.session_started, self.session_items.gained,
                                {"seen": self.shinies.seen, "captured": self.shinies.captured}, drops=self.drops.dump(),
                                captures=self.captures.dump())

    def _track_captures(self, msg: dict, caught: int) -> None:
        for _ in range(caught):
            self.captures.caught()
        if caught and (self._catalog_task is None or self._catalog_task.done()):
            try:                                     # espécies do jogo (cache de 1 h), para calcular a nota
                loop = asyncio.get_running_loop()
                from actions_api import load_catalog
                self._catalog_task = loop.create_task(load_catalog())
            except RuntimeError:
                pass                                 # fora do laço (testes): a nota fica para depois
        if (caught or msg.get("t") == "estado") and self.captures.update(self.estado) or caught:
            self._save_session()

    def _track_shinies(self, msg: dict) -> None:
        if msg.get("t") != "batalha":
            return
        for event in msg.get("ev", []):
            seen, captured = self.shinies.handle(event)
            if seen or captured:
                self._save_session()
                name = event.get("nome")
                if not name and event.get("slot") in self.shinies.encounters:
                    name = self.shinies.encounters[event["slot"]].get("name")
                label = f" **{name}**" if name else ""
                outcome = "capturou" if captured else "encontrou"
                self.notifier.send(self.acc.nick, f"✨ {outcome} um shiny{label}!", GOLD)

    # Itens raros do próprio servidor (Mystery Egg, fichas novas...): ids >= 70000 marcados como raros no
    # `welcome.itensNossos`. Os 4 acompanhados em session_stats têm tratamento próprio; o Boss Token não avisa.
    _NOT_RARE_CATEGORIES = frozenset({"stone", "heal", "revive"})

    def _rare_counts(self) -> dict[int, int]:
        skip = {i for ids in TRACKED.values() for i in ids}
        out: dict[int, int] = {}
        for raw_id, qty in (self.estado.get("items") or {}).items():
            try:
                iid, qty = int(raw_id), int(qty)
            except (TypeError, ValueError):
                continue
            if iid < 70000 or iid in skip:
                continue
            nos = self.itens_nossos.get(iid) or {}
            if nos.get("rare") is False or nos.get("category") in self._NOT_RARE_CATEGORIES:
                continue
            out[iid] = qty
        return out

    def _check_server_rares(self) -> None:
        if self._rare_last is None:
            return
        now = self._rare_counts()
        for iid, qty in now.items():
            n = qty - self._rare_last.get(iid, 0)
            if n <= 0:
                continue
            nos = self.itens_nossos.get(iid) or {}
            label = nos.get("name") or item_name(iid)
            key = f"i{iid}"
            ITEM_LABELS[key] = label
            total = self.daily.add_item(self.acc.nick, key, n) if self.daily else n
            icon = nos.get("icon")
            thumb = None
            if icon:
                thumb = "https://pokeidle.io" + (icon if str(icon).startswith("/") else f"/assets/{icon}")
            self.notifier.send(self.acc.nick, f"💎 pegou **{n}× {label}**", GOLD,
                               [("Total no dia", str(total), True)], thumbnail=thumb)
        self._rare_last = now

    def _on_rare_items(self, before: dict[str, int]) -> None:
        """Avisa no Discord cada item raro novo da sessão, exceto o Boss Token
        (o usuário pediu para não ser notificado desse, mas ele continua
        contado no relatório diário normalmente)."""
        for key, now in self.session_items.gained.items():
            n = now - before.get(key, 0)
            if n <= 0:
                continue
            total = self.daily.add_item(self.acc.nick, key, n) if self.daily else n
            if key == "boss":
                continue
            label = ITEM_LABELS.get(key, key)
            self.notifier.send(self.acc.nick, f"💎 pegou **{n}× {label}**", GOLD,
                               [("Total no dia", str(total), True)], thumbnail=rare_icon_url(key))

    async def _status_logger(self) -> None:
        """Loga periodicamente Pokémon ativo, HP, XP/h, Gold/h, progresso da
        hunt e um resumo compacto do inventário (balls/potions/pokémons)."""
        last_frames, last_t = self.frames, time.monotonic()
        while True:
            await asyncio.sleep(config.STATUS_LOG_INTERVAL)
            now = time.monotonic()
            rate = (self.frames - last_frames) / max(now - last_t, 1e-6)
            last_frames, last_t = self.frames, now
            log.info("[%s] %s | capturas=%s falhas=%s | %s | frames=%.1f/s", self.acc.name,
                     self.hunt.status_line(), self.balls.caught, self.balls.failed,
                     self.inventory.summary_line(), rate)

    async def _inventory_logger(self) -> None:
        """Relatório detalhado de inventário (todos os items, pokémons,
        pokédex), num intervalo mais espaçado que o status compacto."""
        while True:
            await asyncio.sleep(config.INVENTORY_LOG_INTERVAL)
            for line in self.inventory.full_report().splitlines():
                log.info("[%s] %s", self.acc.name, line)

    async def _auto_restock_loop(self) -> None:
        """Confere o estoque de poção, Revive e bola a cada segundo e repõe via shop.buy
        (uma compra por vez, aguardando k:"compra"). Roda solto da hunt e das outras automações."""
        while True:
            await asyncio.sleep(config.POTION_CHECK_INTERVAL_S)
            if self.control is not None and self.control.off and not self.control.prey_on:
                continue                # Perfil de Hunt "Nenhum" (e sem Prey): não compra consumíveis
            await restock_cycle(self.acc.name, self.restockers)

    # ----------------------------------------------------------- comandos do painel
    @property
    def can_send(self) -> bool:
        if self.hunt._ws is None:
            return False
        return self.state == State.ONLINE or (self.state == State.BROWSER and self._browser_ws is not None)

    async def send_frame(self, frame: dict) -> None:
        """Manda um frame qualquer ao jogo por esta conta (só online)."""
        if not self.can_send:
            raise RuntimeError("conta offline")
        await self.hunt._ws.send(json.dumps(frame, ensure_ascii=False))

    async def set_automation(self, patch: dict) -> None:
        """auto.set (confirmado em conta real): clona a automação atual inteira, troca só `patch` e envia.
        Nunca monta o frame do zero: campos que o painel não edita seguem como o jogo os mandou."""
        if not self.can_send:
            raise RuntimeError("conta offline")
        current = dict(self.estado.get("automation") or {})
        await self.hunt._ws.send(json.dumps({"t": "auto.set", **current, **patch}))
        log.info("[%s] auto.set %s enviado", self.acc.name, sorted(patch))

    def combat_lock_ms(self) -> int:
        """Quanto falta (ms) para a conta poder trocar de hunt/ir ao Center. `estado.centroLivreEm` é a hora do
        servidor em que a trava de combate acaba (docs/02); cada hit recebido a reinicia."""
        free_at = self.estado.get("centroLivreEm")
        if not isinstance(free_at, (int, float)):
            return 0
        return max(0, int(free_at) - self.market.server_now_ms())

    def reset_session(self) -> None:
        """Zera a sessão (tempo e itens coletados do card). Não mexe na conta, só nas estatísticas do painel."""
        self.session_started = time.time()
        for k in self.session_items.gained:
            self.session_items.gained[k] = 0
        self.session_items.reset(self.estado)   # novo ponto de partida para contar aumentos
        self.drops.clear(self.estado, self.itens_nossos)
        self.captures.clear()
        self.captures.reset(self.estado)
        self.shinies.seen = 0
        self.shinies.captured = 0
        self.balls.caught = 0
        self.balls.failed = 0
        self._save_session()
        log.info("[%s] sessão zerada pelo painel", self.acc.name)

    def may_hunt(self, source: str = "auto") -> bool:
        return self.control is None or self.control.blocker(source) is None

    def queue_hunt(self, slug: str | None, source: str = "auto") -> bool:
        """Guarda a hunt desejada: troca sozinha assim que a trava de combate acabar (None cancela).
        False quando quem pede não pode mexer na conta agora (ver hunt_control)."""
        if slug and self.control is not None:
            if source == "manual":
                self.control.manual()
            elif self.control.blocker(source) is not None:
                return False
        if slug:
            self.pending_center = self.center_hold = False
        self.pending_hunt, self.pending_source = slug, source
        self._hunt_wake.set()
        log.info("[%s] hunt na fila: %s", self.acc.name, slug)
        return True

    def force_hunt(self, slug: str, source: str = "auto") -> bool:
        """Reenvia a hunt mesmo que a conta pareça já estar nela (usado pelo vigia anti-travamento)."""
        if not self.queue_hunt(slug, source):
            return False
        self._force_slug = slug
        return True

    def request_center(self) -> None:
        """Para de caçar: esquece a fila e vai ao Center assim que a trava de combate deixar."""
        self.pending_hunt = None
        self.pending_center = self.center_hold = True
        self._hunt_wake.set()

    def resume_hunt(self) -> None:
        """Fim da pausa manual (tempo esgotado ou "Retomar Agora"): volta a caçar."""
        if self.control is None:
            return
        slug = self.control.resume()
        log.info("[%s] pausa manual encerrada", self.acc.name)
        if self.control.prey_on:
            return                       # o laço da Prey pede a hunt dela
        if self.huntmode is not None and self.huntmode.config()["mode"] != "off":
            self.huntmode.reevaluate()
        if slug:
            self.queue_hunt(slug)

    async def _pause_loop(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            if self.control.pause_expired():
                self.resume_hunt()

    def on_surrender(self) -> None:
        """O usuário clicou em "Desistir do combate" na janela do jogo: a conta é dele por alguns minutos."""
        if self.control is None:
            return
        session = self.hunt.session
        slug = self.estado.get("huntSlug") or (session.slug if session else None)
        if self.control.pause(slug):
            self.pending_hunt, self.pending_center = None, False
            log.info("[%s] desistiu do combate na janela: hunt pausada por %s s", self.acc.name, self.control.pause_left())

    def on_center_click(self) -> None:
        """A pessoa foi ao Centro Pokémon pela janela do jogo: a automação espera 2 min (padrão) e depois retoma.
        Na Torre não pausa nada: lá a conta já está ocupada e o bloqueio da Torre vale."""
        if self.control is None or self.tower_busy:
            return
        session = self.hunt.session
        slug = self.estado.get("huntSlug") or (session.slug if session else None)
        if self.control.pause(slug, center=True):
            self.pending_hunt, self.pending_center = None, False
            log.info("[%s] foi ao Centro Pokémon na janela: automação em pausa por %s s", self.acc.name, self.control.pause_left())

    async def _hunt_queue_loop(self) -> None:
        """Envia `hunt.select` da hunt na fila quando a trava de combate acaba e só dá a fila por cumprida
        quando o jogo confirma (evento `hunt`). Se o jogo ignorar (ex.: um hit chegou na hora), tenta de novo."""
        attempts = 0
        while True:
            eco = config.economy_mode()
            if self.pending_hunt and not self.may_hunt(self.pending_source):
                self.pending_hunt = None            # ficou bloqueada depois de entrar na fila
            if self.pending_center and not self.pending_hunt:
                if self.estado.get("noCentro"):
                    self.pending_center = False
                elif self.can_send and not self.tower_busy and self.combat_lock_ms() <= 0:
                    try:
                        await self.hunt.go_to_center()
                    except Exception as e:  # noqa: BLE001 - conexão caiu no envio: tenta de novo
                        log.warning("[%s] não consegui ir ao Center (%s)", self.acc.name, type(e).__name__)
                    await asyncio.sleep(3)
                    continue
                else:
                    await asyncio.sleep(0.25)
                    continue
            if not self.pending_hunt:
                attempts = 0
                # Sem hunt na fila não há o que conferir: dorme até queue_hunt avisar (60 s é só rede de segurança).
                self._hunt_wake.clear()
                if not self.pending_hunt and not self.pending_center:    # reconferido depois do clear: um pedido que chegou agora não se perde
                    try:
                        await asyncio.wait_for(self._hunt_wake.wait(), timeout=60)
                    except asyncio.TimeoutError:
                        pass
                continue
            if not eco:
                await asyncio.sleep(0.25)    # com uma hunt na fila, confere de 0,25 em 0,25 s (a trava de combate muda sem aviso)
            slug = self.pending_hunt
            if not slug:
                continue
            if slug != self._force_slug and self.hunt.hunting(slug):   # no Centro a sessão é a mesma, mas não caça
                self.pending_hunt = None
                continue
            lock = self.combat_lock_ms()
            if self.tower_busy:          # Torre em andamento: não tira a conta de lá
                await asyncio.sleep(1.0)
                continue
            if lock > 0 or not self.can_send:
                # dorme até a trava acabar (um hit novo a reinicia: acordando, confere de novo)
                if eco:
                    await asyncio.sleep(max(0.25, min(lock / 1000, 2.0)) if lock > 0 else 1.0)
                continue
            if self.restockers and await restock_cycle(self.acc.name, self.restockers):
                await asyncio.sleep(1)      # segura a hunt 1 s: a compra chega antes da batalha
            before = self.hunt.session
            try:
                await self.hunt.select_hunt(slug)
            except Exception as e:  # conexão caiu no envio: a fila continua e tenta de novo quando voltar
                log.warning("[%s] não consegui enviar a hunt da fila (%s)", self.acc.name, type(e).__name__)
                await asyncio.sleep(1)
                continue
            self._force_slug = None
            attempts += 1
            for _ in range(24):  # até 6s pela confirmação
                await asyncio.sleep(0.25)
                s = self.hunt.session
                if ((s is not before and s is not None and s.slug == slug) or self.hunt.hunting(slug)
                        or self.pending_hunt != slug):
                    break
            else:
                if attempts >= 4:
                    log.warning("[%s] o jogo não aceitou a hunt %s após %d tentativas; fila cancelada",
                                self.acc.name, slug, attempts)
                    self.pending_hunt = None
                    attempts = 0
                continue
            if self.pending_hunt == slug:
                self.pending_hunt = None
            attempts = 0

    async def restock_now(self, kind: str) -> None:
        """Roda já a reposição de `kind` ("item" = poção, "ball"), sem esperar o próximo ciclo
        (usado logo após trocar poção/bola no painel). Só mexe no tipo pedido."""
        for r in self.restockers:
            if r.kind == kind:
                r._last_try.clear()
                await r.check_and_restock()

    # ----------------------------------------------------------- supervisor
    async def run_forever(self) -> None:
        """Mantém a conta conectada; aplica cooldown de 5 min em rejeição."""
        while True:
            if self._hold:                      # a conta está numa janela do navegador: espera ela fechar
                await self._wait_release()
                continue
            self._online_since = None
            try:
                await self._session()
                motivo = "O jogo parou de responder; reconectando." if self._silent_close else "O jogo encerrou a conexão."
                self._silent_close = False
                self._set(State.DISCONNECTED, "sessão encerrada", motivo)
            except AccountBlocked as e:
                self.block = {"kind": e.kind, "detail": e.detail}
                self.last_reason = e.detail
                self._set(State.BLOCKED, e.detail, e.detail)
                if self.on_auth_status:
                    self.on_auth_status(self.acc.index, e.kind, e.detail)
                while True:  # só o painel (editar/reiniciar a conta) tira daqui, cancelando a task
                    await asyncio.sleep(3600)
            except NetworkFull:
                self.last_reason = "A rede atingiu o limite de contas online."
                self._set(State.DISCONNECTED, f"rede cheia; nova tentativa em {NETWORK_FULL_RETRY_S}s",
                          "A rede atingiu o limite de contas online; nova tentativa em instantes.")
                await asyncio.sleep(NETWORK_FULL_RETRY_S)
                continue
            except AuthRejected as e:
                if self._hold:                  # foi a janela do navegador que tomou a conta: nada a tentar agora
                    continue
                externo = "login externo" in str(e)
                motivo = ("A conta foi aberta em outro lugar (login externo)." if externo
                          else "O jogo recusou o login da conta.")
                # Login externo: algumas tentativas rápidas e, depois, a espera configurada no painel (padrão 5 min).
                wait = self._pause_wait(externo)
                self.last_reason = motivo
                quando = f"{wait:g}s" if wait < 60 else f"{wait / 60:g} min"
                self._set(State.PAUSED_COOLDOWN, f"{e}; aguardando {wait}s",
                          f"{motivo} Nova tentativa em {quando}.")
                await self._nap(wait)
                continue
            except asyncio.CancelledError:
                raise
            except ProxyDown as e:
                had_spare = self.acc.backup_proxy is not None
                self._proxy_failed(str(e))
                delay = self._proxy_delay()
                motivo = friendly_reason(e) + (" A próxima tentativa usa o outro proxy da conta." if had_spare
                                               else " Nova tentativa em instantes.")
                self.last_reason = motivo
                self._set(State.DISCONNECTED, f"falha de proxy: {e}; nova tentativa em {delay:g}s", motivo)
                if not self._hold:
                    await self._nap(delay)
                continue
            except (ProxyError, OSError, aiohttp.ClientError) as e:
                self._set(State.DISCONNECTED, f"falha de proxy/rede: {e!r}", friendly_reason(e))
            except Exception as e:  # noqa: BLE001 - supervisor não pode morrer
                self._set(State.DISCONNECTED, f"erro: {e!r}", friendly_reason(e))
            if not self._hold:
                await self._nap(self._reconnect_delay())

    def _proxy_delay(self) -> float:
        """Espera depois de uma falha de proxy: normal enquanto há proxy não tentado, depois dobra até o teto."""
        tried_all = 2 if self.acc.backup_proxy is not None else 1
        return min(config.RECONNECT_DELAY * 2 ** max(0, self._proxy_failures - tried_all), PROXY_BACKOFF_MAX_S)

    def _reconnect_delay(self) -> float:
        """Caiu uma sessão que estava funcionando (ex.: o jogo reiniciou o servidor): tenta voltar na hora, uma vez.
        Se essa tentativa falhar (manutenção, servidor fora), nunca chegou a ficar ONLINE: espera RECONNECT_DELAY
        entre as tentativas seguintes."""
        up = self._online_since
        if up is not None and time.monotonic() - up >= config.MIN_UPTIME_FOR_FAST_RETRY_S:
            self._failed_tries = 0
            return 0.0
        # Jogo fora por minutos: depois de 3 tentativas, dobra a espera (teto de 1 min) e sorteia um pouco,
        # para as contas do mesmo IP não baterem todas juntas.
        self._failed_tries += 1
        if self._failed_tries <= 3:
            return config.RECONNECT_DELAY
        delay = min(config.RECONNECT_DELAY * 2 ** (self._failed_tries - 3), RECONNECT_MAX_S)
        return delay + random.uniform(0, delay * 0.2)


def _parse(raw) -> dict:
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}
