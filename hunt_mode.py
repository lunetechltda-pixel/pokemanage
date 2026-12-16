"""Modos automáticos de hunt, por conta:

  xp       fica sempre na hunt liberada que dá mais XP/h para o Pokémon equipado;
  gold     na que dá mais ouro por hora;
  kills    na que o Pokémon equipado mais abate por minuto (mais rolagens de drop e de Gemas, ideal em Outland);
  outland  só caça em Outland, na área com o melhor rendimento combinado de XP, ouro e valor dos drops;
  species  onde a espécie escolhida (`species`) aparece mais vezes por hora;
  drop     onde o item escolhido (`drop`, pelo nome no loot do jogo) cai mais vezes por hora;
  pokedex  uma espécie que falta por vez (quem decide é o pokedex_hunt, sem depender do painel);
  bestiary leva cada espécie até uma meta de abates sorteada entre `bestiaryMin` e `bestiaryMax` (bestiary_hunt).

O ranking (XP/h, ouro/h, abates/h e mortes/h de cada hunt) é calculado no painel pelo simulador do
PokéIdle Hub, o mesmo do cartão "Melhor hunt", e chega aqui por `consider()`. Este módulo decide se vale
trocar e pede a troca pela fila de hunt da conexão. O valor dos drops é estimado com o loot de cada espécie
(catálogo do jogo) e a média de venda em ouro do Market.

Travas para a conta não ficar pulando de área: só troca com ganho de pelo menos `MIN_GAIN`, depois de
`MIN_STAY_S` na hunt atual, e nunca enquanto a Torre, um boss, o anti-wipe, a fila ou a rota por nível
estiverem usando a conta. Config em `settings`: `huntmode:{n}` (JSON).
"""
from __future__ import annotations

import json
import logging
import time
from collections import deque
from typing import TYPE_CHECKING, Awaitable, Callable

from game_data import ITEM_NAMES, POKEMON_NAMES
from maps import REGION_LABELS, region_of_hunt

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("hunt_mode")

MODES = ("off", "xp", "gold", "kills", "outland", "species", "drop", "pokedex", "bestiary")
MODE_NAMES = {"off": "desligado", "xp": "XP", "gold": "Ouro", "kills": "Mais abates por minuto", "outland": "Gemas/Outland",
              "species": "Pokémon específico", "drop": "Drop específico",
              "pokedex": "Completar Pokédex", "bestiary": "Bestiário"}
STATUS_MODE = {"xp": "Subir XP", "gold": "Farmar Ouro", "kills": "Mais abates por minuto", "outland": "Farmar Gemas (Outland)",
               "species": "Pokémon específico", "drop": "Drop específico",
               "pokedex": "Completar Pokédex", "bestiary": "Bestiário"}
STATUS_REASON = {"xp": "Maior XP/h", "gold": "Maior ouro/h", "kills": "Mais abates/min", "outland": "Farm de Gemas",
                 "species": "Pokémon específico", "drop": "Drop específico",
                 "pokedex": "Completar Pokédex", "bestiary": "Bestiário"}
MIN_GAIN = 0.10             # só troca se a outra render pelo menos 10% a mais
MIN_STAY_S = 15 * 60        # tempo mínimo na hunt antes de trocar por uma melhor
RETRY_S = 3 * 60            # não repete o mesmo pedido antes disso
PRICES_TTL_S = 30 * 60
DEFAULT_MAX_DEATHS = 1.0    # mortes por hora toleradas
OUTLAND_WEIGHTS = (1.0, 1.0, 1.0)      # XP, ouro, drops
BESTIARY_DEFAULT = (25_000, 30_000)     # faixa de abates em que a meta de cada espécie é sorteada
BESTIARY_MAX_KILLS = 10_000_000


def bestiary_limits(low, high) -> tuple[int, int]:
    """Valida a faixa do Bestiário."""
    try:
        low, high = int(low), int(high)
    except (TypeError, ValueError):
        raise ValueError("Meta do Bestiário: digite um número de abates.") from None
    if not 1 <= low <= high <= BESTIARY_MAX_KILLS:
        raise ValueError("No Bestiário, o máximo precisa ser maior ou igual ao mínimo, e o mínimo pelo menos 1.")
    return low, high


def clean_regions(raw) -> list[str]:
    """Territórios que o modo considera (vazio = todos). ValueError se vier algo que não é território do jogo."""
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Territórios: escolha da lista.")
    out = list(dict.fromkeys(str(r).strip().lower() for r in raw if str(r).strip()))
    bad = [r for r in out if r not in REGION_LABELS]
    if bad:
        raise ValueError(f"Território desconhecido: {bad[0]}.")
    return out


