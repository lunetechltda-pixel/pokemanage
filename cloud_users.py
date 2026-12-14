"""Conexão com o banco do login por IP na nuvem (Supabase). As tabelas e funções estão em supabase/schema.sql.

A chave abaixo é a publicável: ela vai dentro do instalador e não dá acesso a nenhuma tabela, só às funções
de login. A chave secreta do projeto nunca pode entrar neste código.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

PROJECT_URL = "https://ocskizzdvjdfekgwzplk.supabase.co"
PUBLISHABLE_KEY = "sb_publishable_S3aUmAmea5lR2gtVwpIUkg_Vyb7MJ1_"
TIMEOUT_S = 8


class CloudError(Exception):
    """Não deu para falar com o banco (sem internet, projeto pausado, erro do servidor)."""


class CloudNotReady(CloudError):
    """O projeto respondeu, mas o schema.sql ainda não foi rodado nele."""


class CloudUsers:
    def __init__(self, url: str = PROJECT_URL, key: str = PUBLISHABLE_KEY, opener=urllib.request.urlopen) -> None:
        self.url, self.key, self._open = url.rstrip("/"), key, opener

    def call(self, function: str, **params) -> dict:
        """Chama uma função do banco. Bloqueia: use em asyncio.to_thread."""
        req = urllib.request.Request(
            f"{self.url}/rest/v1/rpc/{function}", data=json.dumps(params).encode(), method="POST",
            headers={"apikey": self.key, "Content-Type": "application/json", "User-Agent": "PokeIdleManager"})
        try:
            with self._open(req, timeout=TIMEOUT_S) as r:        # noqa: S310 - URL fixa, https
                data = json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace") if e.fp else ""
            if e.code == 404 and ("PGRST202" in body or "PGRST205" in body):
                raise CloudNotReady("o banco ainda não foi preparado") from None
            raise CloudError(f"o banco respondeu {e.code}") from None
        except (OSError, ValueError) as e:
            raise CloudError(f"sem resposta do banco ({type(e).__name__})") from None
        if not isinstance(data, dict):
            raise CloudError("resposta inesperada do banco")
        return data
