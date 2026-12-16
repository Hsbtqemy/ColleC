"""Import vers un fonds existant et vers une collection (ORG-1)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.config import ConfigLocale
from archives_tool.importers.ecrivain import importer
from archives_tool.models import (
    Collection,
    Fonds,
    Item,
    ItemCollection,
    OperationImport,
)
from archives_tool.profils import charger_profil
from archives_tool.profils.schema import Profil

FIXTURES = Path(__file__).parent / "fixtures" / "profils"
CAS = FIXTURES / "cas_item_simple"
COTES = {"HK-1960-01", "HK-1960-02", "HK-1961-01", "HK-1961-02", "HK-1961-03"}


def _config() -> ConfigLocale:
    return ConfigLocale(utilisateur="Test", racines={"scans_revues": CAS / "arbre"})


def _profil(**changements: Any) -> tuple[Profil, Path]:
    """Le profil `cas_item_simple`, avec ses clés de premier niveau
    remplacées (None retire la clé)."""
    chemin = CAS / "profil.yaml"
    donnees = charger_profil(chemin).model_dump(exclude_none=True)
    for cle, valeur in changements.items():
        if valeur is None:
            donnees.pop(cle, None)
        else:
            donnees[cle] = valeur
    return Profil.model_validate(donnees), chemin


def _importer(session: Session, profil: Profil, chemin: Path, *, dry_run: bool):
    return importer(
        profil, chemin, session, _config(), dry_run=dry_run, cree_par="Alice"
    )


@pytest.fixture
def fonds_autre(session: Session) -> Fonds:
    fonds = creer_fonds(session, FormulaireFonds(cote="AUTRE", titre="Autre fonds"))
    creer_item(
        session, FormulaireItem(cote="AUTRE-1", titre="Déjà là", fonds_id=fonds.id)
    )
    return fonds


def _collection(session: Session, fonds: Fonds, cote: str) -> Collection | None:
    return session.scalar(
        select(Collection).where(
            Collection.fonds_id == fonds.id, Collection.cote == cote
        )
    )


def _cotes_dans(session: Session, collection: Collection) -> set[str]:
    return set(
        session.scalars(
            select(Item.cote)
            .join(ItemCollection, ItemCollection.item_id == Item.id)
            .where(ItemCollection.collection_id == collection.id)
        ).all()
    )


# --- Schéma -----------------------------------------------------------------


def test_le_profil_vise_un_fonds_nouveau_ou_existant_pas_les_deux() -> None:
    with pytest.raises(ValueError, match="l'un ou l'autre"):
        _profil(fonds_existant="AUTRE")
    with pytest.raises(ValueError, match="l'un ou l'autre"):
        _profil(fonds=None)


def test_collection_miroir_refusee_avec_un_fonds_existant() -> None:
    with pytest.raises(ValueError, match="collection_miroir"):
        _profil(fonds=None, fonds_existant="AUTRE", collection_miroir={"titre": "X"})


def test_le_loader_lit_un_profil_vers_un_fonds_existant(tmp_path: Path) -> None:
    texte = (CAS / "profil.yaml").read_text(encoding="utf-8")
    debut, reste = texte.split("fonds:\n", 1)
    _, apres_fonds = reste.split("\ntableur:", 1)
    profil_yaml = tmp_path / "profil.yaml"
    profil_yaml.write_text(
        debut
        + "fonds_existant: AUTRE\ncollection_cible:\n  cote: AUTRE-S1\n"
        + "  titre: Série 1\n\ntableur:"
        + apres_fonds.replace(
            'chemin: "tableur.csv"', f'chemin: "{(CAS / "tableur.csv").as_posix()}"'
        ),
        encoding="utf-8",
    )
    profil = charger_profil(profil_yaml)
    assert profil.fonds is None
    assert profil.fonds_existant == "AUTRE"
    assert profil.collection_cible is not None
    assert profil.collection_cible.cote == "AUTRE-S1"


# --- Fonds existant -----------------------------------------------------------


def test_fonds_existant_dry_run_n_ecrit_rien(
    session: Session, fonds_autre: Fonds
) -> None:
    profil, chemin = _profil(fonds=None, fonds_existant="AUTRE")
    rapport = _importer(session, profil, chemin, dry_run=True)
    assert rapport.erreurs == []
    assert rapport.fonds_cote == "AUTRE"
    assert rapport.fonds_cree is False
    assert rapport.items_crees == 5
    assert session.scalar(select(func.count()).select_from(Item)) == 1


def test_fonds_existant_recoit_les_items_dans_sa_miroir(
    session: Session, fonds_autre: Fonds
) -> None:
    profil, chemin = _profil(fonds=None, fonds_existant="AUTRE")
    rapport = _importer(session, profil, chemin, dry_run=False)
    assert rapport.erreurs == []
    assert rapport.fonds_cree is False
    assert rapport.fonds_id == fonds_autre.id
    assert session.scalar(select(func.count()).select_from(Fonds)) == 1
    miroir = fonds_autre.collection_miroir
    assert _cotes_dans(session, miroir) == COTES | {"AUTRE-1"}
    journal = session.scalar(select(OperationImport))
    assert journal is not None and journal.collection_id == miroir.id


def test_fonds_existant_introuvable(session: Session) -> None:
    profil, chemin = _profil(fonds=None, fonds_existant="NULLEPART")
    rapport = _importer(session, profil, chemin, dry_run=False)
    assert rapport.erreurs == ["Fonds NULLEPART introuvable."]
    assert session.scalar(select(func.count()).select_from(Item)) == 0


def test_un_nouveau_fonds_de_cote_prise_renvoie_vers_fonds_existant(
    session: Session, fonds_autre: Fonds
) -> None:
    fonds = dict(charger_profil(CAS / "profil.yaml").fonds.model_dump(), cote="AUTRE")
    profil, chemin = _profil(fonds=fonds)
    rapport = _importer(session, profil, chemin, dry_run=True)
    assert len(rapport.erreurs) == 1
    assert "fonds_existant: AUTRE" in rapport.erreurs[0]


def test_cotes_deja_prises_refusees_avant_d_ecrire(
    session: Session, fonds_autre: Fonds
) -> None:
    creer_item(
        session,
        FormulaireItem(cote="HK-1960-02", titre="Doublon", fonds_id=fonds_autre.id),
    )
    profil, chemin = _profil(
        fonds=None,
        fonds_existant="AUTRE",
        collection_cible={"cote": "AUTRE-S1", "titre": "Série 1"},
    )
    apercu = _importer(session, profil, chemin, dry_run=True)
    assert len(apercu.erreurs) == 1
    assert "HK-1960-02" in apercu.erreurs[0]

    rapport = _importer(session, profil, chemin, dry_run=False)
    assert rapport.erreurs == apercu.erreurs
    assert rapport.items_crees == 0
    # Rien d'écrit : ni items, ni collection cible, ni journal.
    assert session.scalar(select(func.count()).select_from(Item)) == 2
    assert _collection(session, fonds_autre, "AUTRE-S1") is None
    assert session.scalar(select(OperationImport)) is None


# --- Collection cible ---------------------------------------------------------


def test_collection_creee_dans_un_fonds_existant_avec_parent(
    session: Session, fonds_autre: Fonds
) -> None:
    parent = creer_collection_libre(
        session,
        FormulaireCollection(cote="AUTRE-S", titre="Séries", fonds_id=fonds_autre.id),
    )
    profil, chemin = _profil(
        fonds=None,
        fonds_existant="AUTRE",
        collection_cible={"cote": "AUTRE-S1", "titre": "Série 1", "parent": "AUTRE-S"},
    )
    apercu = _importer(session, profil, chemin, dry_run=True)
    assert apercu.erreurs == []
    assert (apercu.collection_cote, apercu.collection_creee) == ("AUTRE-S1", True)
    assert _collection(session, fonds_autre, "AUTRE-S1") is None

    rapport = _importer(session, profil, chemin, dry_run=False)
    assert rapport.erreurs == []
    assert rapport.collection_creee is True
    cible = _collection(session, fonds_autre, "AUTRE-S1")
    assert cible is not None
    assert cible.titre == "Série 1"
    assert cible.parent_id == parent.id
    assert cible.cree_par == "Alice"
    assert _cotes_dans(session, cible) == COTES
    # Toujours dans la miroir aussi (invariant 6).
    assert COTES <= _cotes_dans(session, fonds_autre.collection_miroir)
    journal = session.scalar(select(OperationImport))
    assert journal is not None and journal.collection_id == cible.id


def test_collection_existante_recoit_les_items_sans_etre_modifiee(
    session: Session, fonds_autre: Fonds
) -> None:
    existante = creer_collection_libre(
        session,
        FormulaireCollection(
            cote="AUTRE-S1", titre="Titre gardé", fonds_id=fonds_autre.id
        ),
    )
    profil, chemin = _profil(
        fonds=None,
        fonds_existant="AUTRE",
        collection_cible={"cote": "AUTRE-S1", "titre": "Ignoré"},
    )
    rapport = _importer(session, profil, chemin, dry_run=False)
    assert rapport.erreurs == []
    assert rapport.collection_creee is False
    assert rapport.collection_id == existante.id
    session.refresh(existante)
    assert existante.titre == "Titre gardé"
    assert _cotes_dans(session, existante) == COTES


def test_collection_creee_avec_un_nouveau_fonds(session: Session) -> None:
    profil, chemin = _profil(collection_cible={"cote": "HK-S1", "titre": "Série 1"})
    rapport = _importer(session, profil, chemin, dry_run=False)
    assert rapport.erreurs == []
    assert rapport.fonds_cree is True
    assert rapport.collection_creee is True
    fonds = session.scalar(select(Fonds).where(Fonds.cote == "HK"))
    cible = _collection(session, fonds, "HK-S1")
    assert cible is not None
    assert _cotes_dans(session, cible) == COTES


@pytest.mark.parametrize(
    ("collection", "attendu"),
    [
        ({"cote": "AUTRE-S1"}, "un titre est requis"),
        ({"cote": "AUTRE-S1", "titre": "S", "parent": "ABSENT"}, "aucune collection"),
        (
            {"cote": "AUTRE-S1", "titre": "S", "parent": "AUTRE"},
            "la miroir ne sert pas",
        ),
    ],
)
def test_collection_a_creer_invalide(
    session: Session, fonds_autre: Fonds, collection: dict, attendu: str
) -> None:
    profil, chemin = _profil(
        fonds=None, fonds_existant="AUTRE", collection_cible=collection
    )
    rapport = _importer(session, profil, chemin, dry_run=False)
    assert len(rapport.erreurs) == 1
    assert attendu in rapport.erreurs[0]
    assert session.scalar(select(func.count()).select_from(Item)) == 1


def test_parent_refuse_avec_un_nouveau_fonds(session: Session) -> None:
    profil, chemin = _profil(
        collection_cible={"cote": "HK-S1", "titre": "S", "parent": "HK-S"}
    )
    rapport = _importer(session, profil, chemin, dry_run=True)
    assert len(rapport.erreurs) == 1
    assert "le fonds est nouveau" in rapport.erreurs[0]


def test_collection_nakala_d_un_autre_deposant_avertie(
    session: Session, fonds_autre: Fonds
) -> None:
    tierce = creer_collection_libre(
        session,
        FormulaireCollection(cote="AUTRE-T", titre="Tierce", fonds_id=fonds_autre.id),
    )
    tierce.nakala_modifiable = False
    session.commit()
    profil, chemin = _profil(
        fonds=None, fonds_existant="AUTRE", collection_cible={"cote": "AUTRE-T"}
    )
    rapport = _importer(session, profil, chemin, dry_run=True)
    assert rapport.erreurs == []
    assert any("autre déposant" in w for w in rapport.warnings)