def _num(v) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def per_minute(kills_per_hour: float) -> str:
    """Abates por hora em abates por minuto, no texto do painel (20 ou 7,5)."""
    v = kills_per_hour / 60
    return str(round(v)) if abs(v - round(v)) < 0.05 else f"{v:.1f}".replace(".", ",")


def drop_value_per_kill(hunt: dict, species: dict, prices: dict[str, float]) -> float:
    """Valor relativo dos drops de um abate na hunt: média das espécies (pelo peso de spawn) de
    chance × preço de cada item do loot. Só serve para comparar hunts entre si."""
    total, weights = 0.0, 0.0
    for e in hunt.get("especies") or []:
        info = species.get(int(e.get("pokeId") or 0))
        weight = _num(e.get("pontos")) or 1.0
        value = sum(_num(l.get("chance")) * prices.get(str(l.get("name") or "").lower(), 0.0)
                    for l in (info or {}).get("loot") or [] if isinstance(l, dict))
        total += value * weight
        weights += weight
    return total / weights if weights else 0.0


def species_share(hunt: dict, wanted: str) -> float:
    """Fração (0 a 1) dos selvagens da hunt que são da espécie pedida, pelo peso de spawn."""
    hit, total = 0.0, 0.0
    for e in hunt.get("especies") or []:
        weight = _num(e.get("pontos")) or 1.0
        name = e.get("nome") or POKEMON_NAMES.get(int(e.get("pokeId") or 0)) or ""
        total += weight
        if str(name).strip().casefold() == wanted:
            hit += weight
    return hit / total if total else 0.0


def drop_chance_per_kill(hunt: dict, species: dict, item: str) -> float:
    """Chance relativa de o item cair num abate: média das espécies da hunt, pelo peso de spawn."""
    total, weights = 0.0, 0.0
    for e in hunt.get("especies") or []:
        info = species.get(int(e.get("pokeId") or 0)) or {}
        weight = _num(e.get("pontos")) or 1.0
        total += weight * sum(_num(l.get("chance")) for l in info.get("loot") or []
                              if isinstance(l, dict) and str(l.get("name") or "").casefold() == item)
        weights += weight
    return total / weights if weights else 0.0


