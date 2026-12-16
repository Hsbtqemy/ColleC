"""Couche Nakala d'une collection en lecture seule (ORG-1, structure-projet § 6).

Une collection Nakala que la clé n'a pas le droit de modifier (celle d'un
autre déposant) garde sa couche Nakala : titre Nakala, description courte et
DOI. Le formulaire la montre figée, l'édition en ligne la refuse, le service
l'ignore ; seule une mise à jour tirée de Nakala l'écrit. Le titre, la place
dans l'arbre, les descriptions publique et interne et la phase restent à
ColleC.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.api.services.collections import (
    formulaire_depuis_collection,
    modifier_collection,
)
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.demo import peupler_base
from archives_tool.models import Collection

DOI = "10.34847/nkl.coltiers"


def _maj(db: Path, cote: str, **valeurs) -> None:
    engine = creer_engine(db)
    with creer_session_factory(engine)() as s:
        col = s.scalar(select(Collection).where(Collection.cote == cote))
        for cle, val in valeurs.items():
            setattr(col, cle, val)
        s.commit()
    engine.dispose()


def _collection(db: Path, cote: str = "FA-OEUVRES") -> Collection:
    engine = creer_engine(db)
    with creer_session_factory(engine)() as s:
        col = s.scalar(select(Collection).where(Collection.cote == cote))
        s.expunge(col)
    engine.dispose()
    return col


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "demo.db"
    peupler_base(db)
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    for cote in ("FA-OEUVRES", "HK"):
        _maj(
            db,
            cote,
            doi_nakala=DOI if cote == "FA-OEUVRES" else "10.34847/nkl.miroir01",
            titre_nakala="Titre sur Nakala",
            description="Description venue de Nakala",
            nakala_modifiable=False,
        )
    return db


# ---- service ------------------------------------------------------------


def test_le_service_garde_la_couche_nakala_et_ecrit_la_couche_collec(
    base: Path,
) -> None:
    engine = creer_engine(base)
    with creer_session_factory(engine)() as s:
        col = s.scalar(select(Collection).where(Collection.cote == "FA-OEUVRES"))
        f = formulaire_depuis_collection(col)
        f.titre_nakala = "Réécrit"
        f.description = "Réécrite"
        f.doi_nakala = ""
        f.titre = "Œuvres (titre local)"
        f.description_interne = "Note d'équipe"
        modifier_collection(s, col.id, f)
    engine.dispose()
    col = _collection(base)
    assert col.titre_nakala == "Titre sur Nakala"
    assert col.description == "Description venue de Nakala"
    assert col.doi_nakala == DOI
    assert col.titre == "Œuvres (titre local)"
    assert col.description_interne == "Note d'équipe"


def test_une_collection_modifiable_reste_libre(base: Path) -> None:
    _maj(base, "FA-OEUVRES", nakala_modifiable=None)
    engine = creer_engine(base)
    with creer_session_factory(engine)() as s:
        col = s.scalar(select(Collection).where(Collection.cote == "FA-OEUVRES"))
        f = formulaire_depuis_collection(col)
        f.description = "Réécrite"
        modifier_collection(s, col.id, f)
    engine.dispose()
    assert _collection(base).description == "Réécrite"


# ---- édition en ligne ------------------------------------------------------


@pytest.mark.parametrize(
    ("cote", "fonds"), [("FA-OEUVRES", "FA"), ("HK", "HK")], ids=["libre", "miroir"]
)
@pytest.mark.parametrize("champ", ["description", "doi_nakala"])
def test_l_edition_en_ligne_refuse_la_couche_nakala(
    base: Path, cote: str, fonds: str, champ: str
) -> None:
    client = TestClient(app)
    avant = _collection(base, cote)
    url = f"/collection/{cote}/champ/{champ}?fonds={fonds}"
    editeur = client.get(f"/collection/{cote}/champ/{champ}/editer?fonds={fonds}")
    assert editeur.status_code == 403
    resp = client.post(url, data={"version": str(avant.version), "valeur": "X"})
    assert resp.status_code == 403
    assert "lecture seule" in resp.text
    assert _collection(base, cote).version == avant.version


def test_l_edition_en_ligne_garde_la_couche_collec(base: Path) -> None:
    v = _collection(base).version
    resp = TestClient(app).post(
        "/collection/FA-OEUVRES/champ/titre?fonds=FA",
        data={"version": str(v), "valeur": "Œuvres renommées"},
    )
    assert resp.status_code == 200
    col = _collection(base)
    assert col.titre == "Œuvres renommées"
    assert col.description == "Description venue de Nakala"


def test_la_page_ne_propose_pas_d_editer_la_couche_nakala(base: Path) -> None:
    page = TestClient(app).get("/collection/FA-OEUVRES?fonds=FA").text
    assert "/champ/description/editer" not in page
    assert "/champ/doi_nakala/editer" not in page
    assert "/champ/titre/editer" in page
    assert "Description venue de Nakala" in page


def test_la_page_d_une_collection_modifiable_reste_editable(base: Path) -> None:
    page = TestClient(app).get("/collection/FA-CORRESP?fonds=FA").text
    assert "/champ/description/editer" in page
    assert "/champ/doi_nakala/editer" in page


# ---- formulaire de modification ----------------------------------------------


def _attributs(page: str, ident: str) -> str:
    return page.split(f'id="{ident}"')[1].split(">")[0]


def test_le_formulaire_fige_la_couche_nakala(base: Path) -> None:
    page = TestClient(app).get("/collection/FA-OEUVRES/modifier?fonds=FA").text
    assert 'id="lecture-seule-nakala"' in page
    for champ in ("titre_nakala", "description", "doi_nakala"):
        assert "disabled" in _attributs(page, f"champ-{champ}"), champ
    for champ in ("titre", "description_interne", "parent_id"):
        assert "disabled" not in _attributs(page, f"champ-{champ}"), champ


def test_le_formulaire_d_une_collection_modifiable_reste_libre(base: Path) -> None:
    page = TestClient(app).get("/collection/FA-CORRESP/modifier?fonds=FA").text
    assert 'id="lecture-seule-nakala"' not in page
    for champ in ("titre_nakala", "description", "doi_nakala"):
        assert "disabled" not in _attributs(page, f"champ-{champ}"), champ


def test_soumettre_le_formulaire_n_ecrit_que_la_couche_collec(base: Path) -> None:
    avant = _collection(base)
    # Les champs désactivés ne sont pas envoyés par le navigateur ; un envoi
    # forcé est ignoré de même.
    resp = TestClient(app).post(
        "/collection/FA-OEUVRES/modifier?fonds=FA",
        data={
            "version": str(avant.version),
            "titre": avant.titre,
            "titre_nakala": "Forcé",
            "description_interne": "Notée",
            "phase": avant.phase,
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    apres = _collection(base)
    assert apres.titre_nakala == "Titre sur Nakala"
    assert apres.description == "Description venue de Nakala"
    assert apres.doi_nakala == DOI
    assert apres.description_interne == "Notée"
