"""Qual navegador o botão "Abrir Navegador" e o login usam. O padrão é o Brave.

Se o escolhido não estiver instalado, vale o próximo que existir (Brave, Chromium, Chrome, Edge) e, sem nenhum,
a janela do próprio app (WebView2), para o botão nunca ficar sem efeito.
"""
from __future__ import annotations

import json
import ntpath
import os

SETTING = "browser_json"
DEFAULT = "brave"
NAMES = {"brave": "Brave", "chromium": "Chromium", "chrome": "Google Chrome", "edge": "Microsoft Edge",
         "custom": "Outro navegador (escolher o .exe)", "embedded": "Janela do próprio app"}

_RELATIVE = {"brave": ("BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
             "chromium": ("Chromium", "Application", "chrome.exe"),
             "chrome": ("Google", "Chrome", "Application", "chrome.exe"),
             "edge": ("Microsoft", "Edge", "Application", "msedge.exe")}
_ROOTS = ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")


def find(kind: str, env=None, exists=os.path.isfile) -> str | None:
    """Caminho do navegador nos lugares onde o instalador dele costuma colocar."""
    env = os.environ if env is None else env
    relative = _RELATIVE.get(kind)
    if relative is None:
        return None
    for root in _ROOTS:
        base = env.get(root)
        if base:
            path = ntpath.join(base, *relative)
            if exists(path):
                return path
    return None


def load(store) -> dict:
    try:
        data = json.loads(store.get_setting(SETTING) or "{}")
    except ValueError:
        data = {}
    kind = data.get("kind") if data.get("kind") in NAMES else DEFAULT
    return {"kind": kind, "custom": str(data.get("custom") or "")}


def save(store, kind: str, custom: str = "", exists=os.path.isfile) -> dict:
    if kind not in NAMES:
        raise ValueError("Navegador desconhecido.")
    custom = (custom or "").strip().strip('"').strip()
    if kind == "custom" and not (custom.lower().endswith(".exe") and exists(custom)):
        raise ValueError("Informe o caminho completo do .exe de um navegador que exista neste computador.")
    data = {"kind": kind, "custom": custom}
    store.set_setting(SETTING, json.dumps(data, ensure_ascii=False))
    return data


def resolve(store, env=None, exists=os.path.isfile) -> tuple[str, str | None]:
    """(qual vai abrir, caminho do programa). Sem programa, é a janela do próprio app."""
    choice = load(store)
    kind = choice["kind"]
    if kind == "embedded":
        return "embedded", None
    if kind == "custom":
        wanted = choice["custom"] if choice["custom"] and exists(choice["custom"]) else None
    else:
        wanted = find(kind, env, exists)
    if wanted:
        return kind, wanted
    for other in _RELATIVE:                              # na ordem: Brave, Chromium, Chrome, Edge
        if path := find(other, env, exists):
            return other, path
    return "embedded", None


def executable(store, env=None, exists=os.path.isfile) -> str | None:
    """Programa a abrir, ou None para usar a janela do próprio app."""
    return resolve(store, env, exists)[1]


def status(store, env=None, exists=os.path.isfile) -> dict:
    choice = load(store)
    options = []
    for kind, name in NAMES.items():
        if kind == "embedded":
            path, found = None, True
        elif kind == "custom":
            path = choice["custom"] or None
            found = bool(path and exists(path))
        else:
            path = find(kind, env, exists)
            found = path is not None
        options.append({"id": kind, "name": name, "path": path, "found": found})
    return {**choice, "using": resolve(store, env, exists)[0], "options": options}
