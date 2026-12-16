"""Synchronisation de l'organisation d'un fonds avec Nakala (ORG-1).

Arbre local : fonds PR (miroir déposée) ; Por Favor PF (déposée) › 1974
PF-74 (déposée) › T1 PF-74-T (pas déposée) ; Axe AX (déposée, vide en local).
PR-1 est dans T1, PR-2 directement dans PF, PR-3 n'est pas déposé.

État Nakala de départ : la miroir contient PR-1 et PR-2 ; PF ne contient que
PR-1 ; PF-74 contient PR-2 (qui en est sorti en local) ; AX contient PR-1 et
un dépôt inconnu de ColleC. Le titre de PF-74 est périmé.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from archives_tool.api.services.arbre_collections import titre_nakala_effectif
from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
    definir_parent,
    retirer_item_de_collection,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.api.services.nakala_depot import (
    DepotImpossible,
    collection_vers_metas,
)
from archives_tool.api.services.nakala_organisation import (
    appliquer_organisation,
    planifier_organisation,
)
from _faux_nakala import FauxNakala

MIROIR = "10.34847/nkl.miroir"
PF = "10.34847/nkl.pf"
PF74 = "10.34847/nkl.pf74"
AX = "10.34847/nkl.ax"
D1 = "10.34847/nkl.d1"
D2 = "10.34847/nkl.d2"
ETRANGER = "10.34847/nkl.etranger"
TITRE = "http://nakala.fr/terms#title"
SUJET = "http://purl.org/dc/terms/subject"


@pytest.fixture
def fonds_arbre(session: Session) -> dict:
    fonds = creer_fonds(session, FormulaireFonds(cote="PR", titre="Fonds de presse"))
    miroir = fonds.collection_miroir
    miroir.doi_nakala = MIROIR

    def libre(cote, titre, parent=None, doi=None):
        col = creer_collection_libre(
            session, FormulaireCollection(cote=cote, titre=titre, fonds_id=fonds.id)
        )
        if parent is not None:
            definir_parent(session, col.id, parent.id)
        col.doi_nakala = doi
        return col

    pf = libre("PF", "Por Favor", doi=PF)
    pf74 = libre("PF-74", "1974", pf, doi=PF74)
    t1 = libre("PF-74-T", "T1", pf74)
    ax = libre("AX", "Axe", doi=AX)

    def item(cote, doi, collection):
        it = creer_item(
            session, FormulaireItem(cote=cote, titre=cote, fonds_id=fonds.id)
        )
        it.doi_nakala = doi
        if collection is not None:
            ajouter_item_a_collection(session, it.id, collection.id)
        return it

    pr1 = item("PR-1", D1, t1)
    pr2 = item("PR-2", D2, pf)
    item("PR-3", None, None)
    session.commit()

    nakala = FauxNakala()
    nakala.ajouter(MIROIR, collection_vers_metas(miroir), [D1, D2])
    nakala.ajouter(PF, collection_vers_metas(pf), [D1])
    nakala.ajouter(
        PF74,
        [
            {"propertyUri": TITRE, "value": "1974", "lang": None},
            {"propertyUri": SUJET, "value": "presse", "lang": "fr"},
        ],
        [D2],
    )
    nakala.ajouter(AX, collection_vers_metas(ax), [D1, ETRANGER])
    return {
        "fonds": fonds,
        "nakala": nakala,
        "t1": t1,
        "pf74": pf74,
        "pr1": pr1,
        "pr2": pr2,
    }


def test_le_plan_compare_l_arbre_local_aux_collections_nakala(
    session: Session, fonds_arbre: dict
) -> None:
    plan = planifier_organisation(session, fonds_arbre["nakala"], fonds_arbre["fonds"])

    assert [
        (c.cote, c.titre_nakala, c.profondeur, c.nb_items) for c in plan.creations
    ] == [("PF-74-T", titre_nakala_effectif(fonds_arbre["t1"]), 2, 1)]
    assert [t.cote for t in plan.titres] == ["PF-74"]
    assert [
        (r.cote, [(c.cote, c.doi) for c in r.cibles]) for r in plan.rattachements
    ] == [
        ("PR-1", [("PF-74", PF74), ("PF-74-T", None)]),
        ("PR-2", [("PF", PF)]),
    ]
    assert [(d.item_cote, d.collection_cote) for d in plan.detachements] == [
        ("PR-1", "AX"),
        ("PR-2", "PF-74"),
    ]
    assert [(v.cote, v.nb_depots_actuels) for v in plan.videes] == [("AX", 2)]
    assert plan.hors_collec == [("AX", ETRANGER)]
    assert fonds_arbre["nakala"].ecritures == []


def test_le_titre_corrige_garde_les_metas_que_collec_ne_gere_pas(
    session: Session, fonds_arbre: dict
) -> None:
    nakala = fonds_arbre["nakala"]
    appliquer_organisation(session, nakala, nakala, fonds_arbre["fonds"], dry_run=False)
    metas = nakala.collections[PF74]["metas"]
    assert {"propertyUri": SUJET, "value": "presse", "lang": "fr"} in metas
    titres = [m["value"] for m in metas if m["propertyUri"] == TITRE]
    assert titres == [titre_nakala_effectif(fonds_arbre["pf74"])]


def test_en_dry_run_rien_n_est_ecrit(session: Session, fonds_arbre: dict) -> None:
    nakala = fonds_arbre["nakala"]
    rapport = appliquer_organisation(session, nakala, nakala, fonds_arbre["fonds"])
    assert rapport.dry_run and rapport.plan.a_faire
    assert nakala.ecritures == []
    assert fonds_arbre["t1"].doi_nakala is None


def test_par_defaut_tout_est_cree_et_rattache_rien_n_est_detache(
    session: Session, fonds_arbre: dict
) -> None:
    nakala = fonds_arbre["nakala"]
    rapport = appliquer_organisation(
        session, nakala, nakala, fonds_arbre["fonds"], dry_run=False
    )
    nouvelle = fonds_arbre["t1"].doi_nakala
    assert rapport.creees == [("PF-74-T", nouvelle)]
    assert rapport.titres_corriges == ["PF-74"]
    assert rapport.nb_rattachements == 3 and rapport.nb_detachements == 0
    assert rapport.erreurs == []
    assert sorted(nakala.lire_collections_depot(D1)) == sorted(
        [MIROIR, PF, PF74, AX, nouvelle]
    )
    assert sorted(nakala.lire_collections_depot(D2)) == sorted([MIROIR, PF, PF74])


def test_une_creation_decochee_n_est_ni_creee_ni_cible(
    session: Session, fonds_arbre: dict
) -> None:
    nakala = fonds_arbre["nakala"]
    rapport = appliquer_organisation(
        session, nakala, nakala, fonds_arbre["fonds"], creer=set(), dry_run=False
    )
    assert rapport.creees == []
    assert fonds_arbre["t1"].doi_nakala is None
    assert ("rattacher", D1, (PF74,)) in nakala.ecritures


def test_seuls_les_detachements_coches_sont_faits(
    session: Session, fonds_arbre: dict
) -> None:
    nakala = fonds_arbre["nakala"]
    plan = planifier_organisation(session, nakala, fonds_arbre["fonds"])
    pr2_pf74 = next(d.cle for d in plan.detachements if d.item_cote == "PR-2")

    rapport = appliquer_organisation(
        session,
        nakala,
        nakala,
        fonds_arbre["fonds"],
        detacher=[pr2_pf74],
        dry_run=False,
    )
    assert rapport.nb_detachements == 1
    assert PF74 not in nakala.lire_collections_depot(D2)
    assert AX in nakala.lire_collections_depot(D1)


def test_apres_synchronisation_complete_il_ne_reste_que_le_signalement(
    session: Session, fonds_arbre: dict
) -> None:
    """Une collection vidée reste signalée et n'est jamais supprimée ; le
    dépôt inconnu de ColleC n'est pas touché."""
    nakala = fonds_arbre["nakala"]
    plan = planifier_organisation(session, nakala, fonds_arbre["fonds"])
    appliquer_organisation(
        session,
        nakala,
        nakala,
        fonds_arbre["fonds"],
        detacher=[d.cle for d in plan.detachements],
        dry_run=False,
    )
    apres = planifier_organisation(session, nakala, fonds_arbre["fonds"])
    assert not apres.a_faire
    assert [v.cote for v in apres.videes] == ["AX"]
    assert nakala.collections[AX]["membres"] == {ETRANGER}


