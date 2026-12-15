"""Droits par donnée sur Nakala (ORG-1, décision du 2026-12-15).

Lecture des droits (drapeaux de `GET /datas/{id}`, portée `editable`), pose
de `Item.nakala_modifiable` au rapatriement et au dépôt, et refus de toute
écriture vers une donnée en lecture seule.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from _faux_nakala import amorcer_fonds_organise
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import FormulaireItem, creer_item
from archives_tool.api.services.nakala import rapatrier, rapatrier_collections
from archives_tool.api.services.nakala_depot import (
    LectureSeuleNakala,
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
)
from archives_tool.external.nakala.mapper import mapper_depot
from archives_tool.models import Fonds, Item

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
        lambda db, item: rattacher_item(db, _Interdit(), item),
        lambda db, item: pousser_fichiers_item(
            db, _Interdit(), _Interdit(), item, racines={}
        ),
    ],
    ids=["pousser", "publier", "rattacher", "pousser-fichiers"],
)
def test_toute_ecriture_vers_une_donnee_tierce_est_refusee(
    session: Session, item_tiers: Item, ecrire
) -> None:
    with pytest.raises(LectureSeuleNakala, match="lecture seule"):
        ecrire(session, item_tiers)


def test_les_lots_de_collection_ecartent_les_items_tiers(
    session: Session, item_tiers: Item
) -> None:
    miroir = item_tiers.fonds.collection_miroir
    assert pousser_collection(
        session, _Interdit(), _Interdit(), miroir
    ).lecture_seule == ["T-1"]
    assert publier_collection(
        session, _Interdit(), _Interdit(), miroir
    ).lecture_seule == ["T-1"]
    depot = deposer_collection(session, _Interdit(), miroir, racines={}, dry_run=True)
    assert depot.lecture_seule == ["T-1"] and depot.rattaches == []


def test_la_synchronisation_ne_touche_pas_un_item_tiers(tmp_path: Path) -> None:
    db, nakala = amorcer_fonds_organise(tmp_path)
    engine = creer_engine(db)
    with creer_session_factory(engine)() as s:
        item = s.scalar(select(Item).where(Item.cote == "PR-1"))
        item.nakala_modifiable = False
        s.commit()
        plan = planifier_organisation(
            s, nakala, s.scalar(select(Fonds).where(Fonds.cote == "PR"))
        )
    engine.dispose()
    assert plan.rattachements == [] and plan.detachements == []
    assert plan.lecture_seule == ["PR-1"]
    # Les collections restent créables ; rien n'est écrit au plan.
    assert [c.cote for c in plan.creations] == ["PF-T"]
    assert nakala.ecritures == []