class HuntMode:
    def __init__(self, conn: "AccountConnection", store: "Store", *, clock: Callable[[], float] = time.time,
                 species_loader: Callable[[], Awaitable[dict]] | None = None) -> None:
        self.conn, self.store, self.clock = conn, store, clock
        self._species = species_loader or _catalog_species
        self.events: deque[dict] = deque(maxlen=50)
        self.last: dict | None = None
        self._switched_at = float("-inf")
        self._asked: tuple[str, float] = ("", float("-inf"))
        self._prices: tuple[float, dict[str, float]] = (float("-inf"), {})
        # Troca de modo: `rev` muda a cada troca (o painel recalcula o ranking na hora); `pending_switch` fica ligado
        # até a conta chegar na hunt certa do modo novo, e enquanto isso a troca ignora as travas de ganho e de tempo.
        self.rev = int(clock() * 1000)
        self.pending_switch = False
        self._cfg_seen: tuple | None = None
        self.rates: dict[str, dict[str, float]] = {}

    # ------------------------------------------------------------ troca de modo
    @staticmethod
    def _signature(cfg: dict) -> tuple:
        return (cfg["mode"], cfg["species"], cfg["drop"], tuple(cfg["regions"]))

    def _retarget(self, cfg: dict) -> None:
        """O modo (ou o que ele procura) mudou: solta o alvo antigo e manda reavaliar já."""
        pending = getattr(self.conn, "pending_hunt", None)
        if pending is not None and pending == self._asked[0]:
            self.conn.queue_hunt(None)          # a troca que o modo antigo deixou na fila não vale mais
        self._switched_at, self._asked, self.last = float("-inf"), ("", float("-inf")), None
        self.rates = {}
        self.pending_switch = cfg["mode"] != "off"
        self.rev = max(self.rev + 1, int(self.clock() * 1000))
        self._cfg_seen = self._signature(cfg)

    def reevaluate(self) -> None:
        """A conta voltou a caçar (fim de pausa ou de Prey): decide de novo já, sem as travas de tempo e ganho."""
        self._retarget(self.config())

    def refresh(self) -> None:
        """Percebe uma troca de modo gravada por outro caminho (um perfil aplicado grava direto na configuração)."""
        cfg = self.config()
        if self._cfg_seen is None:
            self._cfg_seen = self._signature(cfg)
        elif self._signature(cfg) != self._cfg_seen:
            self._retarget(cfg)
            self._log(f"Modo de hunt agora: {MODE_NAMES[cfg['mode']]}: reavaliando a rota.")

    # ------------------------------------------------------------ config
    @property
    def _key(self) -> str:
        return f"huntmode:{self.conn.acc.index}"

    @property
    def _route_key(self) -> str:
        return f"route_enabled:{self.conn.acc.index}"

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        deaths = raw.get("maxDeaths")
        try:
            low, high = bestiary_limits(raw.get("bestiaryMin"), raw.get("bestiaryMax"))
        except ValueError:
            low, high = BESTIARY_DEFAULT
        return {"mode": raw.get("mode") if raw.get("mode") in MODES else "off",
                "bestiaryMin": low, "bestiaryMax": high,
                "maxDeaths": deaths if isinstance(deaths, (int, float)) else DEFAULT_MAX_DEATHS,
                "species": str(raw.get("species") or ""), "drop": str(raw.get("drop") or ""),
                "regions": [r for r in raw.get("regions") or [] if r in REGION_LABELS] if isinstance(raw.get("regions"), list) else []}

    def configure(self, *, mode: str, max_deaths: float | None = None, species: str | None = None,
                  drop: str | None = None, bestiary_min: int | None = None, bestiary_max: int | None = None,
                  regions: list[str] | None = None) -> None:
        if mode not in MODES:
            raise ValueError("Modo de hunt inválido.")
        old = self.config()
        deaths = old["maxDeaths"] if max_deaths is None else max_deaths
        if not 0 <= deaths <= 100:
            raise ValueError("O limite de mortes por hora vai de 0 a 100.")
        species = (old["species"] if species is None else species).strip()
        drop = (old["drop"] if drop is None else drop).strip()
        if mode == "species" and not species:
            raise ValueError("Escolha o Pokémon que a conta deve procurar.")
        if mode == "drop" and not drop:
            raise ValueError("Escolha o item que a conta deve procurar.")
        low, high = bestiary_limits(old["bestiaryMin"] if bestiary_min is None else bestiary_min,
                                    old["bestiaryMax"] if bestiary_max is None else bestiary_max)
        regions = old["regions"] if regions is None else clean_regions(regions)
        self.store.set_setting(self._key, json.dumps(
            {"mode": mode, "maxDeaths": deaths, "species": species, "drop": drop,
             "bestiaryMin": low, "bestiaryMax": high, "regions": regions}, ensure_ascii=False))
        self._retarget(self.config())
        target = f" ({species})" if mode == "species" else f" ({drop})" if mode == "drop" else ""
        self._log(f"Modo de hunt: {MODE_NAMES[mode]}{target}.")
        if mode != "off" and self.store.get_flag(self._route_key):
            self.store.set_flag(self._route_key, False)
            self._log("A rota por nível foi desligada: ela e o modo automático disputariam a conta.")

    def _log(self, text: str) -> None:
        self.events.append({"ts": int(self.clock() * 1000), "text": text})

    def card(self) -> dict:
        self.refresh()
        return {**self.config(), "last": self.last, "log": list(self.events)[-15:], "rev": self.rev,
                "pendingSwitch": self.pending_switch, "status": self.status()}

    # ------------------------------------------------------------ texto de status
    def _hunt_name(self, slug: str | None) -> str | None:
        if not slug:
            return None
        h = next((x for x in self.conn.hunts if isinstance(x, dict) and x.get("slug") == slug), None)
        return (h or {}).get("nome") or slug

    def status(self) -> dict | None:
        """O que a conta está fazendo no modo automático, para o painel mostrar. Segue o modo gravado agora."""
        self.refresh()
        mode = self.config()["mode"]
        if mode == "off":
            return None
        session = self.conn.hunt.session
        current = None if self.conn.estado.get("noCentro") else (session.slug if session else self.conn.estado.get("huntSlug"))
        now_name = self._hunt_name(current)
        target = getattr(self.conn, "pending_hunt", None)
        if target and target != current:
            tgt = self._hunt_name(target)
            text = (f"Farmando {now_name}, ajustando para caçar {tgt} ({STATUS_REASON[mode]})" if now_name
                    else f"Indo para {tgt} ({STATUS_REASON[mode]})")
            return {"text": text, "transition": True, "mode": mode, "target": target}
        if self.pending_switch:
            text = (f"Farmando {now_name}, reavaliando a rota (Modo: {STATUS_MODE[mode]})" if now_name
                    else f"Escolhendo a rota (Modo: {STATUS_MODE[mode]})")
            return {"text": text, "transition": True, "mode": mode, "target": None}
        rate = ""
        got = self.rates.get(current or "", {})
        if mode == "xp" and got.get("xp", 0) > 0:
            rate = f" ({round(got['xp']):,} xp/h)".replace(",", ".")
        elif mode == "gold" and got.get("gold", 0) > 0:
            rate = f" ({round(got['gold']):,} ouro/h)".replace(",", ".")
        elif mode == "kills" and got.get("kph", 0) > 0:
            rate = f" ({per_minute(got['kph'])} abates/min)"
        text = (f"Caçando {now_name} — Modo: {STATUS_MODE[mode]}{rate}" if now_name
                else f"Aguardando entrar numa hunt — Modo: {STATUS_MODE[mode]}")
        return {"text": text, "transition": False, "mode": mode, "target": current}

    # ------------------------------------------------------------ decisão
    def _blocker(self) -> str | None:
        c = self.conn
        if not c.can_send:
            return "A conta está offline."
        control = getattr(c, "control", None)
        if control is not None and (why := control.blocker("auto")):
            return why
        if c.tower_busy:
            return "A Torre está em andamento."
        boss = getattr(c, "boss", None)
        if boss is not None and (boss.busy or boss.active()):
            return "A conta está lutando contra um boss."
        if getattr(getattr(c, "antiwipe", None), "state", "idle") != "idle":
            return "A proteção anti-wipe está agindo."
        if c.pending_hunt is not None:
            return "Já há uma troca de hunt na fila."
        if self.store.get_flag(self._route_key):
            return "A rota por nível está ligada."
        return None

    async def _price_table(self) -> dict[str, float]:
        """{nome do item em minúsculas: média de venda em ouro}."""
        at, table = self._prices
        if self.clock() - at < PRICES_TTL_S:
            return table
        try:
            medias = (await self.conn.market.medias()).get("medias") or {}
        except Exception as e:  # noqa: BLE001 - sem preços, o modo segue comparando XP e ouro
            log.warning("[acc%s] sem preços do Market (%s)", self.conn.acc.index, type(e).__name__)
            return table
        ours = getattr(self.conn, "itens_nossos", {}) or {}
        table = {}
        for key, entry in medias.items():
            avg = _num(((entry or {}).get("gold") or {}).get("media"))
            if avg <= 0 or not str(key).isdigit():
                continue
            item = ours.get(int(key)) or {}
            name = item.get("name") or item.get("nome") or ITEM_NAMES.get(int(key))
            if name:
                table[str(name).lower()] = avg
        self._prices = (self.clock(), table)
        return table

    async def _load_species(self) -> dict:
        try:
            return await self._species()
        except Exception as e:  # noqa: BLE001
            log.warning("[acc%s] sem catálogo de espécies (%s)", self.conn.acc.index, type(e).__name__)
            return {}

    async def _scores(self, cfg: dict, rows: list[tuple[dict, dict]]) -> dict[str, float]:
        """Nota de cada hunt candidata. XP e Ouro: o valor por hora. Espécie e drop: quantos por hora.
        Outland: soma de XP, ouro e drops, cada um em relação à melhor candidata."""
        mode = cfg["mode"]
        if mode in ("xp", "gold"):
            field = "xpPokemonH" if mode == "xp" else "ouroH"
            return {l["slug"]: _num(l.get(field)) for l, _ in rows}
        if mode == "kills":
            # `kph` já cruza o tempo de abate do Pokémon equipado com a taxa de aparição de cada hunt (simulador do painel)
            return {l["slug"]: _num(l.get("kph")) for l, _ in rows}
        if mode == "species":
            wanted = cfg["species"].casefold()
            return {l["slug"]: _num(l.get("kph")) * species_share(h, wanted) for l, h in rows}
        species = await self._load_species()
        if mode == "drop":
            item = cfg["drop"].casefold()
            return {l["slug"]: _num(l.get("kph")) * drop_chance_per_kill(h, species, item) for l, h in rows}
        prices = await self._price_table() if species else {}
        parts = {l["slug"]: (_num(l.get("xpPokemonH")), _num(l.get("ouroH")),
                             _num(l.get("kph")) * drop_value_per_kill(h, species, prices))
                 for l, h in rows}
        best = [max((p[i] for p in parts.values()), default=0.0) for i in range(3)]
        return {slug: sum(w * p[i] / best[i] for i, w in enumerate(OUTLAND_WEIGHTS) if best[i] > 0)
                for slug, p in parts.items()}

    def _result(self, action: str, slug: str | None = None, reason: str = "") -> dict:
        self.last = {"action": action, "slug": slug, "reason": reason, "ts": int(self.clock() * 1000)}
        return self.last

    async def consider(self, lines: list[dict]) -> dict:
        """Recebe o ranking calculado para o Pokémon equipado e troca de hunt se valer a pena."""
        self.refresh()
        cfg = self.config()
        mode = cfg["mode"]
        if mode == "off":
            return self._result("off")
        if mode in ("pokedex", "bestiary"):
            self.pending_switch = False             # quem escolhe a hunt é o próprio modo, não este ranking
            return self._result("stay", reason="A Auto-Pokédex escolhe a hunt sozinha." if mode == "pokedex"
                                else "O modo Bestiário escolhe a hunt sozinho.")
        if (why := self._blocker()):
            return self._result("blocked", reason=why)
        level = int(self.conn.estado.get("level") or 0)
        hunts = {h["slug"]: h for h in self.conn.hunts if isinstance(h, dict) and h.get("slug")}
        rows = []
        for l in lines:
            h = hunts.get(l.get("slug"))
            if h is None or int(h.get("nivel") or 0) > level:
                continue
            if l.get("inviavel") or _num(l.get("xpPokemonH")) <= 0 or _num(l.get("mortesH")) > cfg["maxDeaths"]:
                continue
            if mode == "outland" and region_of_hunt(h) != "outland":
                continue
            if cfg["regions"] and region_of_hunt(h) not in cfg["regions"]:
                continue                    # território que o usuário não quer considerar
            rows.append((l, h))
        self.rates = {l["slug"]: {"xp": _num(l.get("xpPokemonH")), "gold": _num(l.get("ouroH")), "kph": _num(l.get("kph"))}
                      for l in lines}
        scores = await self._scores(cfg, rows) if rows else {}
        # O cálculo espera a rede (catálogo, preços). Se o modo mudou nesse intervalo, esta decisão é do modo antigo: descarta.
        self.refresh()
        if self._signature(self.config()) != self._signature(cfg):
            return self._result("stay", reason="O modo mudou durante o cálculo: reavaliando.")
        if (why := self._blocker()):
            return self._result("blocked", reason=why)             # uma Torre/Boss começou durante a espera
        scores = {slug: v for slug, v in scores.items() if v > 0}
        if not scores:
            target = cfg["species"] if mode == "species" else cfg["drop"] if mode == "drop" else ""
            reason = (f"Nenhuma hunt liberada e segura tem {target} agora." if target
                      else "Nenhuma hunt liberada e segura para este modo agora.")
            if not self.last or self.last.get("reason") != reason:
                self._log(reason)
            return self._result("stay", reason=reason)
        best = max(scores, key=scores.get)
        session = self.conn.hunt.session
        current = session.slug if session else self.conn.estado.get("huntSlug")
        if self.conn.estado.get("noCentro"):
            current = None                  # parada no Center: não está em hunt nenhuma
        if best == current:
            self.pending_switch = False
            return self._result("stay", best, "Já está na melhor hunt.")
        now = self.clock()
        gain = None
        if scores.get(current, 0) > 0 and not self.pending_switch:   # troca de modo recém-feita: vai direto
            gain = scores[best] / scores[current] - 1
            if gain < MIN_GAIN:
                return self._result("stay", current, "A diferença para a melhor hunt é pequena.")
            if now - self._switched_at < MIN_STAY_S:
                return self._result("stay", current, "Trocou há pouco: espero antes de trocar de novo.")
        if self._asked[0] == best and now - self._asked[1] < RETRY_S:
            return self._result("stay", current, "Aguardando o jogo confirmar a troca.")
        self.conn.queue_hunt(best)
        self.pending_switch = False
        self._switched_at, self._asked = now, (best, now)
        unit = {"xp": "XP/h", "gold": "ouro/h", "kills": "abates/min"}.get(mode, "de rendimento")
        why = f" (+{round(gain * 100)}% {unit})" if gain is not None else ""
        self._log(f"Modo {MODE_NAMES[mode]}: indo para {hunts[best].get('nome') or best}{why}.")
        return self._result("switch", best)


async def _catalog_species() -> dict:
    from actions_api import load_catalog       # tarde, para não criar ciclo de import
    return ((await load_catalog()) or {}).get("full") or {}