def test_une_erreur_sur_un_item_n_arrete_pas_les_autres(
    session: Session, fonds_arbre: dict
) -> None:
    nakala = fonds_arbre["nakala"]
    nakala.echec_pour = {D1}
    rapport = appliquer_organisation(
        session, nakala, nakala, fonds_arbre["fonds"], dry_run=False
    )
    assert [c for c, _ in rapport.erreurs] == ["PR-1"]
    assert PF in nakala.lire_collections_depot(D2)


def test_une_collection_illisible_est_signalee_sans_bloquer(
    session: Session, fonds_arbre: dict
) -> None:
    nakala = fonds_arbre["nakala"]
    del nakala.collections[AX]
    plan = planifier_organisation(session, nakala, fonds_arbre["fonds"])
    assert [c for c, _ in plan.erreurs] == ["AX"]
    assert not any(d.collection_cote == "AX" for d in plan.detachements)
    assert [r.cote for r in plan.rattachements] == ["PR-1", "PR-2"]


def test_il_faut_une_miroir_deposee(session: Session, fonds_arbre: dict) -> None:
    fonds_arbre["fonds"].collection_miroir.doi_nakala = None
    session.commit()
    with pytest.raises(DepotImpossible, match="miroir"):
        planifier_organisation(session, fonds_arbre["nakala"], fonds_arbre["fonds"])


