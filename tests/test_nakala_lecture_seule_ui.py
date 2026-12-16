"""Couche Nakala en lecture seule dans l'interface (ORG-1, structure-projet § 6).

Un item dont la clé Nakala n'a pas le droit de modifier la donnée garde sa
couche Nakala (titre, description, date, langue, type, DOI, métadonnées
Nakala) : le formulaire la montre figée, l'édition en ligne la refuse, le
service l'ignore. La couche ColleC (état, numéro, notes) reste modifiable.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from archives_tool.api.main import app
from archives_tool.api.services.items import (
    formulaire_depuis_item,
    modifier_item,
)
from archives_tool.api.templating import templates
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.demo import peupler_base
from archives_tool.models import Item


def _maj(db: Path, cotes: list[str] | None = None, **valeurs) -> None:
    engine = creer_engine(db)
    with creer_session_factory(engine)() as s:
        requete = select(Item).where(Item.fonds.has(cote="HK"))
        if cotes is not None:
            requete = requete.where(Item.cote.in_(cotes))
        for item in s.scalars(requete):
            for cle, val in valeurs.items():
                setattr(item, cle, val)
        s.commit()
    engine.dispose()


def _item(db: Path, cote: str = "HK-001") -> Item:
    engine = creer_engine(db)
    with creer_session_factory(engine)() as s:
        item = s.scalar(select(Item).where(Item.cote == cote))
        s.expunge(item)
    engine.dispose()
    return item


@pytest.fixture
def base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "demo.db"
    peupler_base(db)
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    _maj(
        db,
        ["HK-001"],
        doi_nakala="10.34847/nkl.tiers001",
        nakala_modifiable=False,
        metadonnees={"createurs": ["Autre, A."], "note_colle": "à revoir"},
    )
    return db


# ---- service ------------------------------------------------------------


def test_le_service_garde_la_couche_nakala_et_ecrit_la_couche_collec(
    base: Path,
) -> None:
    engine = creer_engine(base)
    with creer_session_factory(engine)() as s:
        item = s.scalar(select(Item).where(Item.cote == "HK-001"))
        titre = item.titre
        f = formulaire_depuis_item(item)
        f.titre = "Titre réécrit"
        f.description = "Description réécrite"
        f.doi_nakala = ""
        f.notes_internes = "Note d'équipe"
        f.numero = "42"
        f.metadonnees = {"createurs": ["Moi"], "note_colle": "vu"}
        modifier_item(s, item.id, f)
    engine.dispose()
    apres = _item(base)
    assert apres.titre == titre
    assert apres.description != "Description réécrite"
    assert apres.doi_nakala == "10.34847/nkl.tiers001"
    assert apres.metadonnees["createurs"] == ["Autre, A."]
    assert apres.notes_internes == "Note d'équipe"
    assert apres.numero == "42"
    assert apres.metadonnees["note_colle"] == "vu"


def test_une_mise_a_jour_tiree_de_nakala_ecrit_la_couche_nakala(base: Path) -> None:
    engine = creer_engine(base)
    with creer_session_factory(engine)() as s:
        item = s.scalar(select(Item).where(Item.cote == "HK-001"))
        f = formulaire_depuis_item(item)
        f.titre = "Titre venu de Nakala"
        modifier_item(s, item.id, f, depuis_nakala=True)
    engine.dispose()
    assert _item(base).titre == "Titre venu de Nakala"


# ---- édition en ligne ------------------------------------------------------


def test_l_edition_en_ligne_refuse_la_couche_nakala(base: Path) -> None:
    client = TestClient(app)
    v = _item(base).version
    editeur = client.get("/item/HK-001/champ/titre/editer?fonds=HK")
    assert editeur.status_code == 403
    resp = client.post(
        "/item/HK-001/champ/titre?fonds=HK", data={"version": str(v), "valeur": "X"}
    )
    assert resp.status_code == 403
    assert "lecture seule" in resp.text
    assert _item(base).version == v


def test_l_edition_en_ligne_garde_la_couche_collec(base: Path) -> None:
    v = _item(base).version
    resp = TestClient(app).post(
        "/item/HK-001/champ/etat_catalogage?fonds=HK",
        data={"version": str(v), "valeur": "verifie"},
    )
    assert resp.status_code == 200
    assert _item(base).etat_catalogage == "verifie"


def test_la_page_item_ne_propose_pas_d_editer_la_couche_nakala(base: Path) -> None:
    page = TestClient(app).get("/item/HK-001?fonds=HK").text
    assert "/item/HK-001/champ/titre/editer" not in page
    assert "/item/HK-001/champ/etat_catalogage/editer" in page
    assert 'id="item-lecture-seule-nakala"' in page
    assert "Pousser vers Nakala" not in page


# ---- formulaire de modification ----------------------------------------------


def test_le_formulaire_fige_la_couche_nakala(base: Path) -> None:
    page = TestClient(app).get("/item/HK-001/modifier?fonds=HK").text
    assert 'id="lecture-seule-nakala"' in page
    titre = page.split('id="champ-titre"')[1].split(">")[0]
    assert "disabled" in titre
    notes = page.split('id="champ-notes_internes"')[1].split(">")[0]
    assert "disabled" not in notes


def test_le_formulaire_d_un_item_modifiable_reste_libre(base: Path) -> None:
    page = TestClient(app).get("/item/HK-002/modifier?fonds=HK").text
    assert 'id="lecture-seule-nakala"' not in page
    assert "disabled" not in page.split('id="champ-titre"')[1].split(">")[0]


def test_soumettre_le_formulaire_n_ecrit_que_la_couche_collec(base: Path) -> None:
    avant = _item(base)
    resp = TestClient(app).post(
        "/item/HK-001/modifier?fonds=HK",
        data={
            "version": str(avant.version),
            "titre": "Forcé",
            "notes_internes": "Notée",
            "etat_catalogage": avant.etat_catalogage,
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    apres = _item(base)
    assert apres.titre == avant.titre
    assert apres.notes_internes == "Notée"


# ---- page fonds et aperçus -------------------------------------------------


def test_le_fonds_signale_ses_items_en_lecture_seule(base: Path) -> None:
    page = TestClient(app).get("/fonds/HK").text
    assert 'id="fonds-lecture-seule-nakala"' in page
    assert "1 item(s) en lecture seule" in page


def test_un_fonds_tout_en_lecture_seule_se_range_mais_ne_se_pousse_pas(
    base: Path,
) -> None:
    """Sans droit sur aucune donnée : ni push ni publication ; déposer reste
    offert (créer sa collection et y ranger les données, ORG-1)."""
    _maj(base, nakala_modifiable=False)
    page = TestClient(app).get("/fonds/HK").text
    assert "la clé n’a le droit de modifier aucune" in page
    assert "ranger dans ses propres collections" in page
    assert "Déposer sur Nakala" in page
    for bouton in ("Pousser vers Nakala", "Publier la collection"):
        assert bouton not in page


def test_les_apercus_listent_les_items_en_lecture_seule() -> None:
    partiel = templates.get_template("partials/nakala_lecture_seule.html")
    html = partiel.render(cotes=["A-1", "A-2"], consequence="laissés de côté")
    assert "2 item(s) en lecture seule sur Nakala — laissés de côté" in html
    assert "<code>A-2</code>" in html
    assert partiel.render(cotes=[], consequence="x").strip() == ""
