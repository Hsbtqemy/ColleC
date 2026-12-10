"""Erreurs rendues en fragment HTML pour les requêtes HTMX (REF-3).

htmx 4 insère toute réponse 4xx/5xx dans la page : une requête HTMX doit
recevoir un fragment `role="alert"` lisible, quelle que soit l'origine de
l'erreur ; les autres clients gardent la réponse par défaut de FastAPI.
"""

from __future__ import annotations

from html import escape
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from starlette.exceptions import HTTPException as StarletteHTTPException

from archives_tool.api.erreurs_htmx import (
    MESSAGE_ERREUR_INTERNE,
    MESSAGE_VALIDATION,
    gerer_erreur_interne,
    gerer_http_exception,
    gerer_validation,
)
from archives_tool.api.main import app
from archives_tool.demo import peupler_base

HX = {"HX-Request": "true"}
FRAGMENT = '<span class="erreur-htmx" role="alert">'


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db = tmp_path / "demo.db"
    peupler_base(db)
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    return TestClient(app)


def test_validation_422_en_fragment_pour_htmx(client: TestClient) -> None:
    """Paramètre `fonds` manquant : 422, fragment lisible pour HTMX."""
    resp = client.get("/item/HK-001/champ/titre/editer", headers=HX)
    assert resp.status_code == 422
    assert resp.text.startswith(FRAGMENT)
    assert MESSAGE_VALIDATION.split(" :")[0] in resp.text


def test_validation_422_reste_en_json_hors_htmx(client: TestClient) -> None:
    resp = client.get("/item/HK-001/champ/titre/editer")
    assert resp.status_code == 422
    assert resp.json()["detail"][0]["loc"] == ["query", "fonds"]


def test_404_en_fragment_pour_htmx(client: TestClient) -> None:
    resp = client.get("/item/INCONNU/champ/titre/editer?fonds=HK", headers=HX)
    assert resp.status_code == 404
    assert resp.text.startswith(FRAGMENT)


def _app_qui_plante() -> TestClient:
    """Mini-application câblée comme `api.main` : on n'ajoute pas de route
    de test à l'application réelle."""
    mini = FastAPI()
    mini.add_exception_handler(StarletteHTTPException, gerer_http_exception)
    mini.add_exception_handler(RequestValidationError, gerer_validation)
    mini.add_exception_handler(Exception, gerer_erreur_interne)

    @mini.get("/plante")
    def plante() -> None:
        raise RuntimeError("détail interne à ne pas divulguer")

    return TestClient(mini, raise_server_exceptions=False)


def test_500_en_fragment_sans_detail_pour_htmx() -> None:
    resp = _app_qui_plante().get("/plante", headers=HX)
    assert resp.status_code == 500
    assert resp.text.startswith(FRAGMENT)
    assert escape(MESSAGE_ERREUR_INTERNE) in resp.text
    assert "détail interne" not in resp.text


def test_500_hors_htmx_reste_en_texte_brut() -> None:
    resp = _app_qui_plante().get("/plante")
    assert resp.status_code == 500
    assert resp.text == "Internal Server Error"


def test_application_reelle_cable_les_trois_gestionnaires() -> None:
    assert app.exception_handlers[StarletteHTTPException] is gerer_http_exception
    assert app.exception_handlers[RequestValidationError] is gerer_validation
    assert app.exception_handlers[Exception] is gerer_erreur_interne
