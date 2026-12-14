"""Filtro de captura: de quais espécies o bot lança Poké Ball.

O jogo não diz se um selvagem é Shiny antes da bola, então o filtro é por ESPÉCIE (nome):
  all     captura tudo (padrão)
  only    só as espécies da lista
  except  tudo, menos as da lista
Com `once`, no modo `only`, cada espécie da lista sai da mira depois de capturada uma vez.
Vale para a captura do próprio bot (ball.throw). Os modos de bola do jogo ("Lançar até capturar" e
"sem parar") rodam no servidor e não passam por este filtro. Config em `settings`: `capfilter:{n}`.
"""
from __future__ import annotations

import json

MODES = ("all", "only", "except")
MAX_SPECIES = 200


class CaptureFilter:
    def __init__(self, store, index: int) -> None:
        self.store, self._key, self._caught_key = store, f"capfilter:{index}", f"capcaught:{index}"

    def config(self) -> dict:
        try:
            raw = json.loads(self.store.get_setting(self._key) or "{}")
        except ValueError:
            raw = {}
        mode = raw.get("mode") if raw.get("mode") in MODES else "all"
        cfg = {"mode": mode, "species": [s for s in raw.get("species") or [] if isinstance(s, str)]}
        if raw.get("once") and mode == "only":
            cfg["once"] = True
        return cfg

    def _caught(self) -> set[str]:
        try:
            raw = json.loads(self.store.get_setting(self._caught_key) or "[]")
        except ValueError:
            return set()
        return {str(s) for s in raw} if isinstance(raw, list) else set()

    def caught(self, name: str | None) -> None:
        """Chamado pela captura quando uma bola dá certo."""
        cfg = self.config()
        key = str(name or "").strip().casefold()
        if cfg.get("once") and key in {s.casefold() for s in cfg["species"]}:
            self.store.set_setting(self._caught_key, json.dumps(sorted(self._caught() | {key}), ensure_ascii=False))

    def configure(self, *, mode: str, species: list[str], once: bool = False) -> None:
        if mode not in MODES:
            raise ValueError("Modo de filtro inválido.")
        clean, seen = [], set()
        for s in species:
            n = str(s).strip()
            if n and n.casefold() not in seen:
                seen.add(n.casefold())
                clean.append(n)
        if len(clean) > MAX_SPECIES:
            raise ValueError(f"No máximo {MAX_SPECIES} espécies.")
        if mode == "only" and not clean:
            raise ValueError("No modo 'só estas espécies', escolha ao menos uma (senão nada seria capturado).")
        data = {"mode": mode, "species": clean}
        if once and mode == "only":
            data["once"] = True
        self.store.set_setting(self._key, json.dumps(data, ensure_ascii=False))
        self.store.set_setting(self._caught_key, "")

    def allows(self, name: str | None) -> bool:
        cfg = self.config()
        if cfg["mode"] == "all" or not name:
            return True
        key = str(name).strip().casefold()
        if cfg.get("once") and key in self._caught():
            return False
        listed = key in {s.casefold() for s in cfg["species"]}
        return listed if cfg["mode"] == "only" else not listed
