"""Robustesse des confirmations qui embarquent du texte libre utilisateur.

Trouvé en audit transversal (V0.9.x) : `c.nom` (collaborateur) et
`vocabulaire.libelle` étaient insérés dans une chaîne JS
(`onsubmit="return confirm('…')"`). Une apostrophe cassait la chaîne :
dialogue cassé, voire suppression sans confirmation.

Depuis REF-3 (refondation § 5, règle 5), le message est un simple
attribut `data-confirmer`, échappé par Jinja comme tout attribut, et lu
par `static/js/formulaires.js`. Aucune chaîne JS n'est plus construite
dans les gabarits : une apostrophe n'est qu'un `&#39;`. Ce fichier
verrouille ce motif et l'absence de `onsubmit`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from archives_tool.api.main import app
from archives_tool.api.services.collaborateurs_fonds import (
    FormulaireCollaborateurFonds,
    ajouter_collaborateur_fonds,
)
from archives_tool.api.services.fonds import lire_fonds_par_cote
from archives_tool.api.services.vocabulaires_db import (
    FormulaireVocabulaire,
    creer_vocabulaire,
)
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.demo import peupler_base


@pytest.fixture
def base_demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "demo.db"
    peupler_base(db)
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    return db


def test_supprimer_collab_avec_apostrophe_dans_nom(base_demo: Path) -> None:
    """Un collaborateur dont le nom contient une apostrophe (« L'auteur »)
    doit rendre une dialog robuste — pas un JS string cassé."""
    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        hk = lire_fonds_par_cote(s, "HK")
        ajouter_collaborateur_fonds(
            s,
            hk.id,
            FormulaireCollaborateurFonds(
                nom="L'auteur principal",  # apostrophe dans nom
                roles=["catalogage"],
                periode="",
                notes="",
            ),
        )
        s.commit()
    engine.dispose()

    client = TestClient(app)
    r = client.get("/fonds/HK")
    assert r.status_code == 200
    assert 'data-confirmer="Retirer L&#39;auteur principal de ce fonds ?"' in r.text
    assert "onsubmit" not in r.text


def test_supprimer_vocabulaire_avec_apostrophe_dans_libelle(
    base_demo: Path,
) -> None:
    """Un vocabulaire dont le libellé contient une apostrophe
    (« Dessinateurs d'une époque ») doit rendre une dialog robuste."""
    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        v = creer_vocabulaire(
            s,
            FormulaireVocabulaire(
                code="apostrophe_test",
                libelle="Dessinateurs d'une époque",  # apostrophe dans libelle
            ),
        )
        s.commit()
        vid = v.id
    engine.dispose()

    client = TestClient(app)
    r = client.get(f"/vocabulaires/{vid}")
    assert r.status_code == 200
    assert (
        'data-confirmer="Supprimer définitivement le vocabulaire « Dessinateurs d&#39;une époque »'
        in r.text
    )
    assert "onsubmit" not in r.text


def test_retirer_item_dialog_reste_stable(base_demo: Path) -> None:
    """Garde-fou : le bouton Retirer d'une collection demande confirmation."""
    client = TestClient(app)
    r = client.get("/collection/HK?fonds=HK")
    assert r.status_code == 200
    assert 'data-confirmer="Retirer ' in r.text
    assert "onsubmit" not in r.text


def test_supprimer_champ_dialog_reste_stable(base_demo: Path) -> None:
    """Garde-fou : la suppression d'un champ demande confirmation."""
    from archives_tool.api.services.champs_personnalises import (
        FormulaireChamp,
        creer_champ,
    )
    from archives_tool.models import Collection, TypeCollection
    from sqlalchemy import select

    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        miroir = s.scalar(
            select(Collection).where(
                Collection.cote == "HK",
                Collection.type_collection == TypeCollection.MIROIR.value,
            )
        )
        creer_champ(
            s,
            miroir.id,
            FormulaireChamp(cle="test_garde_fou", libelle="Test"),
        )
        s.commit()
    engine.dispose()

    client = TestClient(app)
    r = client.get("/collection/HK/champs?fonds=HK")
    assert r.status_code == 200
    assert (
        'data-confirmer="Supprimer définitivement le champ « test_garde_fou » ?'
        in r.text
    )
    assert "onsubmit" not in r.text
