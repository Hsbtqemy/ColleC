"""Politique de sécurité du contenu posée par l'application (REF-5).

`middleware_csp` pose l'en-tête sur les pages HTML, y compris les pages 403
et 423 rendues par les gardes ; pas sur les ressources statiques ni le JSON,
ni sur les pages de documentation de FastAPI. Le comportement dans un
navigateur est rejoué par tests/e2e/test_e2e_regles.py.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from archives_tool.api.main import app
from archives_tool.api.middleware import EN_TETE_REQUETE, POLITIQUE_CSP
from archives_tool.db import creer_engine
from archives_tool.models import Base

EN_TETE = "content-security-policy"


@pytest.fixture(autouse=True)
def base_vide(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Une base neuve : les pages ne doivent pas dépendre de la base du
    poste (`data/archives.db`)."""
    chemin = tmp_path / "csp.db"
    engine = creer_engine(chemin)
    Base.metadata.create_all(engine)
    engine.dispose()
    monkeypatch.setenv("ARCHIVES_DB", str(chemin))


def test_politique_sans_rien_en_ligne() -> None:
    directives = dict(
        d.strip().split(" ", 1) for d in POLITIQUE_CSP.split(";") if d.strip()
    )
    assert "'unsafe-inline'" not in POLITIQUE_CSP
    assert "'unsafe-eval'" not in POLITIQUE_CSP  # wasm-unsafe-eval seul
    assert directives["script-src"] == "'self' 'wasm-unsafe-eval'"
    assert directives["style-src"] == "'self'"
    assert directives["object-src"] == "'none'"


def test_page_html_porte_la_politique() -> None:
    resp = TestClient(app).get("/")
    assert resp.status_code == 200
    assert resp.headers[EN_TETE] == POLITIQUE_CSP


def test_fragment_d_erreur_html_porte_la_politique() -> None:
    resp = TestClient(app).get(
        "/fonds/COTE-INEXISTANTE", headers={"HX-Request": "true"}
    )
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("text/html")
    assert resp.headers[EN_TETE] == POLITIQUE_CSP


def test_refus_csrf_html_porte_la_politique() -> None:
    client = TestClient(app)
    client.headers.pop(EN_TETE_REQUETE)
    resp = client.post(
        "/preferences/colonnes/items/1", data={}, headers={"Accept": "text/html"}
    )
    assert resp.status_code == 403
    assert resp.headers[EN_TETE] == POLITIQUE_CSP


def test_statique_et_json_sans_politique() -> None:
    client = TestClient(app)
    css = client.get("/static/css/collec.css")
    assert css.status_code == 200 and EN_TETE not in css.headers
    api = client.get("/openapi.json")
    assert api.status_code == 200 and EN_TETE not in api.headers


def test_documentation_fastapi_exclue() -> None:
    """Swagger UI et ReDoc s'appuient sur un script en ligne et un CDN."""
    client = TestClient(app)
    for chemin in ("/docs", "/redoc"):
        resp = client.get(chemin)
        assert resp.status_code == 200
        assert EN_TETE not in resp.headers
