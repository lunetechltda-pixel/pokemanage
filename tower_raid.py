"""Raid semanal e Torre diária no automático, por conta.

Raid: inscreve a conta quando as inscrições abrem (gasta 1 Bronze Boss Token), com as mesmas checagens do botão manual.
Torre: uma vez por dia da Torre (que reseta às 18:00), a partir do horário escolhido (HH:MM, mais um atraso
aleatório de 0 a `jitter` min). Se o app estava fechado na hora, entra assim que abrir, até 1 h antes do reset.
A entrada é pelo Centro Pokémon: a conta vai até lá (`centro.ir`, depois que o combate solta), manda `torre.entrar`
e o dia só conta como feito quando o JOGO confirma (andar da Torre, ou `torre` com `ativa`/`usadaHoje`). Recusa ou
silêncio: a conta volta à hunt, o motivo fica no log e a entrada é tentada de novo em 5 min.
Faltando Boss Token, `onShortage` decide:
  skip  não entra (padrão) e avisa no log
  max   entra no andar mais alto que o saldo paga
  buy   compra os tokens mais baratos do Market, em ouro, até `maxTokenPrice` cada, e entra no andar-alvo
Ao limpar um andar com escolha, responde só se a Torre automática estiver LIGADA, e só com o que a pessoa
marcou na lista (`choices`, por tipo de andar: chefe = andar de dezena, comum = os demais). Sem marcação, ou com a
Torre desligada, não responde nada: a escolha fica com a pessoa (ou com o tempo do jogo). Quando o jogo lista as
opções do andar, vale a primeira marcada que ele oferece; as opções vistas ficam guardadas para a lista crescer.
Com "Escolher o Pokémon pelo tipo do andar" ligado, a cada andar lido a conta põe em campo o Pokémon da equipe sem
fraqueza contra os inimigos (e, entre eles, o de maior vantagem; ver tower_matchup.py) via `team.active`, e devolve o
líder anterior quando a Torre acaba. Só age quando o jogo informa os tipos dos inimigos no próprio evento do andar.
Vantagens do chefe que pedem um Pokémon (reviver, AoE 3×3): o alvo é escolhido por conta (`towerextra:{n}`) e só vai
ao jogo no formato que a própria janela do jogo já mostrou ao app (`learn_frame`); nada é inventado.
No andar de chefe, com "prioridade do chefe" ligada (`boss`, ver tower_boss.py), três blocos (reviver, curar, AoE 3×3) são
avaliados na ordem escolhida, por slot da equipe; se nada servir, ou o jogo recusar, ou o tempo do modal estiver
acabando, a conta cai sempre em "curar a equipe".
Com a Torre em andamento a conta fica "ocupada": a fila de hunt e a proteção anti-wipe esperam, para ninguém tirar
a conta da Torre.

Reserva de token: com "guardar token do Raid" ligado e o Raid ligado, a Torre nunca usa o último token.
Config em `settings`: `towerraid:{n}` (JSON). Tudo o que faz vai para `events`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from collections import deque
from typing import TYPE_CHECKING, Callable

import tower_boss
from market_buy import buy_cheapest
from tasks import dropped

if TYPE_CHECKING:
    from connection import AccountConnection
    from store import Store

log = logging.getLogger("tower_raid")

TOKEN_ID = 70000
TARGETS = (10, 20, 30, 40, 50, 60, 100)
JITTER_MAX_S = 20 * 60
BUSY_MAX_S = 2 * 3600       # trava de segurança: a Torre nunca segura a conta mais que isso
CHECK_S = 15.0
INFO_EVERY_S = 30.0
DEFAULT_CHOICES = {"chefe": ["cura"], "comum": ["dano"]}
# Tirado do próprio jogo (pokeidle.io/shared/torre.mjs): o evento do andar só traz o tipo, não a lista.
OFFICIAL_OPTIONS = {"comum": ("dano", "defesa"), "chefe": ("cura", "reviver", "aoe")}
KNOWN_OPTIONS = ("dano", "cura", "defesa", "reviver", "aoe")
TARGET_FIELD = {"reviver": "pokemonId", "aoe": "pokemonId"}     # o jogo manda o alvo neste campo
END_REASONS = {"alvo": "cheguei ao andar escolhido", "topo": "subi a torre inteira", "derrota": "derrota",
               "desistiu": "desistência", "saiu": "saída da Torre", "area": "a conta mudou de área",
               "dia": "o dia da Torre virou", "erro": "erro do jogo"}
LEAD_SETTLE_S = 20.0        # depois de sair, o jogo ainda pode mexer no líder
LEAD_GIVE_UP_S = 600.0
FLOOR_KINDS = ("chefe", "comum")
STRATEGIES = ("dano", "defesa")      # o lado escolhido na aba Torre, por conta e por andar
# Qual opção do jogo (pelo id) atende cada lado. Nada é inventado: só sai o que o jogo ofereceu ou o app já conhece.
STRATEGY_OPTION = {"dano": re.compile(r"dano|damage|ataque|atk|for[cç]a", re.I),
                   "defesa": re.compile(r"def|tank|escudo|shield|armad|resist|recebid|[-−]\s*\d+\s*%", re.I)}
TEXT_KEYS = ("nome", "label", "titulo", "texto", "desc", "descricao")
MAX_FLOOR = 100
OPTION_ID = re.compile(r"^[\w\-]{1,40}$")
OPTION_KEYS = ("opcoes", "opções", "options", "escolhas")
MAX_SEEN = 24
ENEMY_KEYS = ("inimigos", "enemies", "selvagens", "monstros", "pokemons")
ENEMY_FLOOR_KINDS = ("torreEntrou", "torreAndar", "torreProximo", "torreLimpo")
LEAD_RETRY_S = 20.0
RESET_HOUR = 18             # a Torre do jogo libera uma nova entrada às 18:00
DAY_S = 86400
LATE_CUTOFF_S = 23 * 3600   # atrasada, não entra na última hora antes do reset
LATE_GRACE_S = 3600         # a não ser que o próprio horário escolhido caia nessa última hora
SHORTAGE = ("skip", "max", "buy")
CENTER_WAIT_S = 60          # quanto esperar o jogo pôr a conta no Centro
CONFIRM_S = 45              # quanto esperar o jogo confirmar a entrada
ENTRY_RETRY_S = 300         # depois de uma entrada que não deu certo
BUY_RETRY_S = 300           # entre duas tentativas de compra
ARRIVAL_WAIT_S = 900        # tempo que o token comprado pode levar para aparecer no inventário
BOSS_FALLBACK_S = 9.0       # no chefe, sem a batalha andar depois da escolha, volta para "curar a equipe"
BOSS_ERROR_S = 6.0          # uma recusa do jogo até esse tempo depois do envio vale para a escolha enviada
TOWER_MIN_PER_FLOOR = 1.5   # estimativa de quanto a Torre segura a conta por andar (usada nos choques de horário)


def tower_minutes(target: int) -> int:
    """Quanto tempo, em minutos, uma subida até `target` costuma levar (estimativa)."""
    return max(10, round(int(target) * TOWER_MIN_PER_FLOOR))


def tower_cost(target: int) -> int:
    return 10 if target == 100 else target // 10


def tower_day_start(now: float) -> float:
    """O reset das 18:00 que abriu o dia da Torre em que `now` está."""
    lt = time.localtime(now)
    reset = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, RESET_HOUR, 0, 0, 0, 0, -1))
    if now < reset:
        reset = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - 1, RESET_HOUR, 0, 0, 0, 0, -1))
    return reset


def _int_in(value, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


class TowerRaid:
    def __init__(self, conn: "AccountConnection", store: "Store", *, clock: Callable[[], float] = time.time,
                 rng: random.Random | None = None) -> None:
        self.conn, self.store, self.clock = conn, store, clock
        self.rng = rng or random.Random()
        self.events: deque[dict] = deque(maxlen=50)
        self.info: dict | None = None
        self.jitter_s = 0
        self._jitter_day = ""
        self._entered_day = ""
        self._entered_at = 0.0
        self._entry: dict | None = None    # entrada em andamento: {"stage", "at", "target", "day", "asked"}
        self._retry_at = float("-inf")
        self._home: str | None = None      # a hunt de antes da Torre
        self._info_at = 0.0
        self._pending: list[dict] = []
        self._warned: tuple[str, str] = ("", "")
        self._buy_at = float("-inf")
        self._arriving = (0, 0.0)          # (saldo esperado depois da compra, até quando esperar)
        self._floor: dict | None = None    # o andar lido do jogo: {"andar", "enemies": [[tipos], ...]}
        self._floor_done = ""              # o andar (como texto) para o qual o líder já foi escolhido
        self._left_at = float("-inf")                        # quando a última subida acabou
        self._lead_centered = False
        self._lead_try = float("-inf")
        self._blind_warned = False
        self._buffed: set[int] = set()                       # Pokémon que já levaram o AoE 3×3 nesta subida
        self._refused: set[tuple[str, int | None]] = set()   # (opção, Pokémon) que o jogo recusou nesta subida
        self._sent: dict | None = None                       # a última escolha do chefe, até a batalha andar
        self._last_battle = float("-inf")
        self._no_frame_warned: set[str] = set()

    # ------------------------------------------------------------ config
    @property
    def _key(self) -> str:
        return f"towerraid:{self.conn.acc.index}"

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        price = raw.get("maxTokenPrice")
        return {"raid": bool(raw.get("raid")), "tower": bool(raw.get("tower")),
                "target": raw.get("target") if raw.get("target") in TARGETS else 10,
                "hour": raw["hour"] if _int_in(raw.get("hour"), 0, 23) else RESET_HOUR,
                "minute": raw["minute"] if _int_in(raw.get("minute"), 0, 59) else 0,
                "jitter": raw["jitter"] if _int_in(raw.get("jitter"), 0, JITTER_MAX_S // 60) else JITTER_MAX_S // 60,
                "keepRaidToken": raw.get("keepRaidToken", True) is not False,
                "onShortage": raw.get("onShortage") if raw.get("onShortage") in SHORTAGE else "skip",
                "maxTokenPrice": price if _int_in(price, 0, 10**12) else 0,
                "choices": self._clean_choices(raw.get("choices")), "smart": bool(raw.get("smart")),
                "targets": self.targets(), **self._floor_config(raw)}

    # ------------------------------------------------------------ andares e blocos de chefe
    def _floor_config(self, raw: dict) -> dict:
        """Estratégia, lado de cada andar e um bloco de chefe por dezena até o andar máximo (`target`)."""
        target = raw.get("target") if raw.get("target") in TARGETS else 10
        stored = self._stored_blocks(raw)
        blocks = {str(k): self._block(stored, k) for k in range(10, target + 1, 10)}
        floors = raw.get("floors") if isinstance(raw.get("floors"), dict) else {}
        return {"strategy": raw.get("strategy") if raw.get("strategy") in STRATEGIES else None,
                "floors": {k: v for k, v in floors.items() if str(k).isdigit() and 1 <= int(k) <= MAX_FLOOR and v in STRATEGIES},
                "bossBlocks": blocks, "boss": blocks["10"]}

    def _stored_blocks(self, raw: dict) -> dict[str, dict]:
        """Os blocos gravados. O que era salvo antes (um só `boss`) é o bloco do andar 10."""
        saved = raw.get("bossBlocks") if isinstance(raw.get("bossBlocks"), dict) else {}
        out = {k: self._boss(v) for k, v in saved.items() if str(k).isdigit() and int(k) % 10 == 0 and 10 <= int(k) <= MAX_FLOOR}
        if "10" not in out and isinstance(raw.get("boss"), dict):
            out["10"] = self._boss(raw["boss"])
        return out

    def _block(self, stored: dict[str, dict], andar: int) -> dict:
        """O bloco da dezena do andar; sem um próprio, vale o da dezena de baixo mais próxima (ou o padrão)."""
        for k in range((andar + 9) // 10 * 10, 0, -10):
            if str(k) in stored:
                return stored[str(k)]
        return self._boss(None)

    def _raw(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            return {}
        return raw if isinstance(raw, dict) else {}

    def block_for(self, andar: int) -> dict:
        return self._block(self._stored_blocks(self._raw()), andar)

    @staticmethod
    def _boss(raw) -> dict:
        try:
            return tower_boss.clean(raw)
        except ValueError:
            return tower_boss.clean({})             # gravado errado: volta ao padrão (curar a equipe)

    # ------------------------------------------------------------ alvos por conta (reviver / AoE)
    @property
    def _extra_key(self) -> str:
        return f"towerextra:{self.conn.acc.index}"

    def targets(self) -> dict:
        """{opção: id do Pokémon alvo}, só desta conta (os ids de Pokémon não valem em outra)."""
        try:
            raw = json.loads(self.store.get_setting(self._extra_key) or "{}")
        except ValueError:
            return {}
        t = raw.get("targets") if isinstance(raw, dict) else None
        return {k: v for k, v in t.items() if isinstance(k, str) and OPTION_ID.match(k) and _int_in(v, 1, 10**12)} if isinstance(t, dict) else {}

    # ------------------------------------------------------------ formato visto na janela do jogo
    @property
    def _frames_key(self) -> str:
        return f"towerraid_frames:{self.conn.acc.index}"

    def frames(self) -> dict:
        """{opção: nome do campo que leva o id do Pokémon alvo}, aprendido de `torre.escolher` que a janela enviou."""
        try:
            raw = json.loads(self.store.get_setting(self._frames_key) or "{}")
        except ValueError:
            return {}
        learned = {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str) and OPTION_ID.match(v)} if isinstance(raw, dict) else {}
        return {**TARGET_FIELD, **learned}

    def learn_frame(self, msg: dict) -> None:
        """A pessoa escolheu uma vantagem pela janela do jogo: guarda qual campo levou o id de um Pokémon dela."""
        opt = msg.get("opcao")
        if not isinstance(opt, str) or not OPTION_ID.match(opt):
            return
        ids = {p.get("id") for p in (self.conn.estado.get("pokemons") or []) if isinstance(p, dict)}
        keys = [k for k, v in msg.items() if k not in ("t", "opcao") and isinstance(k, str) and OPTION_ID.match(k)
                and isinstance(v, int) and not isinstance(v, bool) and v in ids]
        self._remember([opt])
        if len(keys) == 1 and self.frames().get(opt) != keys[0]:
            self.store.set_setting(self._frames_key, json.dumps({**self.frames(), opt: keys[0]}))

    def _clean_choices(self, raw) -> dict:
        """As opções marcadas por tipo de andar. Sem nada gravado vale o padrão antigo (cura no chefe, dano nos demais)."""
        if not isinstance(raw, dict):
            return {k: list(v) for k, v in DEFAULT_CHOICES.items()}
        out = {}
        for kind in FLOOR_KINDS:
            ids = raw.get(kind)
            out[kind] = [i for i in dict.fromkeys(ids) if isinstance(i, str) and OPTION_ID.match(i)] if isinstance(ids, list) else list(DEFAULT_CHOICES[kind])
        return out

    # ------------------------------------------------------------ opções vistas no jogo
    @property
    def _seen_key(self) -> str:
        return f"towerraid_seen:{self.conn.acc.index}"

    def seen_options(self) -> list[str]:
        try:
            raw = json.loads(self.store.get_setting(self._seen_key) or "[]")
        except ValueError:
            return []
        return [i for i in raw if isinstance(i, str) and OPTION_ID.match(i)] if isinstance(raw, list) else []

    def options(self) -> list[dict]:
        """A lista da tela: as conhecidas primeiro, depois as que o jogo já ofereceu a esta conta."""
        ids = list(KNOWN_OPTIONS) + [i for i in self.seen_options() if i not in KNOWN_OPTIONS]
        return [{"id": i, "seen": i in self.seen_options()} for i in ids]

    @staticmethod
    def offered(escolha: dict) -> list[str]:
        """As opções que o jogo lista no próprio evento do andar ([] quando ele não lista nenhuma)."""
        for key in OPTION_KEYS:
            items = escolha.get(key)
            if not isinstance(items, list):
                continue
            ids = []
            for it in items:
                if isinstance(it, dict):
                    it = it.get("id") or it.get("opcao") or it.get("nome")
                if isinstance(it, str) and OPTION_ID.match(it):
                    ids.append(it)
            return list(dict.fromkeys(ids))
        return []

    @staticmethod
    def option_texts(escolha: dict) -> dict[str, str]:
        """{id: id + o texto que o jogo mostra}, para reconhecer "+10% de dano" e "-10% de dano recebido"."""
        out: dict[str, str] = {}
        for key in OPTION_KEYS:
            for it in escolha.get(key) if isinstance(escolha.get(key), list) else []:
                if not isinstance(it, dict):
                    continue
                opt = it.get("id") or it.get("opcao") or it.get("nome")
                if isinstance(opt, str):
                    out[opt] = " ".join([opt] + [str(it[k]) for k in TEXT_KEYS if isinstance(it.get(k), str)])
        return out

    @staticmethod
    def side_of(option: str, text: str = "") -> str | None:
        """"dano", "defesa" ou None. Defesa vem antes: "dano recebido" também fala em dano."""
        if tower_boss.kind_of(option):
            return None
        for side in ("defesa", "dano"):
            if STRATEGY_OPTION[side].search(text or option):
                return side
        return None

    def _remember(self, ids: list[str]) -> None:
        seen = self.seen_options()
        new = [i for i in ids if i not in seen and i not in KNOWN_OPTIONS]
        if new:
            self.store.set_setting(self._seen_key, json.dumps((seen + new)[-MAX_SEEN:]))

    def configure(self, **patch) -> None:
        raw = self._raw()
        cfg = {**self.config(), **patch}
        if cfg["target"] not in TARGETS:
            raise ValueError("O andar-alvo da Torre deve ser 10, 20, 30, 40, 50, 60 ou 100.")
        if not _int_in(cfg["hour"], 0, 23):
            raise ValueError("A hora vai de 0 a 23.")
        if not _int_in(cfg["minute"], 0, 59):
            raise ValueError("Os minutos vão de 0 a 59.")
        if not _int_in(cfg["jitter"], 0, JITTER_MAX_S // 60):
            raise ValueError("O atraso aleatório vai de 0 a 20 minutos.")
        if cfg["onShortage"] not in SHORTAGE:
            raise ValueError("Escolha o que fazer quando faltar Boss Token.")
        if not _int_in(cfg["maxTokenPrice"], 0, 10**12):
            raise ValueError("O preço máximo do token não pode ser negativo.")
        ch = cfg["choices"]
        if not isinstance(ch, dict) or set(ch) != set(FLOOR_KINDS) or not all(isinstance(ch[k], list) for k in FLOOR_KINDS):
            raise ValueError("As escolhas da Torre devem trazer uma lista para chefe e outra para andar comum.")
        valid = {o["id"] for o in self.options()}
        for kind in FLOOR_KINDS:
            if any(not isinstance(i, str) or i not in valid for i in ch[kind]):
                raise ValueError("Opção da Torre desconhecida: marque só as da lista.")
            ch[kind] = list(dict.fromkeys(ch[kind]))
        if cfg["onShortage"] == "buy" and cfg["maxTokenPrice"] < 1:
            raise ValueError("Para comprar token, defina o preço máximo em ouro por token.")
        targets = cfg.pop("targets", None) or {}
        if not isinstance(targets, dict) or any(k not in valid or not _int_in(v, 1, 10**12) for k, v in targets.items()):
            raise ValueError("Alvo da Torre inválido: use uma opção da lista e o id de um Pokémon da conta.")
        cfg["smart"] = bool(cfg.get("smart"))
        if cfg["strategy"] not in (None, *STRATEGIES):
            raise ValueError("A estratégia da Torre é Dano ou Defesa.")
        floors = cfg["floors"]
        if not isinstance(floors, dict) or any(not str(k).isdigit() or not 1 <= int(k) <= MAX_FLOOR or v not in STRATEGIES
                                               for k, v in floors.items()):
            raise ValueError("Cada andar (de 1 a 100) só pode ser Dano ou Defesa.")
        stored = self._stored_blocks(raw)
        changed = dict(patch.get("bossBlocks") or {})
        if "boss" in patch and "10" not in changed:
            changed["10"] = patch["boss"]
        for k, v in changed.items():
            if not str(k).isdigit() or int(k) % 10 or not 10 <= int(k) <= MAX_FLOOR or not isinstance(v, dict):
                raise ValueError("Bloco de chefe inválido: use os andares 10, 20, 30… até 100.")
            stored[str(k)] = tower_boss.clean(v)
        cfg["bossBlocks"] = stored
        cfg["boss"] = self._block(stored, 10)
        # marcado quando veio da aba Torre: um perfil de atividades aplicado depois não apaga estes ajustes
        cfg["custom"] = bool(raw.get("custom") or patch.keys() & {"strategy", "floors", "bossBlocks", "target"})
        self.store.set_setting(self._extra_key, json.dumps({"targets": targets}))
        self.store.set_setting(self._key, json.dumps(cfg))
        self._log("Configuração salva.")

    def _log(self, text: str) -> None:
        self.events.append({"ts": int(self.clock() * 1000), "text": text})
        log.info("[%s] Torre: %s", self.conn.acc.name, text)

    def card(self) -> dict:
        i = self.info or {}
        return {**self.config(), "options": self.options(), "frames": self.frames(), "team": self.team_view(),
                "floor": self._floor and {"andar": self._floor["andar"], "types": self._floor["enemies"]},
                "tokens": self.tokens(), "busy": bool(getattr(self.conn, "tower_busy", False)),
                "tower_open": i.get("ligada"), "usedToday": i.get("usadaHoje"), "next": self.schedule(),
                "log": list(self.events)[-15:]}

    # ------------------------------------------------------------ horário
    def _start_offset(self, cfg: dict, day: str) -> int:
        """Segundos depois do reset em que a conta pode entrar, com o atraso sorteado para aquele dia."""
        if self._jitter_day != day:
            self._jitter_day, self.jitter_s = day, self.rng.randint(0, cfg["jitter"] * 60)
        base = ((cfg["hour"] - RESET_HOUR) % 24) * 3600 + cfg["minute"] * 60
        return min(base + min(self.jitter_s, cfg["jitter"] * 60), DAY_S - 60)

    def schedule(self) -> dict:
        """A próxima Torre da conta, para o card. `at` em milissegundos."""
        cfg = self.config()
        if not cfg["tower"]:
            return {"state": "off", "at": None}
        if getattr(self.conn, "tower_busy", False):
            return {"state": "andamento", "at": None}
        now = self.clock()
        start = tower_day_start(now)
        day = time.strftime("%Y-%m-%d", time.localtime(start))
        at = start + self._start_offset(cfg, day)
        if (self.info or {}).get("usadaHoje") or self._entered_day == day:
            base = ((cfg["hour"] - RESET_HOUR) % 24) * 3600 + cfg["minute"] * 60
            return {"state": "feita", "at": int((tower_day_start(start + DAY_S + 3600) + base) * 1000)}
        return {"state": "agendada" if now < at else "pendente", "at": int(at * 1000)}

    # ------------------------------------------------------------ progresso do dia (selo do card)
    def _day(self) -> str:
        return time.strftime("%Y-%m-%d", time.localtime(tower_day_start(self.clock())))

    def done_today(self) -> int:
        """O andar mais alto já limpo no dia da Torre de hoje (0 se nenhum)."""
        try:
            raw = json.loads(self.store.get_setting(f"towerday:{self.conn.acc.index}") or "{}")
            return int(raw["floor"]) if raw.get("day") == self._day() else 0
        except (ValueError, TypeError, KeyError, AttributeError):
            return 0

    def _note_floor(self, floor) -> None:
        if isinstance(floor, (int, float)) and floor > self.done_today():
            self.store.set_setting(f"towerday:{self.conn.acc.index}", json.dumps({"day": self._day(), "floor": int(floor)}))

    def tokens(self) -> int:
        return int((self.conn.estado.get("items") or {}).get(str(TOKEN_ID), 0) or 0)

    # ------------------------------------------------------------ frames
    def handle_frame(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "torre" and isinstance(msg.get("info"), dict):
            self.info = msg["info"]
            if self._entry is not None and (self.info.get("ativa") or (self._entry["stage"] == "sent" and self.info.get("usadaHoje"))):
                self._confirm_entry()
            if self._entry is not None:
                return                                              # ainda entrando: nada terminou
            if self.conn.tower_busy and not self.info.get("ativa") and self.clock() - self._entered_at >= 30:
                self._log("A Torre terminou: a conta voltou ao normal.")
                self._leave()
            elif self.info.get("ativa") and not self.conn.tower_busy:
                self.conn.tower_busy, self._entered_at = True, self.clock()    # entrou pela janela do jogo (ou antes de abrir o app)
                self._new_run()
                self._remember_lead()
        elif t == "erro" and str(msg.get("chave") or "").startswith("torre"):
            if self._entry is not None:
                if self._entry["stage"] == "sent":
                    self._entry_failed(f"o jogo recusou a entrada ({str(msg.get('chave'))[:60]})")
            elif self._sent is not None:
                self._boss_refused()
        elif t == "batalha":
            self._last_battle = self.clock()
            for ev in msg.get("ev") or []:
                if not isinstance(ev, dict):
                    continue
                if ev.get("k") in ENEMY_FLOOR_KINDS and self._entry is not None:
                    self._confirm_entry()
                if ev.get("k") in ENEMY_FLOOR_KINDS:
                    self._read_floor(ev)
                    if ev.get("k") != "torreLimpo":
                        self._sent = None                          # o andar seguinte começou: a escolha anterior foi aceita
                if ev.get("k") == "torreFim":
                    self._tower_ended(ev)
                if ev.get("k") == "torreLimpo":
                    self._note_floor(ev.get("andar"))
                if ev.get("k") == "torreEntrou":
                    if not self.conn.tower_busy:
                        self._entered_at = self.clock()
                        self._new_run()
                        self._remember_lead()
                    self.conn.tower_busy = True
                elif ev.get("k") == "torreLimpo" and isinstance(ev.get("escolha"), dict) and not ev.get("ultimo"):
                    offered = self.offered(ev["escolha"])
                    self._remember(offered)                      # só aprende; nunca envia nada por isso
                    if self.config()["tower"]:                   # Torre desligada: a escolha é da pessoa, não do bot
                        andar = int(ev.get("andar") or 0)
                        listed = bool(offered)
                        if not listed:
                            tipo = ev["escolha"].get("tipo")
                            tipo = tipo if tipo in OFFICIAL_OPTIONS else ("chefe" if andar % 10 == 0 else "comum")
                            offered = list(OFFICIAL_OPTIONS[tipo])
                        choice = {"andar": andar, "offered": offered, "sent": self.clock(), "texts": self.option_texts(ev["escolha"]),
                                  "raw": {k: v for k, v in ev["escolha"].items() if k != "ate"}}
                        same = next((p for p in self._pending if p["andar"] == andar), None)
                        if same is None:
                            self._pending.append(choice)
                        elif listed:
                            same.update(choice)                   # as opções chegaram depois

    # ------------------------------------------------------------ fim da subida e líder
    def _tower_ended(self, ev: dict) -> None:
        motivo = str(ev.get("motivo") or "erro")[:20]
        andar = ev.get("andarMax") or ev.get("andar") or "?"
        self._log(f"Saí da Torre no andar {andar}: {END_REASONS.get(motivo, 'motivo desconhecido')} (jogo: {motivo}).")
        if self._entry is not None:
            self._confirm_entry()
        self.info = {**(self.info or {}), "ativa": False}
        self._leave()

    def _leave(self) -> None:
        self.conn.tower_busy = False
        self._floor = None
        self._pending.clear()
        self._new_run()
        self._left_at, self._lead_try, self._lead_centered = self.clock(), float("-inf"), False
        self._go_home()

    @property
    def _lead_key(self) -> str:
        return f"towerlead:{self.conn.acc.index}"

    def _saved_lead(self) -> int | None:
        try:
            raw = json.loads(self.store.get_setting(self._lead_key) or "{}")
        except ValueError:
            return None
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), int) or self.clock() - float(raw.get("at") or 0) > DAY_S:
            return None
        return raw["id"]

    def _remember_lead(self) -> None:
        """Guarda o líder de antes da subida (no banco, para valer mesmo se o app reiniciar no meio)."""
        lead = self.conn.estado.get("activeId")
        if isinstance(lead, int) and self._saved_lead() is None:
            self.store.set_setting(self._lead_key, json.dumps({"id": lead, "at": self.clock()}))

    async def _restore_lead(self, now: float) -> None:
        from anti_wipe import team_of

        before = self._saved_lead()
        if before is None or self._entry is not None or (self.info or {}).get("ativa") or not self.conn.can_send:
            return
        est, since = self.conn.estado, now - self._left_at
        if est.get("activeId") == before:
            if since >= LEAD_SETTLE_S:
                self.store.set_setting(self._lead_key, "")
            return
        mon = next((p for p in team_of(est) if p.get("id") == before), None)
        if mon is None or (LEAD_GIVE_UP_S < since != float("inf")):
            self.store.set_setting(self._lead_key, "")
            self._log("Não consegui devolver o líder de antes da Torre: " + ("ele não está mais na equipe." if mon is None else "passou de 10 min."))
            return
        if (mon.get("hp") or 0) <= 0:                          # desmaiado: cura no Centro e tenta de novo
            if not self._lead_centered and not est.get("noCentro") and self.conn.combat_lock_ms() <= 0:
                self._lead_centered = True
                await self.conn.hunt.go_to_center()
            return
        if now - self._lead_try >= LEAD_RETRY_S:
            self._lead_try = now
            await self._send({"t": "team.active", "pokemonId": before})
            self._log("A Torre acabou: devolvendo o líder de antes.")

    # ------------------------------------------------------------ andar: inimigos e tipos
    @staticmethod
    def enemies_of(ev: dict) -> list[list[str]]:
        """Os tipos de cada inimigo do andar, quando o evento os traz (`tipos`/`types` por inimigo). [] se não trouxer."""
        from tower_matchup import norm_types

        for src in (ev, ev.get("proximo") if isinstance(ev.get("proximo"), dict) else {}):
            for key in ENEMY_KEYS:
                items = src.get(key)
                if isinstance(items, list):
                    found = [norm_types(i.get("tipos") or i.get("types")) for i in items if isinstance(i, dict)]
                    found = [f for f in found if f]
                    if found:
                        return found
        return []

    def _read_floor(self, ev: dict) -> None:
        enemies = self.enemies_of(ev)
        if enemies:
            nxt = ev.get("proximo") if isinstance(ev.get("proximo"), dict) else None
            if nxt is not None:                                   # "andar limpo" que já traz o próximo
                andar = nxt.get("andar") or int(ev.get("andar") or 0) + 1
            else:
                andar = ev.get("andar") or 0
            self._floor = {"andar": int(andar) if isinstance(andar, (int, float)) else 0, "enemies": enemies}
        elif self.config()["smart"] and not self._blind_warned:
            self._blind_warned = True
            self._log("O jogo não trouxe os tipos dos inimigos do andar (campos: " + ", ".join(sorted(str(k) for k in ev))[:160]
                      + "): não troco o Pokémon por tipo.")

    def team_view(self) -> list[dict]:
        from anti_wipe import team_of

        return [{"id": p.get("id"), "name": p.get("nome"), "level": p.get("level") or 0, "hp": p.get("hp") or 0,
                 "maxHp": p.get("maxHp") or 0, "slot": n, "speciesId": p.get("speciesId"),
                 "types": p.get("tipos") or []} for n, p in enumerate(team_of(self.conn.estado), start=1)]

    async def adjust_lead(self) -> None:
        """Põe em campo o melhor Pokémon da equipe contra o andar lido; devolve o líder de antes quando a Torre acaba."""
        from actions_api import can_use
        from anti_wipe import team_of
        from tower_matchup import pick

        est, now = self.conn.estado, self.clock()
        if not self.conn.tower_busy:
            await self._restore_lead(now)
            return
        if not self.config()["smart"] or not self._floor or not self.conn.can_send or now - self._lead_try < LEAD_RETRY_S:
            return
        key = f"{self._floor['andar']}:{self._floor['enemies']}"
        if key == self._floor_done:
            return
        level = int(est.get("level") or 0)
        team = [p for p in team_of(est) if can_use(level, p)]
        best = pick(team, self._floor["enemies"])
        self._floor_done = key
        if best is None:
            self._log(f"Andar {self._floor['andar']}: não achei Pokémon da equipe com tipos conhecidos; deixei como está.")
            return
        mon = best["pokemon"]
        if mon.get("id") == est.get("activeId"):
            return
        self._lead_try = now
        self._remember_lead()
        await self._send({"t": "team.active", "pokemonId": mon["id"]})
        why = ("sem fraqueza" if not best["weak"] else "fraco só a " + "/".join(best["weak"])) + f", vantagem x{best['advantage']:g}"
        self._log(f"Andar {self._floor['andar']}: {mon.get('nome')} ({'/'.join(best['types'])}) entra em campo: {why}.")

    # ------------------------------------------------------------ ações
    async def _send(self, frame: dict) -> None:
        await self.conn.hunt._ws.send(json.dumps(frame))

    def pick(self, andar: int, offered: list[str]) -> str | None:
        """A opção a enviar: a primeira marcada para este tipo de andar (e, se o jogo listou as opções, que ele ofereça)."""
        kind = "chefe" if andar % 10 == 0 else "comum"
        sendable = {o["id"] for o in self.options()}      # nunca manda uma opção que nem o jogo nem o app conhecem
        for opt in self.config()["choices"][kind]:
            if kind == "comum" and tower_boss.kind_of(opt):
                continue                                  # curar, reviver e AoE só existem no andar de chefe
            if opt in sendable and (not offered or opt in offered) and self.target_ready(opt)[0]:
                return opt
        return None

    def target_ready(self, opt: str) -> tuple[bool, str]:
        """(pode enviar, motivo). Opção que leva um Pokémon (reviver, AoE) só sai com alvo marcado e formato conhecido."""
        needs = opt in self.frames() or opt in self.targets()
        if not needs:
            return True, ""
        if opt not in self.targets():
            return False, f"marque o Pokémon alvo de {opt}"
        if opt not in self.frames():
            return False, f"ainda não sei mandar o alvo de {opt}: escolha uma vez pela janela do jogo e eu aprendo o formato"
        target = self.targets()[opt]
        if not any(p.get("id") == target for p in self.conn.estado.get("pokemons") or [] if isinstance(p, dict)):
            return False, f"o Pokémon alvo de {opt} não está mais na conta"
        return True, ""

    def pick_side(self, andar: int, side: str, offered: list[str], texts: dict[str, str] | None = None) -> str | None:
        """A opção do lado escolhido (Dano ou Defesa) entre as que o jogo listou (ou as que o app já conhece)."""
        sendable = [o["id"] for o in self.options()]
        pool = [o for o in (offered or sendable) if o in sendable and self.target_ready(o)[0]]
        texts = texts or {}
        found = next((o for o in pool if self.side_of(o, texts.get(o, "")) == side), None)
        return found

    async def answer_choices(self, delay: bool = True) -> None:
        if not self.config()["tower"]:
            self._pending.clear()                 # Torre desligada: nada pendente vale, nem se ligarem depois
            return
        while self._pending:
            if delay:
                await asyncio.sleep(self.rng.uniform(1.0, 3.0))   # antes de decidir: dá tempo de as opções chegarem
                if not self.config()["tower"]:                    # desligaram durante a espera
                    self._pending.clear()
                if not self._pending:
                    return
            p = self._pending.pop(0)
            if p["andar"] % 10 == 0 and (block := self.block_for(p["andar"]))["on"]:
                await self._answer_boss(p, block, delay)
                continue
            cfg = self.config()
            # o lado da estratégia vale nos andares comuns; no de chefe, sem bloco ligado, só a escolha do próprio andar
            side = cfg["floors"].get(str(p["andar"])) or (cfg["strategy"] if p["andar"] % 10 else None)
            opt = self.pick_side(p["andar"], side, p.get("offered") or [], p.get("texts")) if side else None
            if opt is None and p["andar"] % 10 == 0:
                opt = self.pick(p["andar"], p.get("offered") or [])   # no chefe não há Dano nem Defesa: vale a escolha de chefe
            elif side:
                if opt is None:
                    seen = ", ".join(p.get("offered") or []) or "nenhuma listada"
                    self._log(f"Andar {p['andar']} limpo: o jogo não ofereceu {side.title()} ({seen}); deixei o jogo escolher. "
                              f"O jogo mandou: {self._raw_choice(p)}")
                    continue
            else:
                opt = self.pick(p["andar"], p.get("offered") or [])
            if opt is None:
                kind = "chefe" if p["andar"] % 10 == 0 else "comum"
                skipped = [self.target_ready(o)[1] for o in self.config()["choices"][kind] if not self.target_ready(o)[0]]
                if skipped:
                    self._log(f"Andar {p['andar']} limpo: {skipped[0]}; deixei o jogo escolher.")
                elif p.get("offered") and self.config()["choices"][kind]:
                    self._log(f"Andar {p['andar']} limpo: nenhuma das opções marcadas apareceu ({', '.join(p['offered'])}); deixei o jogo escolher. "
                              f"O jogo mandou: {self._raw_choice(p)}")
                else:
                    self._log(f"Andar {p['andar']} limpo: nenhuma opção marcada para este andar; deixei o jogo escolher.")
                continue
            frame = {"t": "torre.escolher", "opcao": opt}
            if opt in self.targets() and opt in self.frames():
                frame[self.frames()[opt]] = self.targets()[opt]
            await self._send(frame)
            self._log(f"Andar {p['andar']} limpo: escolhi {opt}" + (f" (Pokémon {self.targets()[opt]})" if len(frame) > 2 else "") + ".")

    @staticmethod
    def _raw_choice(p: dict) -> str:
        return json.dumps(p.get("raw") or {}, ensure_ascii=False, default=str)[:240]

    # ------------------------------------------------------------ chefe: prioridade por slot
    def _new_run(self) -> None:
        self._buffed.clear()
        self._refused.clear()
        self._sent = None
        self._no_frame_warned.clear()

    def _boss_options(self, offered: list[str]) -> dict[str, str]:
        """Do que o jogo oferece (ou do que o app já conhece), o id de cada bloco: {"curar": "cura", ...}."""
        sendable = [o["id"] for o in self.options()]
        found: dict[str, str] = {}
        for opt in (offered or sendable):
            kind = tower_boss.kind_of(opt)
            if kind and kind not in found and opt in sendable:
                found[kind] = opt
        return found

    async def _answer_boss(self, p: dict, block: dict, delay: bool) -> None:
        from anti_wipe import team_of

        offered = p.get("offered") or []
        options = self._boss_options(offered)
        attempts = tower_boss.plan(block, team_of(self.conn.estado), options, self._buffed, self._refused)
        for a in attempts:
            opt, pid = a["option"], a["pokemon"]
            frame = {"t": "torre.escolher", "opcao": opt}
            if pid is not None:
                field = self.frames().get(opt)
                if field is None:
                    if opt not in self._no_frame_warned:
                        self._no_frame_warned.add(opt)
                        self._log(f"Andar {p['andar']}: ainda não sei mandar o alvo de {opt}: escolha uma vez pela janela do jogo e eu aprendo o formato; "
                                  "passei para a próxima prioridade.")
                    continue
                frame[field] = pid
            if delay:
                await asyncio.sleep(self.rng.uniform(1.0, 3.0))
            await self._send(frame)
            if tower_boss.kind_of(opt) == "aoe" and pid is not None:
                self._buffed.add(pid)
            self._sent = {"andar": p["andar"], "option": opt, "pokemon": pid, "at": self.clock(), "offered": offered, "fallback": a["block"] == "curar"}
            self._log(f"Andar {p['andar']} (chefe): {a['why']} → {opt}" + (f" no Pokémon {pid}" if pid is not None else "") + ".")
            return
        self._log(f"Andar {p['andar']} (chefe): nenhuma prioridade serviu e o jogo não ofereceu curar a equipe; deixei o jogo escolher.")

    def _boss_refused(self) -> None:
        """O jogo recusou a escolha enviada (ex.: Pokémon que já tem o buff): tenta a próxima prioridade."""
        sent, self._sent = self._sent, None
        if sent is None or self.clock() - sent["at"] > BOSS_ERROR_S or sent.get("fallback"):
            return
        self._refused.add((sent["option"], sent["pokemon"]))
        if sent["pokemon"] is not None:
            self._buffed.discard(sent["pokemon"])
        self._log(f"O jogo recusou {sent['option']}: tento a próxima prioridade.")
        self._pending.insert(0, {"andar": sent["andar"], "offered": sent["offered"], "sent": self.clock()})

    async def _boss_timeout(self) -> None:
        """Sem a batalha andar depois da escolha, manda "curar a equipe": o modal nunca prende a Torre."""
        sent = self._sent
        if sent is None or sent.get("fallback") or not self.conn.tower_busy or not self.conn.can_send:
            return
        now = self.clock()
        if now - sent["at"] < BOSS_FALLBACK_S or self._last_battle > sent["at"]:
            return
        heal = self._boss_options(sent["offered"]).get("curar")
        self._sent = None
        if heal:
            await self._send({"t": "torre.escolher", "opcao": heal})
            self._log(f"Andar {sent['andar']} (chefe): o jogo não andou depois de {sent['option']}; mandei curar a equipe.")

    async def run_once(self) -> None:
        cfg = self.config()
        if not self.conn.can_send:
            return
        await self.entry_step()
        now = self.clock()
        if self.conn.tower_busy and now - self._entered_at > BUSY_MAX_S:
            self.conn.tower_busy = False
            self._new_run()
            self._log("Travas de segurança: a Torre passou de 2 h, soltei a conta.")
        if cfg["raid"]:
            await self._raid_step()
        if cfg["tower"]:
            if now - self._info_at >= INFO_EVERY_S:
                self._info_at = now
                await self._send({"t": "torre.info"})
            await self._tower_step(cfg, now)

    async def _raid_step(self) -> None:
        boss = self.conn.boss
        await boss.request_raid()
        r = boss.raid or {}
        ed = r.get("edicao") or {}
        if not (ed.get("inscricoesDe", 0) <= boss.raid_now_ms() < ed.get("inscricoesAte", 0)):
            return
        if (r.get("eu") or {}).get("inscrito"):
            return
        tok = r.get("token") or {}
        if self.tokens() < int(tok.get("qtd") or 1):
            return
        await boss.enroll_raid()
        self._log("Inscrito no Raid da semana.")

    async def _tower_step(self, cfg: dict, now: float) -> None:
        control = getattr(self.conn, "control", None)
        if control is not None and control.paused:
            return                      # pausa manual: não começa batalha enquanto a pessoa mexe na conta
        i = self.info
        if not i or not i.get("ligada") or i.get("usadaHoje") or i.get("ativa") or self.conn.tower_busy:
            return
        if self._entry is not None or now < self._retry_at:
            return
        prey = getattr(self.conn, "prey", None)
        if control is not None and control.prey_on and prey is not None and prey.schedule()["noTower"]:
            self._log_once(time.strftime("%Y-%m-%d", time.localtime(tower_day_start(now))),
                           "Torre adiada: a Prey está ativa e a regra “Não fazer Torre enquanto a Prey estiver ativa” está marcada.")
            return
        start = tower_day_start(now)
        day = time.strftime("%Y-%m-%d", time.localtime(start))
        if day == self._entered_day:
            return
        elapsed, due = now - start, self._start_offset(cfg, day)
        if elapsed < due or (elapsed >= LATE_CUTOFF_S and elapsed - due >= LATE_GRACE_S):
            return
        target = cfg["target"]
        reserve = 1 if (cfg["raid"] and cfg["keepRaidToken"]) else 0
        have = max(0, self.tokens() - reserve)
        missing = tower_cost(target) - have
        if missing > 0:
            if cfg["onShortage"] == "buy":
                await self._buy_tokens(missing, cfg["maxTokenPrice"], now)
                return
            affordable = [f for f in TARGETS if f < target and tower_cost(f) <= have]
            if cfg["onShortage"] != "max" or not affordable:
                self._log_once(day, f"Faltam {missing} Boss Token para o andar {target}: não entrei.")
                return
            target = max(affordable)
            self._log(f"Faltam {missing} Boss Token para o andar {cfg['target']}: vou até o andar {target}.")
        await self._start_entry(target, day, now)

    # ------------------------------------------------------------ entrada
    async def _start_entry(self, target: int, day: str, now: float) -> None:
        """Vai ao Centro Pokémon (se preciso) e pede a entrada. A conta fica ocupada enquanto isso."""
        in_center = bool(self.conn.estado.get("noCentro"))
        if not in_center and self.conn.combat_lock_ms() > 0:
            self._log_once(day, "Hora da Torre, mas a conta está em combate: espero para ir ao Centro Pokémon.")
            return
        self._remember_lead()
        session = getattr(self.conn.hunt, "session", None)
        self._home = None if in_center else (session.slug if session else self.conn.estado.get("huntSlug"))
        self.conn.queue_hunt(None)                       # uma troca na fila não pode puxar a conta do Centro
        self.conn.tower_busy, self._entered_at = True, now
        self._entry = {"stage": "going", "at": now, "target": target, "day": day, "asked": False}
        if in_center:
            await self._ask_entry(now)
        else:
            self._log("Indo ao Centro Pokémon para entrar na Torre.")
            await self.conn.hunt.go_to_center()

    async def _ask_entry(self, now: float) -> None:
        e = self._entry
        e.update(stage="sent", at=now)
        self._new_run()
        await self._send({"t": "torre.entrar", "alvo": e["target"]})
        self._log(f"Entrando na Torre até o andar {e['target']} (custo {tower_cost(e['target'])} token): aguardo o jogo confirmar.")

    async def entry_step(self) -> None:
        """Anda a entrada em andamento: chegou ao Centro, confirmou ou passou do tempo."""
        e = self._entry
        if e is None:
            return
        if not self.conn.can_send or not self.conn.tower_busy:          # caiu a conexão no meio
            self._entry, self.conn.tower_busy = None, False
            self._log("A conexão caiu no meio da entrada na Torre: tento de novo.")
            return
        now = self.clock()
        if e["stage"] == "going":
            if self.conn.estado.get("noCentro"):
                await self._ask_entry(now)
            elif now - e["at"] >= CENTER_WAIT_S:
                self._entry_failed("não consegui chegar ao Centro Pokémon")
        elif now - e["at"] >= CONFIRM_S:
            self._entry_failed("o jogo não confirmou a entrada")
        elif not e["asked"] and now - e["at"] >= 10:
            e["asked"] = True
            await self._send({"t": "torre.info"})

    def _confirm_entry(self) -> None:
        e, self._entry = self._entry, None
        self._entered_day = e["day"]
        self.conn.tower_busy = True
        self._new_run()
        self._log(f"Entrada na Torre confirmada pelo jogo (até o andar {e['target']}).")

    def _entry_failed(self, why: str) -> None:
        self._entry, self.conn.tower_busy = None, False
        self._retry_at = self.clock() + ENTRY_RETRY_S
        self._log(f"Não entrei na Torre: {why}. Tento de novo em {ENTRY_RETRY_S // 60} min.")
        self._go_home()

    def _go_home(self) -> None:
        home, self._home = self._home, None
        if home:
            self.conn.queue_hunt(home)

    def _log_once(self, day: str, text: str) -> None:
        if self._warned != (day, text):
            self._warned = (day, text)
            self._log(text)

    async def _buy_tokens(self, missing: int, max_price: int, now: float) -> None:
        """Compra os Boss Tokens mais baratos do Market, só em ouro e até `max_price` cada.
        A entrada na Torre acontece no ciclo seguinte, quando o token aparece no inventário."""
        expected, until = self._arriving
        if self.tokens() < expected and now < until:
            return
        if now - self._buy_at < BUY_RETRY_S:
            return
        self._buy_at = now
        before = self.tokens()
        bought = 0
        for qty, price in await buy_cheapest(self.conn, TOKEN_ID, missing, max_price):
            bought += qty
            self._log(f"Comprei {qty} Boss Token a {price} de ouro cada para a Torre.")
        if bought:
            self._arriving = (before + bought, now + ARRIVAL_WAIT_S)
        else:
            self._log(f"Não consegui comprar Boss Token (até {max_price} de ouro cada): tento de novo em 5 min.")

    async def run_forever(self) -> None:
        last = 0.0
        while True:
            try:
                await self.answer_choices()
                await self._boss_timeout()
                await self.entry_step()
                await self.adjust_lead()
                if time.monotonic() - last >= CHECK_S:
                    last = time.monotonic()
                    await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception as e:  # noqa: BLE001
                if dropped(e):
                    log.warning("[acc%s] Torre/Raid adiada: %s", self.conn.acc.index, e)
                else:
                    log.exception("[acc%s] falha na Torre/Raid", self.conn.acc.index)
            await asyncio.sleep(1.0)
