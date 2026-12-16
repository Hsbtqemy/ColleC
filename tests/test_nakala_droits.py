"""Droits par donnée et par collection sur Nakala (ORG-1).

Lecture des droits (drapeaux de `GET /datas/{id}` et `GET /collections/{id}`,
portée `editable`), pose de `Item.nakala_modifiable` et
`Collection.nakala_modifiable` au rapatriement et au dépôt, refus de toute
écriture vers une donnée en lecture seule. Ranger une donnée dans une
collection dépend des droits sur la collection, pas sur la donnée (sonde du
2026-12-16) : la donnée d'un autre déposant se range dans ses collections.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from _faux_nakala import AX, D1, PF, FauxNakala, amorcer_fonds_organise
from archives_tool.api.services.collections import (
    FormulaireCollection,
    ajouter_item_a_collection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.api.services.nakala import rapatrier, rapatrier_collections
from archives_tool.api.services.nakala_depot import (
    COLLECTION_A_CREER,
    LectureSeuleNakala,
    PublicationReservee,
    deposer_collection,
    pousser_collection,
    pousser_item,
    publier_collection,
    publier_item,
    rattacher_item,
)
from archives_tool.api.services.nakala_fichiers import pousser_fichiers_item
from archives_tool.api.services.nakala_organisation import planifier_organisation
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.external.nakala.droits import (
    dois_modifiables,
    modifiable_depuis_donnee,
    publiable_depuis_donnee,
)
from archives_tool.external.nakala.mapper import mapper_depot
from archives_tool.models import Collection, Fonds, Item

_NKL = "http://nakala.fr/terms#"


def _donnee(ident: str, **drapeaux) -> dict:
    return {
        "identifier": f"10.34847/nkl.{ident}",
        "status": "published",
        "version": 1,
        "metas": [{"propertyUri": f"{_NKL}title", "value": ident}],
        "files": [],
        **drapeaux,
    }


# ---- lecture des droits ------------------------------------------------


@pytest.mark.parametrize(
    ("drapeaux", "attendu"),
    [
        (
            {"isOwner": True, "isAdmin": True, "isEditor": True, "isDepositor": True},
            True,
        ),
        ({"isOwner": False, "isAdmin": False, "isEditor": True}, True),
        (
            {
                "isOwner": False,
                "isAdmin": False,
                "isEditor": False,
                "isDepositor": True,
            },
            False,
        ),
        ({"isOwner": False, "isAdmin": False, "isEditor": False}, False),
        ({}, None),  # listing de collection : pas de drapeaux
    ],
)
def test_droit_lu_dans_la_donnee(drapeaux: dict, attendu: bool | None) -> None:
    assert modifiable_depuis_donnee(_donnee("x", **drapeaux)) is attendu


class _ClientPortee:
    """Portée `editable` en pages de deux ; compte les appels."""

    base_url = "https://apitest.nakala.fr"

    def __init__(self, editables: list[str], api_key: str | None = "k") -> None:
        self.api_key = api_key
        self.editables = editables
        self.appels: list[tuple[str, int, int]] = []

    def lister_depots(self, scope, *, page=1, taille=25):
        self.appels.append((scope, page, taille))
        tranche = self.editables[(page - 1) * 2 : page * 2]
        return {
            "totalRecords": len(self.editables),
            "data": [{"identifier": d} for d in tranche],
        }


def test_la_portee_editable_est_lue_page_a_page(monkeypatch) -> None:
    import archives_tool.external.nakala.droits as droits

    monkeypatch.setattr(droits, "TAILLE_PAGE", 2)
    client = _ClientPortee(["10.34847/nkl.a", "10.34847/nkl.b", "10.34847/nkl.c"])
    assert dois_modifiables(client) == {
        "10.34847/nkl.a",
        "10.34847/nkl.b",
        "10.34847/nkl.c",
    }
    assert [a[:2] for a in client.appels] == [("editable", 1), ("editable", 2)]


def test_sans_cle_rien_n_est_modifiable() -> None:
    client = _ClientPortee(["10.34847/nkl.a"], api_key=None)
    assert dois_modifiables(client) == set()
    assert client.appels == []


# ---- pose au rapatriement -----------------------------------------------


class _ClientCollection(_ClientPortee):
    def __init__(self, donnees: list[str], editables: list[str]) -> None:
        super().__init__([f"10.34847/nkl.{e}" for e in editables])
        self.donnees = donnees

    def lire_collection(self, doi):
        return {"metas": [{"propertyUri": f"{_NKL}title", "value": "Col"}]}

    def lister_depots_collection(self, doi, *, page=1, taille=50):
        return {
            "data": [_donnee(i) for i in self.donnees] if page == 1 else [],
            "currentPage": page,
            "lastPage": 1,
        }


def test_le_rapatriement_pose_les_droits_de_chaque_item(session: Session) -> None:
    creer_fonds(session, FormulaireFonds(cote="MIX", titre="Fonds mêlé"))
    client = _ClientCollection(["mien", "autre"], editables=["mien"])
    apercu = rapatrier_collections(
        session, client, ["10.34847/nkl.col"], fonds_cote="MIX", dry_run=True
    )
    assert apercu.lecture_seule == ["col-autre"]

    rapatrier_collections(session, client, ["10.34847/nkl.col"], fonds_cote="MIX")
    droits = {i.cote: i.nakala_modifiable for i in session.scalars(select(Item)).all()}
    assert droits == {"col-mien": True, "col-autre": False}


class _ClientCollectionTierce(_ClientCollection):
    def lire_collection(self, doi):
        return {
            **super().lire_collection(doi),
            "isOwner": False,
            "isAdmin": False,
            "isEditor": False,
            "isDepositor": False,
        }


def test_le_rapatriement_pose_le_droit_de_la_collection(session: Session) -> None:
    creer_fonds(session, FormulaireFonds(cote="MIX", titre="Fonds mêlé"))
    client = _ClientCollectionTierce(["autre"], editables=[])
    apercu = rapatrier_collections(
        session, client, ["10.34847/nkl.col"], fonds_cote="MIX", dry_run=True
    )
    assert [c.modifiable for c in apercu.cibles] == [False]

    rapatrier_collections(session, client, ["10.34847/nkl.col"], fonds_cote="MIX")
    col = session.scalar(select(Collection).where(Collection.cote == "col"))
    assert col.nakala_modifiable is False and col.nakala_en_lecture_seule


def test_un_depot_lu_seul_porte_ses_drapeaux(session: Session) -> None:
    fonds = creer_fonds(session, FormulaireFonds(cote="F", titre="F"))
    brut = _donnee("seul", isOwner=False, isAdmin=False, isEditor=False)
    r = rapatrier(session, mapper_depot(brut), brut, fonds_id=fonds.id)
    assert session.get(Item, r.item_id).nakala_modifiable is False


# ---- refus des écritures ----------------------------------------------


class _Interdit:
    """Client qui échoue au moindre appel : rien ne doit partir."""

    base_url = "https://apitest.nakala.fr"

    def __getattr__(self, nom):
        raise AssertionError(f"appel Nakala inattendu : {nom}")


@pytest.fixture
def item_tiers(session: Session) -> Item:
    fonds = creer_fonds(session, FormulaireFonds(cote="T", titre="Tiers"))
    item = creer_item(session, FormulaireItem(cote="T-1", titre="t", fonds_id=fonds.id))
    item.doi_nakala = "10.34847/nkl.tiers1"
    item.nakala_modifiable = False
    session.commit()
    return item


@pytest.mark.parametrize(
    "ecrire",
    [
        lambda db, item: pousser_item(db, _Interdit(), _Interdit(), item),
        lambda db, item: publier_item(db, _Interdit(), _Interdit(), item),
        lambda db, item: pousser_fichiers_item(
            db, _Interdit(), _Interdit(), item, racines={}
        ),
    ],
    ids=["pousser", "publier", "pousser-fichiers"],
)
def test_toute_ecriture_vers_une_donnee_tierce_est_refusee(
    session: Session, item_tiers: Item, ecrire
) -> None:
    with pytest.raises(LectureSeuleNakala, match="lecture seule"):
        ecrire(session, item_tiers)


def _collection(session: Session, item: Item, cote: str, doi: str, **champs):
    col = creer_collection_libre(
        session, FormulaireCollection(cote=cote, titre=cote, fonds_id=item.fonds_id)
    )
    col.doi_nakala = doi
    for cle, val in champs.items():
        setattr(col, cle, val)
    ajouter_item_a_collection(session, item.id, col.id)
    session.commit()
    return col


def test_la_donnee_d_un_autre_deposant_se_range_dans_ses_collections(
    session: Session, item_tiers: Item
) -> None:
    """Ranger ne modifie pas la donnée : seuls comptent les droits sur la
    collection. Une collection d'un autre déposant n'est pas visée."""
    _collection(session, item_tiers, "MA", "10.34847/nkl.ma")
    _collection(session, item_tiers, "SA", "10.34847/nkl.sa", nakala_modifiable=False)
    nakala = FauxNakala()
    nakala.ajouter("10.34847/nkl.ma", [])
    nakala.ajouter("10.34847/nkl.sa", [])
    r = rattacher_item(session, nakala, item_tiers, dry_run=False)
    assert r.manquantes == ["10.34847/nkl.ma"] and r.applique
    assert nakala.ecritures == [
        ("rattacher", "10.34847/nkl.tiers1", ("10.34847/nkl.ma",))
    ]
    assert item_tiers.nakala_en_lecture_seule  # la donnée reste en lecture seule


def test_les_lots_de_collection_ecartent_les_items_tiers_du_push(
    session: Session, item_tiers: Item
) -> None:
    miroir = item_tiers.fonds.collection_miroir
    assert pousser_collection(
        session, _Interdit(), _Interdit(), miroir
    ).lecture_seule == ["T-1"]
    assert publier_collection(
        session, _Interdit(), _Interdit(), miroir
    ).lecture_seule == ["T-1"]


def test_le_depot_de_collection_range_les_items_tiers(
    session: Session, item_tiers: Item
) -> None:
    miroir = item_tiers.fonds.collection_miroir
    depot = deposer_collection(session, FauxNakala(), miroir, racines={}, dry_run=True)
    assert [(r.cote, r.manquantes) for r in depot.rattaches] == [
        ("T-1", [COLLECTION_A_CREER])
    ]


def test_une_collection_d_un_autre_deposant_ne_recoit_ni_depot_ni_push(
    session: Session, item_tiers: Item
) -> None:
    miroir = item_tiers.fonds.collection_miroir
    miroir.doi_nakala = "10.34847/nkl.sienne"
    miroir.nakala_modifiable = False
    session.commit()
    with pytest.raises(LectureSeuleNakala, match="collection"):
        deposer_collection(session, _Interdit(), miroir, racines={}, dry_run=True)
    push = pousser_collection(session, _Interdit(), _Interdit(), miroir)
    assert push.collection_lecture_seule and push.meta_collection is None


def _plan(tmp_path: Path, regler) -> tuple:
    db, nakala = amorcer_fonds_organise(tmp_path)
    engine = creer_engine(db)
    with creer_session_factory(engine)() as s:
        regler(s, nakala)
        s.commit()
        plan = planifier_organisation(
            s, nakala, s.scalar(select(Fonds).where(Fonds.cote == "PR"))
        )
    engine.dispose()
    return plan, nakala


def _rangements(plan) -> list:
    return [(r.cote, [c.cote for c in r.cibles]) for r in plan.rattachements]


def test_la_synchronisation_range_un_item_tiers(tmp_path: Path) -> None:
    def regler(s, nakala):
        s.scalar(select(Item).where(Item.cote == "PR-1")).nakala_modifiable = False

    plan, nakala = _plan(tmp_path, regler)
    assert _rangements(plan) == [("PR-1", ["PF", "PF-T"])]
    assert [(d.item_cote, d.collection_cote) for d in plan.detachements] == [
        ("PR-1", "AX")
    ]
    assert plan.collections_lecture_seule == []
    assert nakala.ecritures == []


def test_la_synchronisation_n_ecrit_pas_dans_la_collection_d_un_autre(
    tmp_path: Path,
) -> None:
    """PF est à un autre déposant d'après la base, AX d'après ses drapeaux lus
    sur Nakala : ni titre, ni rangement, ni retrait ; PF-T reste créable."""

    def regler(s, nakala):
        s.scalar(select(Collection).where(Collection.cote == "PF")).titre = "Autre"
        s.scalar(
            select(Collection).where(Collection.cote == "PF")
        ).nakala_modifiable = False
        c = nakala.collections[AX]
        c["drapeaux"] = {"isOwner": False, "isAdmin": False, "isEditor": False}

    plan, nakala = _plan(tmp_path, regler)
    assert sorted(plan.collections_lecture_seule) == ["AX", "PF"]
    assert _rangements(plan) == [("PR-1", ["PF-T"])]
    assert plan.detachements == [] and plan.titres == []
    assert [c.cote for c in plan.creations] == ["PF-T"]
    assert D1 in nakala.collections[AX]["membres"] and PF in nakala.collections


# ---- publication : propriétaire ou administrateur -----------------------

_EDITEUR = {"isOwner": False, "isAdmin": False, "isEditor": True, "isDepositor": False}
_ADMIN = {"isOwner": False, "isAdmin": True, "isEditor": True, "isDepositor": False}


@pytest.mark.parametrize(
    ("drapeaux", "attendu"),
    [
        ({**_ADMIN, "isOwner": True, "isDepositor": True}, True),
        (_ADMIN, True),
        (_EDITEUR, False),
        ({}, None),
    ],
    ids=["proprietaire", "administrateur", "editeur", "sans-drapeaux"],
)
def test_droit_de_publier(drapeaux: dict, attendu: bool | None) -> None:
    """Sonde du 2026-12-16 : un éditeur modifie mais ne publie pas."""
    assert publiable_depuis_donnee(_donnee("x", **drapeaux)) is attendu


class _Lecture:
    """Client de lecture qui renvoie la donnée avec les drapeaux donnés."""

    def __init__(self, drapeaux: dict) -> None:
        self.drapeaux = drapeaux

    def lire_depot(self, doi):
        return _donnee(doi.rsplit(".", 1)[-1], **self.drapeaux)


@pytest.fixture
def item_partage(session: Session) -> Item:
    """Donnée d'un collègue, partagée en édition : modifiable."""
    fonds = creer_fonds(session, FormulaireFonds(cote="P", titre="Partagé"))
    item = creer_item(session, FormulaireItem(cote="P-1", titre="p", fonds_id=fonds.id))
    item.doi_nakala = "10.34847/nkl.partage1"
    item.nakala_modifiable = True
    session.commit()
    return item


def test_un_editeur_ne_publie_pas_meme_en_apercu(
    session: Session, item_partage: Item
) -> None:
    with pytest.raises(PublicationReservee, match="propriétaire"):
        publier_item(session, _Lecture(_EDITEUR), _Interdit(), item_partage)


def test_un_administrateur_publie(session: Session, item_partage: Item) -> None:
    r = publier_item(session, _Lecture(_ADMIN), _Interdit(), item_partage)
    assert r.dry_run and not r.applique


def test_la_publication_d_une_collection_ecarte_les_items_partages(
    session: Session, item_partage: Item
) -> None:
    miroir = item_partage.fonds.collection_miroir
    rapport = publier_collection(session, _Lecture(_EDITEUR), _Interdit(), miroir)
    assert rapport.non_publiables == ["P-1"]
    assert rapport.publies == [] and rapport.erreurs == []
