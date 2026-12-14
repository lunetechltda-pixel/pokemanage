"""Gera o motor que vai dentro do app de Windows: build/backend/PokeIdleBackend/PokeIdleBackend.exe.

Uso (com o dashboard já compilado em web/dist):  npm run backend
Pasta de saída diferente (opcional):              python scripts/build_backend.py C:\\outra\\pasta
Depois, `npm run dist` junta o motor e a janela (Electron) num instalador.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NAME = "PokeIdleBackend"


def main() -> None:
    import PyInstaller.__main__ as pyi

    dist = os.path.join(ROOT, "web", "dist")
    if not os.path.isfile(os.path.join(dist, "index.html")):
        sys.exit("Compile o dashboard antes: cd web && npm ci && npm run build")
    build = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, "build")
    os.chdir(ROOT)
    pyi.run([
        os.path.join(ROOT, "backend.py"), "--name", NAME, "--noconfirm", "--clean", "--windowed",
        "--distpath", os.path.join(build, "backend"), "--workpath", os.path.join(build, "work"), "--specpath", build,
        "--paths", ROOT,
        "--icon", os.path.join(ROOT, "electron", "assets", "icon.ico"),
        "--add-data", f"{dist}{os.pathsep}web_dist",
        "--collect-all", "webview", "--collect-all", "tzdata",
        "--hidden-import", "uvicorn.logging", "--hidden-import", "uvicorn.loops.auto",
        "--hidden-import", "uvicorn.protocols.http.auto", "--hidden-import", "uvicorn.protocols.websockets.auto",
        "--hidden-import", "uvicorn.lifespan.on",
        "--exclude-module", "tkinter",
    ])


if __name__ == "__main__":
    main()
