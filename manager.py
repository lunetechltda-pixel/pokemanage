"""Gerenciador de contas em tempo de execução.

Mantém uma AccountConnection por conta ativa do banco e permite adicionar, editar,
ligar/desligar, reiniciar e remover contas sem reiniciar o processo.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
from dataclasses import replace

import browser_session
import browser_tap
import config
import game_window
from chat import ChatHub
from pokemon_sheet_api import PublicFichas
from pvp_ladder import LadderCache
from pvp_monthly import MonthlyCache
from config import Settings, build_account_config
from connection import AccountConnection
from arbitrage import ArbitrageBot
from market_service import MarketService
from notify import DailyStats, Notifier
from anti_stuck import AntiStuck
from anti_wipe import AntiWipe
from item_log import ItemLog
from lead_guard import LeadGuard
from auto_evolve import AutoEvolve
from top_catch import TopCatch
from tower_raid import TowerRaid
from market_sell import AutoSell
from hunt_control import HuntControl
from hunt_mode import HuntMode
from prey import PreyManager
from activities import Activities
from bestiary_hunt import BestiaryHunter
from pokedex_hunt import PokedexHunter
import capture_alerts
from capture_filter import CaptureFilter
from return_to_hunt import ReturnToHunt
from routes import RouteRunner
from session_stats import SessionStore
from store import Store

log = logging.getLogger("manager")


class LimitReached(Exception):
    """Não há vaga: total de contas ou contas por IP."""


def _ips(proxy: dict | None, backup: dict | None) -> set[str]:
    """Os IPs em que a conta ocupa vaga: o do proxy, o do reserva (mesmo parado) ou "" para o desta máquina."""
    if not proxy:
        return {""}
    return {p["host"].lower() for p in (proxy, backup) if p}


class AccountManager:
    def __init__(self, store: Store, notifier: Notifier, daily: DailyStats) -> None:
        self.store = store
        self.notifier = notifier
        self.daily = daily
        self._conns: dict[int, AccountConnection] = {}
        self._tasks: dict[int, asyncio.Task] = {}
        self._taps: dict[int, asyncio.Task] = {}      # contas abertas no navegador: leitura dos frames da janela
        self._codes = config.parse_close_codes()
        self.market = MarketService(self, store, notifier)
        self.arbitrage = ArbitrageBot(self, self.market, store)    # Auto-Arbitragem ouro → Gema (nasce desligada)
        self.chat = ChatHub()
        self.pvp_ladder = LadderCache()
        self.pvp_monthly = MonthlyCache()
        self.fichas = PublicFichas()

    # ------------------------------------------------------------ estado
    def settings(self) -> Settings:
        """Configuração global atual (WS_URL vem do banco, alterável no painel)."""
        return Settings(self.store.get_setting("ws_url") or config.DEFAULT_WS_URL, self._codes, [])

    def connections(self) -> list[AccountConnection]:
        return [self._conns[i] for i in sorted(self._conns)]

    def get(self, acc_id: int) -> AccountConnection | None:
        return self._conns.get(acc_id)

    # ------------------------------------------------------------ ciclo de vida
    def _on_auth_status(self, acc_id: int, status: str, detail: str) -> None:
        self.store.set_token_status(acc_id, status, detail)

    def _on_token_renewed(self, acc_id: int, token: str) -> None:
        self.store.set_token(acc_id, token)
        log.info("[acc%d] token renovado pelo servidor e salvo", acc_id)

    def _spawn(self, row: dict) -> None:
        acc = build_account_config(row)
        conn = AccountConnection(acc, self.settings(), self.notifier, self.daily)
        conn.on_auth_status = self._on_auth_status
        conn.on_token_renewed = self._on_token_renewed
        conn.on_chat = self.chat.handle_frame
        conn.on_pvp_table = self.pvp_ladder.handle_frame
        conn.on_pvp_month = self.pvp_monthly.handle_frame
        conn.on_ficha = self.fichas.handle_frame
        conn.on_online = self.chat.on_online
        conn.control = HuntControl(conn, self.store)
        conn.prey = PreyManager(conn, self.store)
        conn.route = RouteRunner(conn, self.store)
        conn.antiwipe = AntiWipe(conn, self.store)
        conn.leadguard = LeadGuard(conn, self.store)
        conn.itemlog = ItemLog(self.store, acc.index)
        conn.autoevo = AutoEvolve(conn, self.store)
        conn.towerraid = TowerRaid(conn, self.store)
        conn.autosell = AutoSell(conn, self.store)
        conn.huntmode = HuntMode(conn, self.store)
        conn.capfilter = CaptureFilter(self.store, conn.acc.index)
        capture_alerts.attach(conn, self.store)                      # aviso de captura (Shiny, P4+, nota)
        conn.pokedex = PokedexHunter(conn, self.store)
        conn.bestiary = BestiaryHunter(conn, self.store)
        conn.activities = Activities(conn, self.store)
        conn.topcatch = TopCatch(conn, self.store)

        def allow(name, conn=conn):       # no Top Catch a bola vai em tudo; na Auto-Pokédex, no que falta; senão, no filtro do perfil
            if conn.topcatch.active():
                return True
            return conn.pokedex.wants(name) if conn.pokedex.active() else conn.capfilter.allows(name)

        def on_caught(name, conn=conn):
            conn.capfilter.caught(name)
            conn.pokedex.on_caught(name)
            conn.topcatch.on_caught(name)

        conn.balls.allow = allow
        conn.balls.on_caught = on_caught
        conn.return_to_hunt = ReturnToHunt(conn, self.store)
        conn.antistuck = AntiStuck(conn)
        if game_window.is_open(acc.index):      # reiniciada com a janela aberta: continua com a janela
            conn.hold_for_browser()
        self._conns[acc.index] = conn
        self._tasks[acc.index] = asyncio.create_task(conn.run_forever(), name=f"acc{acc.index}")

    async def _stop(self, acc_id: int) -> None:
        tap = self._taps.pop(acc_id, None)
        if tap:
            tap.cancel()
        task = self._tasks.pop(acc_id, None)
        self._conns.pop(acc_id, None)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def start_all(self) -> None:
        config.set_external_login_wait_min(self.store.get_setting("external_login_wait_min"))
        config.set_economy_mode(self.store.get_setting("economy_mode"))
        for row in self.store.list_accounts():
            if row["enabled"]:
                self._spawn(row)
        log.info("%d conta(s) ativa(s)", len(self._conns))

    async def run(self) -> None:
        """Mantém o gerenciador vivo; ao cancelar, derruba as conexões."""
        await self.start_all()
        market_task = asyncio.create_task(self.market.run(), name="market")
        windows_task = asyncio.create_task(self._watch_windows(), name="windows")
        arbitrage_task = asyncio.create_task(self.arbitrage.run_forever(), name="arbitrage")
        try:
            while True:
                await asyncio.sleep(3600)
        finally:
            market_task.cancel()
            windows_task.cancel()
            arbitrage_task.cancel()
            await asyncio.gather(market_task, windows_task, arbitrage_task, return_exceptions=True)
            for tap in self._taps.values():
                tap.cancel()
            for acc_id in list(self._tasks):
                await self._stop(acc_id)

    # ------------------------------------------------------------ janelas do navegador
    def sweep_windows(self) -> list[int]:
        """Janela fechada no "X" do navegador (e não pelo botão do painel): devolve a conta ao bot na hora, e liga
        a leitura dos frames nas contas que estão com a janela aberta. Devolve as contas devolvidas."""
        back = []
        for acc_id in game_window.reap_ended():
            conn = self._conns.get(acc_id)
            if conn is not None and conn.on_browser:
                conn.release_browser()
                back.append(acc_id)
        for acc_id, conn in self._conns.items():
            task = self._taps.get(acc_id)
            if not conn.on_browser:
                if task:
                    task.cancel()
                    self._taps.pop(acc_id, None)
                continue
            if task is None or task.done():
                port = game_window.read_port(acc_id)
                if port:
                    self._taps[acc_id] = asyncio.create_task(browser_tap.follow(conn, port), name=f"tap{acc_id}")
        return back

    async def _watch_windows(self) -> None:
        while True:
            await asyncio.sleep(1)
            try:
                for acc_id in self.sweep_windows():
                    log.info("[acc%d] janela do navegador fechada: a conta voltou para o bot", acc_id)
            except Exception:  # noqa: BLE001 - o vigia não pode morrer
                log.exception("falha ao conferir as janelas do navegador")

    # ------------------------------------------------------------ operações do painel
    def _taken(self, ignore: tuple = ()) -> dict[str, int]:
        taken: dict[str, int] = {}
        for row in self.store.list_accounts():
            if row["id"] not in ignore:
                for ip in _ips(row["proxy"], row["backup"]):
                    taken[ip] = taken.get(ip, 0) + 1
        return taken

    def host_is_full(self, host: str, moving: list[int]) -> bool:
        return self._taken(tuple(moving)).get(host.lower(), 0) + len(moving) > config.MAX_PER_IP

    def check_proxy(self, changes: dict, current: dict | None = None) -> None:
        """Confere a escolha de proxy de uma conta nova ou editada (ValueError = escolha inválida; LimitReached = IP cheio)."""
        resolved = self.store.resolve_proxy(changes)
        proxy = resolved["proxy"] if "proxy" in resolved else (current or {}).get("proxy")
        backup_id = resolved.get("backup_proxy_id", (current or {}).get("backup_proxy_id"))
        backup = None
        if backup_id is not None:
            backup = self.store.get_proxy(backup_id)
            if backup is None:
                raise ValueError("Esse proxy reserva não existe mais. Escolha outro.")
            if not proxy:
                raise ValueError("O proxy reserva precisa de um principal. Escolha o principal ou tire o reserva.")
            if (backup["host"].lower(), backup["port"], backup["username"]) == \
                    (proxy["host"].lower(), int(proxy["port"]), proxy.get("username") or ""):
                raise ValueError("O proxy reserva precisa ser diferente do principal.")
        held = _ips(current["proxy"], current["backup"]) if current else set()
        taken = self._taken((current["id"],) if current else ())
        for ip in _ips(proxy, backup) - held:
            if taken.get(ip, 0) >= config.MAX_PER_IP:
                raise LimitReached(f"Limite de contas neste proxy atingido: já são {config.MAX_PER_IP}, contando reservas. "
                                   "Escolha outro proxy ou cadastre um novo." if ip
                                   else f"Limite de {config.MAX_PER_IP} contas sem proxy atingido (mesmo IP). "
                                        "Escolha um proxy para esta conta.")

    def rename_proxies(self, acc_ids: list[int]) -> None:
        """Só o nome do proxy mudou: atualiza o rótulo sem derrubar a sessão."""
        for acc_id in acc_ids:
            conn, row = self._conns.get(acc_id), self.store.get_account(acc_id)
            if conn is None or row is None:
                continue
            fresh, on_backup = build_account_config(row), conn.on_backup
            conn.acc = replace(conn.acc, proxy=fresh.proxy, backup_proxy=fresh.backup_proxy)
            conn.proxy = fresh.backup_proxy if on_backup else fresh.proxy

    def add(self, data: dict) -> int:
        if self.store.count_accounts() >= config.MAX_ACCOUNTS:
            raise LimitReached(f"Limite de {config.MAX_ACCOUNTS} contas atingido. Remova uma conta antes de adicionar outra.")
        self.check_proxy(data)
        acc_id = self.store.add_account(data)
        row = self.store.get_account(acc_id)
        if row and row["enabled"]:
            self._spawn(row)
        return acc_id

    async def update(self, acc_id: int, changes: dict) -> bool:
        row = self.store.get_account(acc_id)
        if row is None:
            return False
        if changes.keys() & {"proxy", "proxy_id", "backup_proxy_id"}:
            self.check_proxy(changes, row)
        self.store.update_account(acc_id, changes)
        await self.restart(acc_id)
        return True

    async def restart(self, acc_id: int) -> bool:
        await self._stop(acc_id)
        row = self.store.get_account(acc_id)
        if row is None:
            return False
        if row["enabled"]:
            self._spawn(row)
        return True

    async def remove(self, acc_id: int) -> bool:
        if self.store.get_account(acc_id) is None:
            return False
        nick = self.store.get_account(acc_id)["nick"]
        await self._stop(acc_id)
        self.store.delete_account(acc_id)
        # O perfil de navegador da conta guarda o login dela: sai junto.
        shutil.rmtree(browser_session.profile_dir(nick, os.path.dirname(os.path.abspath(self.store.path))), ignore_errors=True)
        SessionStore.shared().delete(f"acc{acc_id}")
        return True

    async def apply_global_settings(self) -> None:
        """Reaplica webhook/fuso/hora do relatório e reinicia as contas se o WS_URL mudou."""
        import notify
        self.notifier.url = self.store.get_setting("discord_webhook").strip()
        self.daily.set_schedule(int(self.store.get_setting("report_hour") or 0),
                                self.store.get_setting("report_tz"))
        notify.set_public_url(self.store.get_setting("public_url"))
        config.set_external_login_wait_min(self.store.get_setting("external_login_wait_min"))
        config.set_economy_mode(self.store.get_setting("economy_mode"))
        new_ws = self.settings().ws_url
        if any(c.settings.ws_url != new_ws for c in self._conns.values()):
            for acc_id in list(self._conns):
                await self.restart(acc_id)
