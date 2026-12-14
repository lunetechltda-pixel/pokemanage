"""Abre o PokeIdle Manager direto desta pasta e o reabre depois de uma atualização.

É o alvo do atalho "PokeIdle Bot" criado pelo instalar.bat (roda com pythonw, sem janela preta).
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
RESTART_CODE = 75


def run(spawn=subprocess.call, args: tuple[str, ...] = ()) -> int:
    env = {**os.environ, "POKEIDLE_SUPERVISED": "1"}
    while True:
        code = spawn([sys.executable, os.path.join(ROOT, "desktop.py"), *args], env=env, cwd=ROOT)
        if code != RESTART_CODE:
            return code


if __name__ == "__main__":
    sys.exit(run(args=tuple(sys.argv[1:])))
