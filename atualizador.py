"""Atualização sem reinstalar: o app roda direto desta pasta e é atualizado trocando arquivos.

  Dados do usuário   %LOCALAPPDATA%\\PokeIdleManager (contas, tokens, perfis, Torre, regras de venda).
                     Ficam FORA desta pasta; nenhuma atualização escreve lá, só copia para backup.
  Código             esta pasta. Para atualizar: coloque o .zip em `atualizacoes\\` e clique em
                     "Atualizar" no painel, ou rode `atualizar.bat`. Trocar arquivos à mão também vale.

Um pacote é um .zip com os arquivos nos mesmos caminhos desta pasta. Antes de aplicar, os dados são
copiados para `backups\\` (dentro da pasta de dados) e os arquivos substituídos para `backups\\` aqui;
se algo falhar, os arquivos voltam como estavam.

Uso direto (é o que o atualizar.bat faz): python atualizador.py
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile

from desktop import app_home

ROOT = os.path.dirname(os.path.abspath(__file__))
PACKAGES = "atualizacoes"
BACKUPS = "backups"
PID_FILE = "app.pid"
PROTECTED = {"data", "venv", ".git", ".env", PACKAGES, BACKUPS}     # um pacote nunca escreve nestes
MAX_UNPACKED_BYTES = 200 * 1024 * 1024
KEEP_BACKUPS = 10
USER_FILES = ("daily_state.json", "session_state.json", ".env")


class UpdateError(Exception):
    """Falha esperada, com mensagem pronta para mostrar ao usuário."""


# ----------------------------------------------------------------- o que está na pasta
def read_version(root: str = ROOT) -> str:
    """Lê do arquivo (e não do módulo já carregado): mostra a versão que está no disco."""
    try:
        with open(os.path.join(root, "version.py"), encoding="utf-8") as f:
            m = re.search(r'^VERSION\s*=\s*"([^"]+)"', f.read(), re.M)
    except OSError:
        m = None
        if getattr(sys, "frozen", False):          # no .exe o version.py vai compilado, não solto na pasta
            from version import VERSION
            return VERSION
    return m[1] if m else "?"


def _hash_files(paths: list[str]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        try:
            with open(p, "rb") as f:
                h.update(os.path.basename(p).encode() + b"\0" + f.read() + b"\0")
        except OSError:
            continue
    return h.hexdigest()[:16]


def code_fingerprint(root: str = ROOT) -> str:
    """Muda quando o código do bot muda: aí é preciso reiniciar."""
    try:
        names = os.listdir(root)
    except OSError:
        names = []
    return _hash_files([os.path.join(root, n) for n in names
                        if n.endswith(".py") or (n.startswith("requirements") and n.endswith(".txt"))])


def ui_fingerprint(root: str = ROOT) -> str:
    """Muda quando a interface compilada muda: basta recarregar a tela."""
    return _hash_files([os.path.join(root, "web_dist", "index.html")])


def pending(root: str = ROOT) -> list[str]:
    folder = os.path.join(root, PACKAGES)
    if not os.path.isdir(folder):
        return []
    zips = [n for n in os.listdir(folder) if n.lower().endswith(".zip")]
    return sorted(zips, key=lambda n: (os.path.getmtime(os.path.join(folder, n)), n))


def waiting_version(root: str = ROOT) -> str:
    """A versão que fica depois de aplicar o que está esperando: a do último pacote que traz version.py,
    ou a dos arquivos já trocados na pasta."""
    for name in reversed(pending(root)):
        try:
            with zipfile.ZipFile(os.path.join(root, PACKAGES, name)) as z:
                for info, rel in _entries(z):
                    if rel == "version.py":
                        m = re.search(r'^VERSION\s*=\s*"([^"]+)"', z.read(info).decode("utf-8", "replace"), re.M)
                        if m:
                            return m[1]
        except (zipfile.BadZipFile, OSError, UpdateError):
            continue                          # o erro aparece quando o usuário mandar atualizar
    return read_version(root)


# ----------------------------------------------------------------- backup dos dados
def backup_user_data(home: str, keep: int = KEEP_BACKUPS) -> str | None:
    """Copia banco e arquivos de estado para `<dados>/backups/<data-hora>`. None se não há dados."""
    db = os.path.join(home, "data", "app.db")
    files = [n for n in USER_FILES if os.path.isfile(os.path.join(home, n))]
    if not os.path.isfile(db) and not files:
        return None
    folder = os.path.join(home, BACKUPS)
    os.makedirs(folder, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    n = 1 + max((int(d.rsplit("-", 1)[1]) for d in os.listdir(folder) if d.startswith(stamp)), default=0)
    dest = os.path.join(folder, f"{stamp}-{n:03d}")
    os.makedirs(os.path.join(dest, "data"))
    if os.path.isfile(db):                       # API de backup do SQLite: cópia íntegra mesmo com o app aberto
        src, out = sqlite3.connect(db), sqlite3.connect(os.path.join(dest, "data", "app.db"))
        try:
            src.backup(out)
        finally:
            src.close()
            out.close()
    for name in files:
        shutil.copy2(os.path.join(home, name), os.path.join(dest, name))
    for old in sorted(os.listdir(folder))[:-keep]:
        shutil.rmtree(os.path.join(folder, old), ignore_errors=True)
    return dest


# ----------------------------------------------------------------- aplicar um pacote
def _entries(z: zipfile.ZipFile) -> list[tuple[zipfile.ZipInfo, str]]:
    """(arquivo no zip, caminho de destino relativo), recusando o pacote inteiro se algo for suspeito."""
    infos = [i for i in z.infolist() if not i.is_dir()]
    names = [i.filename.replace("\\", "/") for i in infos]
    if not names:
        raise UpdateError("o pacote está vazio.")
    if sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
        raise UpdateError("o pacote é grande demais.")
    # Zip feito da pasta inteira ("pokeidle-manager-novo/..."): tira a pasta de fora.
    top = names[0].split("/")[0]
    if all(n.startswith(top + "/") for n in names) and (f"{top}/version.py" in names or f"{top}/desktop.py" in names):
        names = [n[len(top) + 1:] for n in names]
    out = []
    for info, name in zip(infos, names):
        parts = name.split("/")
        if name.startswith("/") or ":" in name or any(p in ("", ".", "..") for p in parts) \
                or parts[0].lower() in PROTECTED:
            raise UpdateError(f"o pacote tenta escrever em um lugar protegido: {info.filename}")
        out.append((info, os.path.join(*parts)))
    return out


def install_dependencies(root: str) -> None:
    req = "requirements-app.txt" if os.path.isfile(os.path.join(root, "requirements-app.txt")) else "requirements.txt"
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", req], cwd=root,
                           capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise UpdateError(f"não consegui instalar as dependências ({type(e).__name__}).") from None
    if r.returncode != 0:
        raise UpdateError(f"não consegui instalar as dependências: {(r.stderr or r.stdout)[-300:]}")


def _requirements(root: str) -> str:
    return _hash_files([os.path.join(root, n) for n in ("requirements.txt", "requirements-app.txt")])


def apply_package(zip_path: str, root: str = ROOT, install_deps=install_dependencies) -> list[str]:
    """Aplica um pacote por cima da pasta. Em qualquer falha, desfaz."""
    undo = os.path.join(root, BACKUPS, f"codigo-{time.strftime('%Y%m%d-%H%M%S')}")
    replaced: list[str] = []
    created: list[str] = []
    deps_before = _requirements(root)
    with tempfile.TemporaryDirectory() as stage:
        try:
            with zipfile.ZipFile(zip_path) as z:
                entries = _entries(z)
                for info, rel in entries:                    # extrai tudo antes de mexer em qualquer coisa
                    path = os.path.join(stage, rel)
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with z.open(info) as src, open(path, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        except (zipfile.BadZipFile, OSError) as e:
            raise UpdateError(f"o arquivo não é um .zip válido ({type(e).__name__}).") from None
        try:
            for _, rel in entries:
                target = os.path.join(root, rel)
                if os.path.isfile(target):
                    keep = os.path.join(undo, rel)
                    os.makedirs(os.path.dirname(keep), exist_ok=True)
                    shutil.copy2(target, keep)
                    replaced.append(rel)
                else:
                    created.append(rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                shutil.copyfile(os.path.join(stage, rel), target)
            if _requirements(root) != deps_before:
                install_deps(root)
        except Exception as e:
            for rel in replaced:
                shutil.copy2(os.path.join(undo, rel), os.path.join(root, rel))
            for rel in created:
                if os.path.isfile(os.path.join(root, rel)):
                    os.remove(os.path.join(root, rel))
            if isinstance(e, UpdateError):
                raise
            raise UpdateError(f"falha ao copiar os arquivos ({e}).") from None
    return [rel for _, rel in entries]


def apply_pending(root: str = ROOT, home: str | None = None, install_deps=install_dependencies,
                  backup_data: bool = True) -> dict:
    """Aplica, na ordem em que chegaram, todos os pacotes de `atualizacoes/`."""
    names = pending(root)
    backup = backup_user_data(home or app_home()) if names and backup_data else None
    folder = os.path.join(root, PACKAGES)
    done = []
    for name in names:
        try:
            apply_package(os.path.join(folder, name), root, install_deps)
        except UpdateError as e:
            raise UpdateError(f"A atualização {name} não foi aplicada: {e}") from None
        archive = os.path.join(folder, "aplicadas")
        os.makedirs(archive, exist_ok=True)
        os.replace(os.path.join(folder, name), os.path.join(archive, name))
        done.append(name)
    return {"applied": done, "version": read_version(root), "backup": backup}


# ----------------------------------------------------------------- fechar o app
def write_pid(home: str, pid: int | None = None) -> None:
    os.makedirs(home, exist_ok=True)
    with open(os.path.join(home, PID_FILE), "w", encoding="ascii") as f:
        f.write(str(pid or os.getpid()))


def stop_app(home: str, run=subprocess.run) -> None:
    """Fecha o app desta pasta (pelo número do processo que ele anotou) e o app instalado antigo."""
    path = os.path.join(home, PID_FILE)
    try:
        with open(path, encoding="ascii") as f:
            pid = int(f.read().strip())
    except (OSError, ValueError):
        pid = None
    if pid:
        found = run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
        if found.lower().startswith('"python'):       # o número pode ter sido reaproveitado por outro programa
            run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, text=True)
        os.remove(path)
    run(["taskkill", "/IM", "PokeIdleManager.exe", "/T", "/F"], capture_output=True, text=True)


# ----------------------------------------------------------------- linha de comando (atualizar.bat)
def main() -> int:
    home = app_home()
    print("1/3  Fechando o PokeIdle Manager...")
    stop_app(home)
    time.sleep(2)
    print("2/3  Fazendo backup dos seus dados...")
    try:
        saved = backup_user_data(home)
    except Exception as e:  # noqa: BLE001 - sem backup não atualiza
        print(f"     Nao consegui fazer o backup ({e}). Nada foi atualizado.")
        return 1
    print(f"     {saved or 'ainda nao ha dados para copiar'}")
    print("3/3  Aplicando a atualizacao...")
    try:
        applied = apply_pending(ROOT, home, backup_data=False)["applied"]
        for name in applied:
            print(f"     aplicado: {name}")
        if not applied:
            print("     Nenhum .zip em atualizacoes\\ : usando os arquivos que ja estao na pasta.")
            install_dependencies(ROOT)               # arquivos trocados à mão podem pedir biblioteca nova
    except UpdateError as e:
        print(f"     ERRO: {e}")
        return 1
    print(f"Pronto: versao {read_version(ROOT)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
