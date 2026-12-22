"""Itens raros coletados na sessão (soma dos aumentos de quantidade em estado.items).

Só conta aumentos: gastar/vender não desconta o que já foi coletado. O baseline é
refeito a cada `welcome` (reconexão), sem zerar os acumulados.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
import time

from drop_gate import DropGate, Gains
from item_labels import display_name, is_retired, item_icon_path, item_name

log = logging.getLogger(__name__)

# chave exposta no snapshot -> itemIds somados
TRACKED: dict[str, frozenset[int]] = {
    "boss": frozenset({70000}),   # Bronze Boss Token
    "key": frozenset({70011}),    # Fragmento de Chave
    "shinyStone": frozenset({70012}),  # Fragmento de Shiny Stone
    "bike": frozenset({70013}),   # Fragmento de Bicicleta
}


ITEM_LABELS: dict[str, str] = {
    "boss": "Bronze Boss Token",
    "key": "Fragmento de Chave",
    "shinyStone": "Fragmento de Shiny Stone",
    "bike": "Fragmento de Bicicleta",
}


def _counts(estado: dict) -> dict[str, int]:
    items = estado.get("items") or {}
    out = {}
    for key, ids in TRACKED.items():
        total = 0
        for iid in ids:
            try:
                total += int(items.get(str(iid), items.get(iid, 0)) or 0)
            except (TypeError, ValueError):
                pass
        out[key] = total
    return out


class SessionItems:
    def __init__(self, gate: DropGate | None = None) -> None:
        self.gained = {k: 0 for k in TRACKED}
        self._last: dict[str, int] | None = None
        self._gains = Gains(gate, "items") if gate is not None else None   # sem gate conta todo aumento (testes)

    def reset(self, estado: dict) -> None:
        """Novo baseline (welcome); mantém o acumulado."""
        self._last = _counts(estado)
        if self._gains is not None:
            self._gains.clear()

    def update(self, estado: dict) -> None:
        now = _counts(estado)
        if self._last is not None:
            for k, v in now.items():
                if v > self._last[k]:
                    if self._gains is None:
                        self.gained[k] += v - self._last[k]
                    else:                    # compra e devolução do Market não são drop: só vale com ficha de abate
                        self._gains.add(k, min(TRACKED[k]), ITEM_LABELS[k], v - self._last[k])
        self._last = now
        if self._gains is not None:
            for k, n in self._gains.settle().items():
                self.gained[k] += n


# Drops que valem Gemas: (chave, nome, ícone, itemId). Aparecem sempre na aba Sessão; os outros fragmentos,
# só depois de caírem.
GEM_DROPS: tuple[tuple[str, str, str | None, int | None], ...] = (
    ("bronze", "Bronze Boss Token", "site/assets/items/bronze_boss_token.png", 70000),
    ("bike", "Fragmento de Bicicleta", "/img/itens/fragmento-bicicleta.png", 70013),
    ("key", "Fragmento de Chave", "/img/itens/fragmento-chave.png", 70011),
    ("shinyStone", "Fragmento de Shiny Stone", "/img/itens/shiny-stone.png", 70012),
)
_FIXED_KEYS = frozenset(d[0] for d in GEM_DROPS)
_OTHER_FRAGMENT_IDS = frozenset({70014, 70015, 59194})     # Mega, Mega Shiny e Z-Move
_RETIRED_KEYS = frozenset({"silver", "gold"})              # contadores de versões anteriores
_LEGACY_KEYS = {"boss": "bronze", "key": "key", "shinyStone": "shinyStone", "bike": "bike"}


def drop_key(item_id: int, name: str) -> str | None:
    """Em qual contador o item entra; None se não é um drop que vale Gemas."""
    for key, _name, _icon, fixed_id in GEM_DROPS:
        if fixed_id == item_id:
            return key
    low = name.casefold()
    if is_retired(name):
        return None
    if "boss" in low and "token" in low:
        return "bronze" if "bronze" in low else f"i{item_id}"
    if item_id in _OTHER_FRAGMENT_IDS or "fragment" in low:
        return f"i{item_id}"
    return None


class SessionDrops:
    """Quanto de cada drop de Gemas entrou na mochila desde o início da sessão. Gastar ou vender não desconta."""

    def __init__(self, gate: DropGate | None = None) -> None:
        self.gained: dict[str, int] = {}
        self.info: dict[str, dict] = {}             # chave -> {name, icon} como o jogo mandou
        self._last: dict[str, int] | None = None
        self.last_settled: dict[str, int] = {}      # o que a última atualização contou como drop (vira linha do histórico)
        self._gains = Gains(gate, "drops") if gate is not None else None   # sem gate conta todo aumento (testes)

    def _read(self, estado: dict, server_items: dict) -> dict[str, int]:
        out: dict[str, int] = {}
        for raw_id, qty in (estado.get("items") or {}).items():
            try:
                iid, qty = int(raw_id), int(qty)
            except (TypeError, ValueError):
                continue
            server = server_items.get(iid) or {}
            name = display_name(server.get("name")) or item_name(iid)
            key = drop_key(iid, name)
            if key is None:
                continue
            out[key] = out.get(key, 0) + qty
            self.info[key] = {"name": name, "icon": server.get("icon") or item_icon_path(iid)}
        return out

    def reset(self, estado: dict, server_items: dict) -> None:
        """Novo ponto de partida (welcome); mantém o acumulado."""
        self._last = self._read(estado, server_items)
        if self._gains is not None:
            self._gains.clear()

    def clear(self, estado: dict, server_items: dict) -> None:
        """Zera o acumulado e recomeça a contar a partir de agora."""
        self.gained = {}
        self.reset(estado, server_items)

    def update(self, estado: dict, server_items: dict) -> bool:
        """True se caiu alguma coisa nova."""
        now = self._read(estado, server_items)
        new = {k: v - (self._last or {}).get(k, 0) for k, v in now.items()} if self._last is not None else {}
        self._last = now
        dropped = {k: n for k, n in new.items() if n > 0}
        if self._gains is not None:
            for key, n in dropped.items():
                self._gains.add(key, self._item_id(key), (self.info.get(key) or {}).get("name") or key, n)
            dropped = self._gains.settle()
        self.last_settled = dict(dropped)
        for key, n in dropped.items():
            self.gained[key] = self.gained.get(key, 0) + n
        return bool(dropped)

    def name_of(self, key: str) -> str:
        return (self.info.get(key) or {}).get("name") or key

    @staticmethod
    def _item_id(key: str) -> int:
        for k, _name, _icon, fixed_id in GEM_DROPS:
            if k == key and fixed_id is not None:
                return fixed_id
        return int(key[1:]) if key[:1] == "i" and key[1:].isdigit() else -1

    def rows(self) -> list[dict]:
        out = [{"key": key, "name": name, "icon": (self.info.get(key) or {}).get("icon") or icon,
                "qty": self.gained.get(key, 0)} for key, name, icon, _id in GEM_DROPS]
        extra = [{"key": key, "name": (self.info.get(key) or {}).get("name") or key,
                  "icon": (self.info.get(key) or {}).get("icon"), "qty": qty}
                 for key, qty in self.gained.items() if key not in _FIXED_KEYS and qty > 0]
        return out + sorted(extra, key=lambda r: r["name"])

    def dump(self) -> dict:
        return {"gained": dict(self.gained), "info": {k: self.info[k] for k in self.gained if k in self.info}}

    def load(self, data: dict | None, legacy: dict | None = None) -> None:
        """Retoma o que foi salvo. `legacy` é o formato da versão anterior (só 4 itens)."""
        if isinstance(data, dict):
            self.info = {str(k): v for k, v in (data.get("info") or {}).items() if isinstance(v, dict)}
            self.gained = {str(k): v for k, v in (data.get("gained") or {}).items()
                           if type(v) is int and v > 0 and str(k) not in _RETIRED_KEYS
                           and not is_retired((self.info.get(str(k)) or {}).get("name"))}
            return
        for old, new in _LEGACY_KEYS.items():
            value = (legacy or {}).get(old)
            if type(value) is int and value > 0:
                self.gained[new] = value


def hunt_is_outland(hunts: list, slug: str | None) -> bool | None:
    """True/False se a hunt é de Outland; None se não dá para saber (hunt fora do catálogo ou sem área)."""
    hunt = next((h for h in hunts if isinstance(h, dict) and h.get("slug") == slug), None)
    if not hunt:
        return None
    area, region = hunt.get("area"), hunt.get("regiao")
    if not (area or region):
        return None
    return any(str(v or "").lower().startswith("outland") for v in (area, region))

class ShinyTracker:
    """Conta resultados por slot e associa uma fuga à tentativa falha correspondente."""
    def __init__(self) -> None:
        self.encounters = {}
        self.seen = 0
        self.captured = 0

    def handle(self, event: dict) -> tuple[bool, bool]:
        now = time.monotonic()
        self.encounters = {k: v for k, v in self.encounters.items() if now - v["time"] < 60}
        kind, slot = event.get("k"), event.get("slot")
        if kind == "morte" and event.get("quem") == "selvagem" and slot is not None:
            self.encounters[slot] = {"name": event.get("nome"), "seen": False, "captured": False, "failed": None, "time": now}
        elif kind == "bola" and slot is not None:
            e = self.encounters.setdefault(slot, {"name": event.get("nome"), "seen": False, "captured": False, "failed": None, "time": now})
            e["time"] = now
            shiny, success = event.get("shiny") is True, event.get("sucesso") is True
            seen, captured = shiny and not e["seen"], shiny and success and not e["captured"]
            e["seen"] |= shiny
            e["captured"] |= captured
            e["failed"] = now if shiny and not success else None
            self.seen += seen
            self.captured += captured
            return seen, captured
        elif kind == "fugiu" and event.get("shiny") is True:
            name = str(event.get("nome") or "").strip().casefold()
            matches = [e for k, e in self.encounters.items() if e["seen"] and e["failed"] is not None
                       and now - e["failed"] < 10 and ((slot is not None and k == slot and
                       (not e["name"] or str(e["name"]).strip().casefold() == name)) or
                       (slot is None and name and e["name"] and str(e["name"]).strip().casefold() == name))]
            if len(matches) == 1:
                matches[0]["failed"] = None
            else:
                self.seen += 1
                return True, False
        return False, False


class SessionStore:
    """Persiste a sessão de cada conta (início + itens coletados) em um JSON, para
    sobreviver a reinícios do bot/VPS. Escrita atômica (arquivo temporário + replace).
    Caminho: env SESSION_FILE (padrão: session_state.json ao lado do código)."""

    _shared: "SessionStore | None" = None

    def __init__(self, path: str | None = None) -> None:
        self.path = path or os.getenv("SESSION_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "session_state.json")
        self._data: dict[str, dict] = {}
        try:
            with open(self.path, encoding="utf8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                self._data = loaded
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log.warning("session_state ilegível (%s); começando do zero", e)

    @classmethod
    def shared(cls) -> "SessionStore":
        if cls._shared is None:
            cls._shared = cls()
        return cls._shared

    def get(self, key: str) -> dict | None:
        v = self._data.get(key)
        return v if isinstance(v, dict) else None

    def delete(self, key: str) -> None:
        if self._data.pop(key, None) is not None:
            self._write()

    def save(self, key: str, started_at: float | None, gained: dict[str, int], shinies: dict | None = None,
             drops: dict | None = None, captures: dict | None = None) -> None:
        self._data[key] = {"started_at": started_at, "gained": dict(gained), "shinies": dict(shinies or {})}
        if captures is not None:
            self._data[key]["captures"] = captures
        if drops is not None:
            self._data[key]["drops"] = drops
        self._write()

    def _write(self) -> None:
        try:
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.path), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf8") as fh:
                json.dump(self._data, fh)
                fh.flush()
                os.fsync(fh.fileno())     # sem isto, uma queda de energia deixa o arquivo vazio
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("não consegui gravar %s: %s", self.path, e)
