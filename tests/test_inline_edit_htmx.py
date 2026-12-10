"""Édition inline du cartouche item rendue côté serveur.

Contrat testé :
- la fiche item pose `hx-get …/editer` sur les lignes éditables, et pas
  sur les clés libres ni en lecture seule ;
- l'éditeur est rendu serveur, avec la version FRAÎCHE de l'item ;
- l'enregistrement HTMX renvoie la valeur rendue par la macro du cartouche
  et, selon le champ, des échanges hors cible (badge d'état, année) ;
- valeur inchangée → aucune écriture ;
- les erreurs gardent leur code HTTP (409, 422, 403, 423) avec un fragment
  HTML lisible, que htmx 4 insère dans la page.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.demo import peupler_base
from archives_tool.models import Item

HX = {"HX-Request": "true"}


@pytest.fixture
def base_demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "demo.db"
    peupler_base(db)
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    return db


def _item(db_path: Path, cote: str = "HK-001") -> Item:
    engine = creer_engine(db_path)
    with creer_session_factory(engine)() as s:
        item = s.scalar(select(Item).where(Item.cote == cote))
        s.expunge(item)
    engine.dispose()
    return item


def test_fiche_pose_hx_get_sur_les_lignes_editables(base_demo: Path) -> None:
    resp = TestClient(app).get("/item/HK-001?fonds=HK")
    assert resp.status_code == 200
    assert 'hx-get="/item/HK-001/champ/titre/editer?fonds=HK"' in resp.text
    # Plus de vocabulaire embarqué dans la page : l'éditeur le rend.
    assert "data-edit-options=" not in resp.text
    # `annee` est dérivée : pas d'éditeur, mais une cible hors cible.
    assert "/champ/annee/editer" not in resp.text
    assert 'id="valeur-annee"' in resp.text
    assert 'id="badge-etat-item"' in resp.text


def test_editeur_rendu_serveur_avec_version_fraiche(base_demo: Path) -> None:
    item = _item(base_demo)
    resp = TestClient(app).get("/item/HK-001/champ/titre/editer?fonds=HK", headers=HX)
    assert resp.status_code == 200
    assert "data-inline-editeur" in resp.text
    assert f'name="version" value="{item.version}"' in resp.text
    assert "autofocus" in resp.text
    assert 'hx-post="/item/HK-001/champ/titre?fonds=HK"' in resp.text


def test_editeur_vocabulaire_est_un_select(base_demo: Path) -> None:
    resp = TestClient(app).get("/item/HK-001/champ/langue/editer?fonds=HK", headers=HX)
    assert resp.status_code == 200
    assert "<select" in resp.text and "Fran" in resp.text


def test_editeur_refuse_un_champ_non_editable_en_fragment(base_demo: Path) -> None:
    resp = TestClient(app).get("/item/HK-001/champ/cote/editer?fonds=HK", headers=HX)
    assert resp.status_code == 403
    assert 'role="alert"' in resp.text
    assert resp.headers["content-type"].startswith("text/html")


def test_erreur_hors_htmx_reste_en_json(base_demo: Path) -> None:
    resp = TestClient(app).get("/item/HK-001/champ/cote/editer?fonds=HK")
    assert resp.status_code == 403
    assert resp.json()["detail"]


def test_enregistrement_htmx_renvoie_la_valeur_rendue(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/titre?fonds=HK",
        data={"version": str(v), "valeur": "Titre essai htmx"},
        headers=HX,
    )
    assert resp.status_code == 200
    assert "Titre essai htmx" in resp.text
    # La zone de lecture se ré-arme pour une prochaine édition.
    assert 'hx-get="/item/HK-001/champ/titre/editer?fonds=HK"' in resp.text
    assert _item(base_demo).version == v + 1


def test_valeur_inchangee_n_ecrit_rien(base_demo: Path) -> None:
    item = _item(base_demo)
    resp = TestClient(app).post(
        "/item/HK-001/champ/titre?fonds=HK",
        data={"version": str(item.version), "valeur": item.titre or ""},
        headers=HX,
    )
    assert resp.status_code == 200
    assert _item(base_demo).version == item.version


def test_etat_met_a_jour_le_badge_hors_cible(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/etat_catalogage?fonds=HK",
        data={"version": str(v), "valeur": "valide"},
        headers=HX,
    )
    assert resp.status_code == 200
    assert 'id="badge-etat-item" hx-swap-oob="innerHTML"' in resp.text
    assert "Validé" in resp.text


def test_date_met_a_jour_l_annee_hors_cible(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/date?fonds=HK",
        data={"version": str(v), "valeur": "1969-09"},
        headers=HX,
    )
    assert resp.status_code == 200
    assert 'id="valeur-annee" hx-swap-oob="innerHTML"' in resp.text
    assert "1969" in resp.text.split('id="valeur-annee"')[1]


def test_conflit_de_version_409_lisible_sans_onclick(base_demo: Path) -> None:
    v = _item(base_demo).version
    client = TestClient(app)
    client.post(
        "/item/HK-001/champ/titre?fonds=HK",
        data={"version": str(v), "valeur": "Premier"},
        headers=HX,
    )
    resp = client.post(
        "/item/HK-001/champ/titre?fonds=HK",
        data={"version": str(v), "valeur": "Second"},
        headers=HX,
    )
    assert resp.status_code == 409
    assert 'role="alert"' in resp.text
    assert "onclick" not in resp.text


def test_valeur_invalide_422_rend_l_editeur_avec_la_saisie(base_demo: Path) -> None:
    v = _item(base_demo).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/etat_catalogage?fonds=HK",
        data={"version": str(v), "valeur": "XXXX_INVALIDE"},
        headers=HX,
    )
    assert resp.status_code == 422
    assert "data-inline-editeur" in resp.text
    assert 'role="alert"' in resp.text
    assert "XXXX_INVALIDE" in resp.text  # la saisie n'est pas perdue
    assert _item(base_demo).version == v


@pytest.fixture
def lecture_seule(
    base_demo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        yaml.safe_dump({"utilisateur": "test", "lecture_seule": True}), encoding="utf-8"
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(cfg))


def test_lecture_seule_ni_hx_get_ni_editeur(
    base_demo: Path, lecture_seule: None
) -> None:
    client = TestClient(app)
    page = client.get("/item/HK-001?fonds=HK")
    assert "/champ/titre/editer" not in page.text
    resp = client.get("/item/HK-001/champ/titre/editer?fonds=HK", headers=HX)
    assert resp.status_code == 423
    assert 'role="alert"' in resp.text


def test_lecture_seule_post_htmx_423_en_fragment(
    base_demo: Path, lecture_seule: None
) -> None:
    resp = TestClient(app).post(
        "/item/HK-001/champ/titre?fonds=HK",
        data={"version": "1", "valeur": "x"},
        headers={**HX, "Accept": "text/html"},
    )
    assert resp.status_code == 423
    assert resp.text.startswith('<span class="erreur-htmx" role="alert">')