_TIERS = {"isOwner": False, "isAdmin": False, "isEditor": False, "isDepositor": False}


def test_organiser_localement_un_fonds_tiers_ne_pousse_rien(session: Session) -> None:
    """Fonds rapatrié d'un autre déposant : miroir et collections à plat, en
    lecture seule. Les ranger en arbre, les renommer, déplacer une donnée de
    l'une à l'autre reste local : la synchronisation n'a rien à faire et
    n'écrit rien sur Nakala."""
    fonds = creer_fonds(session, FormulaireFonds(cote="SOM", titre="Somers"))
    miroir = fonds.collection_miroir
    miroir.doi_nakala, miroir.titre_nakala = MIROIR, "Archivo Somers"
    nakala = FauxNakala()
    cols = {}
    for cote, doi in (("CARTAS", PF), ("MANUS", PF74)):
        col = creer_collection_libre(
            session, FormulaireCollection(cote=cote, titre=cote, fonds_id=fonds.id)
        )
        col.doi_nakala, col.titre_nakala = doi, cote.capitalize()
        cols[cote] = col
    for col in (miroir, *cols.values()):
        col.nakala_modifiable = False
    carta = creer_item(
        session, FormulaireItem(cote="AS-1", titre="Carta", fonds_id=fonds.id)
    )
    carta.doi_nakala, carta.nakala_modifiable = D1, False
    ajouter_item_a_collection(session, carta.id, cols["CARTAS"].id)
    session.commit()
    nakala.ajouter(MIROIR, collection_vers_metas(miroir), [D1], _TIERS)
    nakala.ajouter(PF, collection_vers_metas(cols["CARTAS"]), [D1], _TIERS)
    nakala.ajouter(PF74, collection_vers_metas(cols["MANUS"]), [], _TIERS)

    # Organisation locale : MANUS sous CARTAS, renommée ; la carta passe
    # de CARTAS à MANUS.
    definir_parent(session, cols["MANUS"].id, cols["CARTAS"].id)
    cols["MANUS"].titre = "Manuscrits (rangement local)"
    ajouter_item_a_collection(session, carta.id, cols["MANUS"].id)
    retirer_item_de_collection(session, carta.id, cols["CARTAS"].id)
    session.commit()

    plan = planifier_organisation(session, nakala, fonds)
    assert sorted(plan.collections_lecture_seule) == ["CARTAS", "MANUS", "SOM"]
    assert not plan.a_faire
    rapport = appliquer_organisation(session, nakala, nakala, fonds, dry_run=False)
    assert rapport.creees == [] and rapport.titres_corriges == []
    assert rapport.nb_rattachements == 0 and rapport.nb_detachements == 0
    assert nakala.ecritures == []
