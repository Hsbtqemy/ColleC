"""Tests en navigateur (Playwright) : un vrai serveur, un vrai Chromium.

Marqueur `e2e`, exclus par défaut (`pyproject.toml`) : `pytest -m e2e`.
Ils exigent l'extra `e2e` (`uv sync --all-extras`) et un Chromium
Playwright (`uv run playwright install chromium`, une fois par poste).

Pourquoi ils existent (refondation § 5, règle 8) : le piège de la
migration htmx 4 (`htmx:after:swap` émis sur le déclencheur, plus sur la
cible) cassait le panneau Colonnes sans aucune erreur ; ni les tests
serveur ni l'outil `upgrade-check` ne l'ont vu, seul un navigateur.

Modèle repris de BéDéditeur (`tests/conftest.py`, `live_server`) par
copie : un uvicorn isolé sur une base de démo jetable, port libre, attente
qu'il réponde, arrêt en fin de test.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

pytest.importorskip("playwright", reason="extra `e2e` non installé")

from archives_tool.demo import peupler_base  # noqa: E402

pytestmark = pytest.mark.e2e


def _port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def base_e2e(tmp_path: Path) -> Path:
    """Base de démo jetable, propre à chaque test."""
    db = tmp_path / "demo.db"
    peupler_base(db)
    return db


@pytest.fixture
def serveur(base_e2e: Path) -> Iterator[str]:
    """Lance uvicorn sur `base_e2e` et renvoie son URL de base.

    Le port se choisit avant que le serveur le prenne : un autre processus
    peut l'avoir pris entre-temps ; on retente alors, trois fois au plus.
    """
    env = {**os.environ, "ARCHIVES_DB": str(base_e2e)}
    sonde = httpx.Client(trust_env=False, timeout=1)
    proc: subprocess.Popen[bytes] | None = None
    try:
        for _ in range(3):
            port = _port_libre()
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "archives_tool.api.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--log-level",
                    "warning",
                ],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            base = f"http://127.0.0.1:{port}"
            limite = time.time() + 30
            pret = False
            while time.time() < limite and proc.poll() is None:
                try:
                    if sonde.get(base + "/").status_code == 200:
                        pret = True
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.3)
            if pret:
                break
            if proc.poll() is None:
                pytest.fail("serveur uvicorn non disponible dans le délai")
        else:
            pytest.fail("le serveur uvicorn s'est arrêté au démarrage, trois fois")
        yield base
    finally:
        sonde.close()
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.fixture
def erreurs_js(page) -> Iterator[list[str]]:
    """Erreurs JavaScript et messages `console.error` de la page.

    Chaque test finit en vérifiant que la liste est vide : la migration
    htmx 4 a montré qu'une fonction peut cesser de marcher sans rien
    afficher à l'écran.
    """
    erreurs: list[str] = []
    page.on("pageerror", lambda exc: erreurs.append(f"pageerror: {exc}"))
    page.on(
        "console",
        lambda msg: (
            erreurs.append(f"console: {msg.text}") if msg.type == "error" else None
        ),
    )
    yield erreurs
