"""Le contenu d'une collection inclut ses sous-collections (ORG-1, § 3).

Seule l'appartenance directe est enregistrée : PRESSE contient ART-1,
sa sous-collection PRESSE-DESSINS contient DES-1, et rien ne range DES-1
dans PRESSE. Export, contrôles et recherche limités à PRESSE comptent quand
même DES-1 ; limités à la sous-collection, ils ne voient qu'elle.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_items_a_collection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.api.services.recherche import Scope, rechercher
from archives_tool.exporters._commun import composer_export
from archives_tool.models import Collection
from archives_tool.qa.metadonnees import controler_meta_date_invalide
from archives_tool.qa.orchestrateur import composer_perimetre


@pytest.fixture
def arbre(session: Session) -> tuple[Collection, Collection]:
    fonds = creer_fonds(session, FormulaireFonds(cote="ARC", titre="Archives"))
    presse = creer_collection_libre(
        session, FormulaireCollection(cote="PRESSE", titre="Presse", fonds_id=fonds.id)
    )
    dessins = creer_collection_libre(
        session,
        FormulaireCollection(
            cote="PRESSE-DESSINS",
            titre="Dessins",
            fonds_id=fonds.id,
            parent_id=presse.id,
        ),
    )
    article = creer_item(
        session,
        FormulaireItem(
            cote="ART-1", titre="Article satirique", fonds_id=fonds.id, date="1961"
        ),
    )
    dessin = creer_item(
        session,
        FormulaireItem(
            cote="DES-1",
            titre="Dessin satirique",
            fonds_id=fonds.id,
            date="vers soixante",
        ),
    )
    ajouter_items_a_collection(session, presse.id, [article.id])
    ajouter_items_a_collection(session, dessins.id, [dessin.id])
    return presse, dessins


def test_l_export_d_une_collection_inclut_ses_sous_collections(
    session: Session, arbre: tuple[Collection, Collection]
) -> None:
    presse, dessins = arbre
    assert [i.item.cote for i in composer_export(session, presse).items] == [
        "ART-1",
        "DES-1",
    ]
    assert [i.item.cote for i in composer_export(session, dessins).items] == ["DES-1"]


def test_les_controles_d_une_collection_incluent_ses_sous_collections(
    session: Session, arbre: tuple[Collection, Collection]
) -> None:
    """DES-1 a une date non reconnue : le contrôle de PRESSE la signale."""
    presse, _ = arbre
    perimetre = composer_perimetre(session, collection_id=presse.id)
    resultat = controler_meta_date_invalide(session, perimetre)
    assert resultat.compte_total == 2
    assert [e.references["item_cote"] for e in resultat.exemples] == ["DES-1"]


def test_la_recherche_dans_une_collection_inclut_ses_sous_collections(
    session: Session, arbre: tuple[Collection, Collection]
) -> None:
    presse, dessins = arbre

    def cotes(scope: Scope) -> set[str]:
        resultats = rechercher(session, "satirique", scope=scope, types={"item"})
        return {r.cote for r in resultats.resultats}

    assert cotes(Scope(collection_id=presse.id)) == {"ART-1", "DES-1"}
    assert cotes(Scope(collection_id=dessins.id)) == {"DES-1"}
