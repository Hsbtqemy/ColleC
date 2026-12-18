"""Ordre des pages d'un item (ORD-1, `ordre-pages-cadrage.md`).

L'item type, à la Por Favor : un tableur, le PDF, les pages `…_02.jpg` à
`…_06.jpg` puis la couverture `…_01.jpg` en dernier, un JSON.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.api.services.ordre_pages import (
    RAISON_CHANGE,
    RAISON_DOUBLON,
    RAISON_SANS_NUMERO,
    RAISON_SERIES,
    OrdreImpossible,
    annuler,
    apercu,
    appliquer,
    items_de_portee,
    lots_touchant,
    plages,
    proposer,
)
from archives_tool.models import Fichier, Fonds, Item, LotOrdre
from archives_tool.models.enums import EtatFichier, RoleFichier

PF = "Por Favor_1974_num-2"
DESORDRE = [2, 3, 4, 5, 6, 1]


def _noms(item: Item) -> list[str]:
    return [f.nom_fichier for f in sorted(item.fichiers, key=lambda f: f.ordre)]


def _item(
    db: Session,
    fonds: Fonds,
    cote: str,
    pages: list[str],
    *,
    autour: bool = True,
) -> Item:
    """Un item : (tableur, PDF,) pages dans l'ordre donné, (JSON)."""
    item = creer_item(db, FormulaireItem(cote=cote, titre=cote, fonds_id=fonds.id))
    noms = pages
    if autour:
        noms = [f"{PF}.xls", f"{PF}.pdf", *pages, f"{PF}.json"]
    for rang, nom in enumerate(noms, start=1):
        db.add(_fichier(item.id, nom, rang))
    db.commit()
    db.refresh(item)
    return item


def _fichier(item_id: int, nom: str, ordre: int) -> Fichier:
    return Fichier(
        item_id=item_id,
        nom_fichier=nom,
        ordre=ordre,
        iiif_url_nakala=f"https://x/{item_id}/{ordre}/info.json",
    )


def _pages(numeros: list[int], prefixe: str = PF) -> list[str]:
    return [f"{prefixe}_{n:02d}.jpg" for n in numeros]


@pytest.fixture
def fonds(session: Session) -> Fonds:
    return creer_fonds(session, FormulaireFonds(cote="PF", titre="Por Favor"))


@pytest.fixture
def item(session: Session, fonds: Fonds) -> Item:
    return _item(session, fonds, "PF-1", _pages(DESORDRE))


def test_plages_resume_une_suite() -> None:
    assert plages([2, 3, 4, 5, 1]) == "2–5, 1"
    assert plages([8, 9, 10, 27, 1, 2]) == "8–10, 27, 1–2"
    assert plages([]) == ""


def test_les_roles_sont_deduits_du_nom(item: Item) -> None:
    roles = [f.role for f in sorted(item.fichiers, key=lambda f: f.ordre)]
    assert roles[:2] == [RoleFichier.ANNEXE.value, RoleFichier.DOCUMENT.value]
    assert roles[2] == RoleFichier.PAGE.value


def test_couverture_en_dernier_proposee_en_tete_sans_bouger_le_reste(
    item: Item,
) -> None:
    prop = proposer(item)
    assert prop.a_reordonner
    assert (prop.actuel, prop.propose) == ("2–6, 1", "1–6")
    assert prop.manquants == []
    assert [f.nom_fichier for f in prop.nouvel_ordre] == [
        f"{PF}.xls",
        f"{PF}.pdf",
        *_pages([1, 2, 3, 4, 5, 6]),
        f"{PF}.json",
    ]


def test_l_apercu_suit_les_titres_en_tri_naturel(
    session: Session, fonds: Fonds
) -> None:
    """Cotes opaques (comme celles tirées des DOI) : la liste suit les
    titres, les nombres comme des nombres ; la cote sert à défaut de titre."""
    titres = {"PF-zz": "Num.2", "PF-aa": "num.10", "PF-mm": "Num.1", "PF-bb": None}
    items = []
    for cote, titre in titres.items():
        it = _item(session, fonds, cote, _pages(DESORDRE))
        it.titre = titre
        items.append(it)
    ordre = [p.item.cote for p in apercu(items).a_reordonner]
    assert ordre == ["PF-mm", "PF-zz", "PF-aa", "PF-bb"]


def test_l_apercu_n_ecrit_rien(session: Session, item: Item) -> None:
    avant = _noms(item)
    resultat = apercu([item])
    assert len(resultat.a_reordonner) == 1
    session.commit()
    session.refresh(item)
    assert _noms(item) == avant
    assert item.ordre_local_le is None
    assert session.query(LotOrdre).count() == 0


def test_appliquer_range_les_pages_et_pose_la_marque(
    session: Session, item: Item
) -> None:
    valeurs = sorted(f.ordre for f in item.fichiers)
    lot = appliquer(session, [item], portee="item PF-1", utilisateur="Marie")
    session.commit()
    session.refresh(item)
    assert lot is not None and lot.cree_par == "Marie"
    assert _noms(item)[2:8] == _pages([1, 2, 3, 4, 5, 6])
    assert _noms(item)[0] == f"{PF}.xls" and _noms(item)[-1] == f"{PF}.json"
    assert sorted(f.ordre for f in item.fichiers) == valeurs
    assert item.ordre_local_le is not None
    (entree,) = lot.donnees["items"]
    assert entree["cote"] == "PF-1" and entree["marque_avant"] is None
    # Une seconde fois : déjà en ordre, pas de lot.
    assert appliquer(session, [item], portee="item PF-1") is None


