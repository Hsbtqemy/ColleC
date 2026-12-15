"""Arbre des collections (ORG-1) : ancêtres, descendants, périmètre, comptes,
titre Nakala.

Arbre de référence, dans le fonds de presse PR :

    PR (miroir)        tous les items
    PF  Por Favor      item 1 directement
      PF-74  1974      items 2, 3 ; item 1 aussi (rattaché aux deux)
        PF-74-T  T1    item 4
      PF-75  1975      item 5
    AX  Axe            item 2 (axe croisé : 2 est aussi dans PF-74)
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services.arbre_collections import (
    ancetres,
    comptes,
    descendants,
    filtre_perimetre,
    nb_fichiers_total,
    nb_items_directs,
    ordonner_en_arbre,
    parents_possibles,
    repartition_et_directs,
    repartition_totale,
    titre_nakala_calcule,
    titre_nakala_effectif,
)
from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
    definir_parent,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.models import Collection, EtatCatalogage, Fichier, Item


def _libre(
    session: Session, cote: str, titre: str, fonds_id: int | None, parent=None
) -> Collection:
    col = creer_collection_libre(
        session, FormulaireCollection(cote=cote, titre=titre, fonds_id=fonds_id)
    )
    if parent is not None:
        definir_parent(session, col.id, parent.id)
    return col


@pytest.fixture
def arbre(session: Session) -> dict:
    fonds = creer_fonds(session, FormulaireFonds(cote="PR", titre="Fonds de presse"))
    pf = _libre(session, "PF", "Por Favor", fonds.id)
    pf74 = _libre(session, "PF-74", "1974", fonds.id, pf)
    t1 = _libre(session, "PF-74-T", "T1", fonds.id, pf74)
    pf75 = _libre(session, "PF-75", "1975", fonds.id, pf)
    axe = _libre(session, "AX", "Axe", fonds.id)
    items = {}
    for n in range(1, 6):
        items[n] = creer_item(
            session,
            FormulaireItem(
                cote=f"PR-{n}",
                titre=f"N° {n}",
                fonds_id=fonds.id,
                etat_catalogage=(
                    EtatCatalogage.VALIDE.value
                    if n == 4
                    else EtatCatalogage.BROUILLON.value
                ),
            ),
        )
    for n, col in (
        (1, pf),
        (1, pf74),
        (2, pf74),
        (3, pf74),
        (4, t1),
        (5, pf75),
        (2, axe),
    ):
        ajouter_item_a_collection(session, items[n].id, col.id)
    for i, n in enumerate((1, 4, 4)):
        session.add(
            Fichier(
                item_id=items[n].id,
                racine="r",
                chemin_relatif=f"f{i}.tif",
                nom_fichier=f"f{i}.tif",
                ordre=i + 1,
            )
        )
    session.commit()
    miroir = fonds.collection_miroir
    return {
        "fonds": fonds,
        "miroir": miroir,
        "pf": pf,
        "pf74": pf74,
        "t1": t1,
        "pf75": pf75,
        "axe": axe,
        "items": items,
    }


def _cotes(collections) -> list[str]:
    return [c.cote for c in collections]


def test_ancetres_de_la_racine_au_parent(session: Session, arbre: dict) -> None:
    assert _cotes(ancetres(session, arbre["t1"])) == ["PF", "PF-74"]
    assert ancetres(session, arbre["pf"]) == []


def test_descendants_en_ordre_d_arbre(session: Session, arbre: dict) -> None:
    assert _cotes(descendants(session, arbre["pf"].id)) == ["PF-74", "PF-74-T", "PF-75"]
    assert descendants(session, arbre["t1"].id) == []


def test_ordonner_en_arbre_miroir_en_tete_et_profondeurs(
    session: Session, arbre: dict
) -> None:
    toutes = session.scalars(
        select(Collection)
        .where(Collection.fonds_id == arbre["fonds"].id)
        .order_by(Collection.titre)
    ).all()
    assert [(c.cote, p) for c, p in ordonner_en_arbre(toutes)] == [
        ("PR", 0),
        ("AX", 0),
        ("PF", 0),
        ("PF-74", 1),
        ("PF-74-T", 2),
        ("PF-75", 1),
    ]


def test_le_perimetre_comprend_les_sous_collections_sans_doublon(
    session: Session, arbre: dict
) -> None:
    def perimetre(col) -> list[str]:
        return sorted(
            session.scalars(select(Item.cote).where(filtre_perimetre(col.id))).all()
        )

    assert perimetre(arbre["pf"]) == ["PR-1", "PR-2", "PR-3", "PR-4", "PR-5"]
    assert perimetre(arbre["pf74"]) == ["PR-1", "PR-2", "PR-3", "PR-4"]
    assert perimetre(arbre["t1"]) == ["PR-4"]
    assert perimetre(arbre["axe"]) == ["PR-2"]


def test_comptes_directs_et_totaux(session: Session, arbre: dict) -> None:
    ids = [arbre[k].id for k in ("miroir", "pf", "pf74", "t1", "pf75", "axe")]
    rep = repartition_totale(session, ids)
    directs = nb_items_directs(session, ids)
    fichiers = nb_fichiers_total(session, ids)

    pf, pf74 = arbre["pf"].id, arbre["pf74"].id
    # Item 1 est dans PF et dans PF-74 : compté une fois dans le total de PF.
    assert sum(rep[pf].values()) == 5
    assert directs[pf] == 1
    assert sum(rep[pf74].values()) == 4
    assert directs[pf74] == 3
    assert rep[pf74] == {"brouillon": 3, "valide": 1}
    assert sum(rep[arbre["miroir"].id].values()) == 5
    # Fichiers : un sur l'item 1, deux sur l'item 4.
    assert fichiers[pf] == 3
    assert fichiers[arbre["t1"].id] == 2
    assert arbre["pf75"].id not in fichiers
    # La même requête donne les directs.
    rep2, directs2 = repartition_et_directs(session, ids)
    assert rep2 == rep
    assert {k: v for k, v in directs2.items() if v} == {
        k: v for k, v in directs.items() if v
    }


def test_comptes_d_une_collection(session: Session, arbre: dict) -> None:
    c = comptes(session, arbre["pf"])
    assert (c.items_directs, c.items_total, c.fichiers_total, c.sous_collections) == (
        1,
        5,
        3,
        2,
    )


def test_parents_possibles_excluent_la_collection_et_ses_descendants(
    session: Session, arbre: dict
) -> None:
    pour_pf74 = parents_possibles(
        session, fonds_id=arbre["fonds"].id, collection=arbre["pf74"]
    )
    assert [(c.cote, p) for c, p in pour_pf74] == [("AX", 0), ("PF", 0), ("PF-75", 1)]
    # Nouvelle collection : toutes les libres du fonds, jamais la miroir.
    nouvelle = parents_possibles(session, fonds_id=arbre["fonds"].id)
    assert "PR" not in _cotes(c for c, _ in nouvelle)
    assert len(nouvelle) == 5


def test_titre_nakala_calcule_depuis_l_arbre(session: Session, arbre: dict) -> None:
    t1 = arbre["t1"]
    assert titre_nakala_calcule(t1, ancetres(session, t1)) == (
        "Fonds de presse / Por Favor – 1974 – T1"
    )
    assert titre_nakala_effectif(arbre["pf"]) == "Fonds de presse / Por Favor"
    assert titre_nakala_effectif(arbre["miroir"]) == "Fonds de presse"


def test_titre_nakala_rempli_l_emporte(session: Session, arbre: dict) -> None:
    pf75 = arbre["pf75"]
    pf75.titre_nakala = "  Por Favor, année 1975 "
    session.commit()
    assert titre_nakala_effectif(pf75) == "Por Favor, année 1975"


def test_titre_nakala_suit_un_renommage(session: Session, arbre: dict) -> None:
    arbre["pf"].titre = "Por Favor (Barcelone)"
    session.commit()
    assert titre_nakala_effectif(arbre["pf74"]) == (
        "Fonds de presse / Por Favor (Barcelone) – 1974"
    )


def test_titre_nakala_d_une_transversale_sans_fonds(session: Session) -> None:
    a = _libre(session, "TA", "Thème", None)
    b = _libre(session, "TB", "Sous-thème", None, a)
    assert titre_nakala_effectif(b) == "Thème – Sous-thème"


def test_la_cartographie_du_fonds_suit_l_arbre(session: Session, arbre: dict) -> None:
    """Synthèse du fonds : chaque collection compte son périmètre ; un item
    partagé avec un ancêtre n'est pas un « partage », un item dans deux
    branches (PF-74 et AX) l'est."""
    from archives_tool.api.services.pages.fonds import (
        _composer_cartographie_collections,
    )

    carto = _composer_cartographie_collections(session, arbre["fonds"])
    par_cote = {e.cote: e for e in carto.entrees}
    assert [(e.cote, e.profondeur) for e in carto.entrees] == [
        ("PR", 0),
        ("AX", 0),
        ("PF", 0),
        ("PF-74", 1),
        ("PF-74-T", 2),
        ("PF-75", 1),
    ]
    assert par_cote["PF"].nb_items == 5
    assert par_cote["PF"].nb_partages == 1  # l'item 2, aussi dans AX
    assert par_cote["PF-74"].nb_partages == 1
    assert par_cote["PF-74-T"].nb_partages == 0
    assert par_cote["AX"].nb_partages == 1
    # Item 1 est dans PF et PF-74 (même lignée) : une seule branche.
    assert carto.nb_items_dans_plusieurs_libres == 1
    assert carto.nb_items_dans_libres == 5


def test_le_depot_nakala_envoie_le_titre_effectif(
    session: Session, arbre: dict
) -> None:
    from archives_tool.api.services.nakala_depot import collection_vers_metas

    def titre(col) -> str:
        return next(
            m["value"]
            for m in collection_vers_metas(col)
            if m["propertyUri"].endswith("#title")
        )

    assert titre(arbre["pf74"]) == "Fonds de presse / Por Favor – 1974"
    assert titre(arbre["miroir"]) == "Fonds de presse"
    arbre["pf74"].titre_nakala = "Por Favor 1974"
    assert titre(arbre["pf74"]) == "Por Favor 1974"
