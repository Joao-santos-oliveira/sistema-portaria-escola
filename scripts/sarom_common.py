"""Utilitários compartilhados (somente stdlib) pelos scripts de QA da CES Sarom."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

DEFAULT_BASE_URL = os.getenv("SAROM_BASE_URL", "http://localhost:3000")
DEFAULT_ADMIN_EMAIL = os.getenv("SAROM_ADMIN_EMAIL", "")
DEFAULT_ADMIN_PASSWORD = os.getenv("SAROM_ADMIN_PASSWORD", "")
DEFAULT_CLASSROOM_TOKEN = os.getenv("SAROM_CLASSROOM_TOKEN", "")
DEFAULT_CLASSROOM_DEVICE = os.getenv("SAROM_CLASSROOM_DEVICE", "salas-usb-hid-hub")

# Catálogo pedagógico oficial (espelha backend/app/core/school_classes.py)
STANDARD_CLASSES: list[str] = [
    "Maternal I", "Maternal II", "1º Período", "2º Período",
    "1º Ano EF", "2º Ano EF", "3º Ano EF", "4º Ano EF", "5º Ano EF",
    "6º Ano EF", "7º Ano EF", "8º Ano EF", "9º Ano EF",
    "1º Ano EM", "2º Ano EM", "3º Ano EM",
]

# Mapa sala -> turmas por turno usado no seed (14 salas físicas)
SALA_TURMA_MANHA: dict[str, str] = {
    "sala-01": "1º Período", "sala-02": "2º Período", "sala-03": "1º Ano EF",
    "sala-04": "2º Ano EF", "sala-05": "3º Ano EF", "sala-06": "4º Ano EF",
    "sala-07": "5º Ano EF", "sala-08": "6º Ano EF", "sala-09": "7º Ano EF",
    "sala-10": "8º Ano EF", "sala-11": "9º Ano EF", "sala-12": "1º Ano EM",
    "sala-13": "2º Ano EM", "sala-14": "3º Ano EM",
}
SALA_TURMA_TARDE: dict[str, str] = {"sala-01": "Maternal I", "sala-02": "Maternal II"}

SLOTS_MANHA = [("07:00", "07:50"), ("07:50", "08:40"), ("08:40", "09:30"), ("09:45", "10:35"), ("10:35", "11:25"), ("11:25", "12:15")]
SLOTS_TARDE = [("13:00", "13:50"), ("13:50", "14:40"), ("14:40", "15:30"), ("15:50", "16:40"), ("16:40", "17:30")]


def turma_to_sala_and_shift() -> dict[str, tuple[str, str]]:
    out = {t: (s, "manha") for s, t in SALA_TURMA_MANHA.items()}
    out.update({t: (s, "tarde") for s, t in SALA_TURMA_TARDE.items()})
    return out


class ApiError(RuntimeError):
    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


class SaromApi:
    def __init__(self, base_url: str = DEFAULT_BASE_URL) -> None:
        self.base_url = base_url.rstrip("/")
        self.token: str | None = None

    def request(
        self,
        method: str,
        path: str,
        payload: Any = None,
        headers: dict[str, str] | None = None,
        raw_body: bytes | None = None,
        auth: bool = True,
    ) -> Any:
        hdrs = dict(headers or {})
        data = raw_body
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        if auth and self.token:
            hdrs.setdefault("Authorization", f"Bearer {self.token}")
        req = urllib.request.Request(f"{self.base_url}{path}", data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
                if not body:
                    return None
                try:
                    return json.loads(body.decode("utf-8"))
                except ValueError:
                    return body
        except urllib.error.HTTPError as exc:
            raise ApiError(exc.code, exc.read().decode("utf-8", errors="replace")) from exc

    def login(self, email: str = DEFAULT_ADMIN_EMAIL, password: str = DEFAULT_ADMIN_PASSWORD) -> None:
        if not email or not password:
            raise RuntimeError(
                "Defina SAROM_ADMIN_EMAIL e SAROM_ADMIN_PASSWORD no ambiente antes de autenticar."
            )
        resp = self.request("POST", "/api/v1/auth/login", {"email": email, "password": password}, auth=False)
        self.token = resp["access_token"]

    def get(self, path: str) -> Any:
        return self.request("GET", path)

    def post(self, path: str, payload: Any = None, **kw: Any) -> Any:
        return self.request("POST", path, payload, **kw)

    def patch(self, path: str, payload: Any) -> Any:
        return self.request("PATCH", path, payload)