def test_numeros_a_trous_ou_debut_decale_proposes_et_signales(
    session: Session, fonds: Fonds
) -> None:
    trous = _item(session, fonds, "PF-2", _pages([8, 9, 10, 4, 5, 7, 1, 2]))
    prop = proposer(trous)
    assert prop.a_reordonner and prop.manquants == [3, 6]
    assert prop.propose == "1–2, 4–5, 7–10"
    decale = _item(session, fonds, "PF-3", _pages([5, 6, 3, 4]))
    prop = proposer(decale)
    assert prop.a_reordonner and prop.manquants == [1, 2]
    assert prop.propose == "3–6"


@pytest.mark.parametrize(
    ("pages", "raison"),
    [
        ([*_pages([2, 1]), f"{PF}_couv.jpg"], RAISON_SANS_NUMERO),
        ([*_pages([2]), *_pages([1], prefixe="Autre")], RAISON_SERIES),
        (_pages([2, 1, 2]), RAISON_DOUBLON),
    ],
)
def test_pas_de_proposition_quand_la_regle_ne_tient_pas(
    session: Session, fonds: Fonds, pages: list[str], raison: str
) -> None:
    item = _item(session, fonds, "PF-9", pages)
    prop = proposer(item)
    assert prop.raison == raison and not prop.a_reordonner
    assert appliquer(session, [item], portee="item PF-9") is None


def test_une_page_inactive_garde_sa_place(session: Session, fonds: Fonds) -> None:
    item = _item(session, fonds, "PF-4", _pages([3, 2, 9, 1]), autour=False)
    inactive = next(f for f in item.fichiers if f.nom_fichier.endswith("_09.jpg"))
    inactive.etat = EtatFichier.CORBEILLE.value
    session.commit()
    prop = proposer(item)
    assert [f.nom_fichier for f in prop.nouvel_ordre] == _pages([1, 2, 9, 3])


def test_moins_de_deux_pages_compte_comme_en_ordre(
    session: Session, fonds: Fonds
) -> None:
    seule = _item(session, fonds, "PF-5", _pages([4]))
    resultat = apercu([seule])
    assert resultat.nb_en_ordre == 1 and not resultat.sans_proposition


def test_portee_collection_sous_collections_comprises_puis_fonds(
    session: Session, fonds: Fonds, item: Item
) -> None:
    autre = _item(session, fonds, "PF-6", _pages([1, 2]))
    hors = _item(session, fonds, "PF-7", _pages([2, 1]))
    annee = creer_collection_libre(
        session, FormulaireCollection(cote="PF-1974", titre="1974", fonds_id=fonds.id)
    )
    mois = creer_collection_libre(
        session,
        FormulaireCollection(
            cote="PF-1974-03", titre="Mars", fonds_id=fonds.id, parent_id=annee.id
        ),
    )
    ajouter_item_a_collection(session, item.id, annee.id)
    ajouter_item_a_collection(session, autre.id, mois.id)
    session.commit()
    cotes = [i.cote for i in items_de_portee(session, collection_id=annee.id)]
    assert cotes == ["PF-1", "PF-6"]
    resultat = apercu(items_de_portee(session, fonds_id=fonds.id))
    assert [p.item.cote for p in resultat.a_reordonner] == ["PF-1", "PF-7"]
    assert resultat.nb_en_ordre == 1
    assert hors.cote not in cotes


def test_annuler_rend_l_ordre_et_la_marque_d_avant(
    session: Session, item: Item
) -> None:
    avant = _noms(item)
    lot = appliquer(session, [item], portee="item PF-1")
    session.commit()
    assert lots_touchant(session, [item.id]) == [lot]
    bilan = annuler(session, lot, utilisateur="Marie")
    session.commit()
    session.refresh(item)
    assert bilan.rendus == ["PF-1"] and not bilan.laisses
    assert _noms(item) == avant
    assert item.ordre_local_le is None
    assert lot.annule and lot.annule_par == "Marie"
    assert lots_touchant(session, [item.id]) == []
    with pytest.raises(OrdreImpossible):
        annuler(session, lot)


def test_annuler_laisse_un_item_dont_l_ordre_a_change_depuis(
    session: Session, fonds: Fonds, item: Item
) -> None:
    autre = _item(session, fonds, "PF-8", _pages([3, 1, 2]))
    lot = appliquer(session, [item, autre], portee="fonds PF")
    session.commit()
    # Depuis : un fichier s'ajoute à PF-8 (mise à jour depuis Nakala).
    session.add(_fichier(autre.id, f"{PF}_04.jpg", 99))
    session.commit()
    session.refresh(autre)
    apres_ajout = _noms(autre)
    bilan = annuler(session, lot)
    session.commit()
    session.refresh(autre)
    assert bilan.rendus == ["PF-1"]
    assert bilan.laisses == [("PF-8", RAISON_CHANGE)]
    assert _noms(autre) == apres_ajout
    assert autre.ordre_local_le is not None
