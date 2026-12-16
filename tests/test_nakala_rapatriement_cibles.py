"""Rapatriement vers une collection, et de plusieurs collections dans un même
fonds (ORG-1, décisions du 2026-12-15) : chaque collection Nakala est reçue
par une collection ColleC ; les items ont pour cote « préfixe-identifiant ».
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select

from archives_tool.api.services.arbre_collections import titre_nakala_effectif
from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.nakala import (
    CIBLE_CREEE,
    CIBLE_DOI_POSE,
    CIBLE_EXISTANTE,
    CIBLE_MIROIR,
    RapatriementInvalide,
    rapatrier_collection,
    rapatrier_collections,
)
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.models import Base, Collection, Fonds, Item

_NKL = "http://nakala.fr/terms#"
_DCT = "http://purl.org/dc/terms/"
PF = "10.34847/nkl.716dhx95"
SOM_A = "10.34847/nkl.soma0001"
SOM_B = "10.34847/nkl.somb0002"


def _donnee(ident: str) -> dict:
    return {
        "identifier": f"10.34847/nkl.{ident}",
        "status": "published",
        "version": 1,
        "metas": [
            {"propertyUri": f"{_NKL}title", "value": f"Donnée {ident}"},
            {"propertyUri": f"{_NKL}created", "value": "1974"},
        ],
        "files": [],
    }


class _Client:
    """Collections Nakala simulées : DOI → (titre, description, données)."""

    base_url = "https://apitest.nakala.fr"

    def __init__(self, collections: dict[str, tuple[str, str | None, list[str]]]):
        self.collections = collections

    def lire_collection(self, doi: str) -> dict:
        titre, description, _ = self.collections[doi]
        metas = [{"propertyUri": f"{_NKL}title", "value": titre, "lang": "es"}]
        if description:
            metas.append({"propertyUri": f"{_DCT}description", "value": description})
        return {"identifier": doi, "metas": metas}

    def lister_depots_collection(self, doi, *, page=1, taille=50):
        donnees = [_donnee(i) for i in self.collections[doi][2]]
        return {
            "data": donnees if page == 1 else [],
            "currentPage": page,
            "lastPage": 1,
        }


@pytest.fixture
def session(tmp_path: Path):
    engine = creer_engine(tmp_path / "test.db")
    Base.metadata.create_all(engine)
    with creer_session_factory(engine)() as s:
        yield s
    engine.dispose()


def _client_por_favor() -> _Client:
    return _Client({PF: ("Por Favor", "Revue satirique", ["pf001", "pf002"])})


def _presse(session) -> Collection:
    fonds = creer_fonds(
        session, FormulaireFonds(cote="PRESSE", titre="Fonds de presse")
    )
    return creer_collection_libre(
        session,
        FormulaireCollection(cote="PF", titre="Por Favor", fonds_id=fonds.id),
    )


def _item(session, cote: str) -> Item:
    return session.scalar(select(Item).where(Item.cote == cote))


def test_por_favor_dans_le_fonds_de_presse(session) -> None:
    pf = _presse(session)
    rapport = rapatrier_collection(
        session, _client_por_favor(), PF, fonds_cote="PRESSE", collection_cote="PF"
    )
    assert [(c.collection_cote, c.action) for c in rapport.cibles] == [
        ("PF", CIBLE_DOI_POSE)
    ]
    assert rapport.crees == ["PF-pf001", "PF-pf002"]
    session.refresh(pf)
    assert pf.doi_nakala == PF
    assert pf.description == "Revue satirique"
    # Le titre Nakala lu est gardé : un push ne le recalcule pas.
    assert pf.titre_nakala == "Por Favor"
    assert titre_nakala_effectif(pf) == "Por Favor"
    item = _item(session, "PF-pf001")
    assert {c.cote for c in item.collections} == {"PRESSE", "PF"}
    # La miroir du fonds de presse ne reçoit pas le DOI de Por Favor.
    assert pf.fonds.collection_miroir.doi_nakala is None


def test_plusieurs_collections_dans_un_meme_fonds(session) -> None:
    creer_fonds(session, FormulaireFonds(cote="SOM", titre="Armonía Somers"))
    client = _Client(
        {
            SOM_A: ("Manuscrits", None, ["m1", "commun"]),
            SOM_B: ("Correspondance", None, ["c1", "commun"]),
        }
    )
    rapport = rapatrier_collections(session, client, [SOM_A, SOM_B], fonds_cote="SOM")
    assert [(c.collection_cote, c.action) for c in rapport.cibles] == [
        ("soma0001", CIBLE_CREEE),
        ("somb0002", CIBLE_CREEE),
    ]
    # La donnée commune n'est créée qu'une fois, puis rangée dans les deux.
    assert rapport.crees == ["soma0001-m1", "soma0001-commun", "somb0002-c1"]
    assert rapport.cibles[1].deja_existants == ["soma0001-commun"]
    commun = _item(session, "soma0001-commun")
    assert {c.cote for c in commun.collections} == {"SOM", "soma0001", "somb0002"}
    manuscrits = session.scalar(select(Collection).where(Collection.cote == "soma0001"))
    assert (manuscrits.titre, manuscrits.titre_nakala, manuscrits.doi_nakala) == (
        "Manuscrits",
        "Manuscrits",
        SOM_A,
    )


def test_un_prefixe_choisi_vaut_pour_toutes_les_collections(session) -> None:
    creer_fonds(session, FormulaireFonds(cote="SOM", titre="Armonía Somers"))
    client = _Client({SOM_A: ("M", None, ["m1"]), SOM_B: ("C", None, ["c1"])})
    rapport = rapatrier_collections(
        session, client, [SOM_A, SOM_B], fonds_cote="SOM", prefixe="AS"
    )
    assert rapport.crees == ["AS-m1", "AS-c1"]


def test_relancer_retrouve_les_collections_par_leur_doi(session) -> None:
    _presse(session)
    client = _client_por_favor()
    rapatrier_collection(session, client, PF, fonds_cote="PRESSE", collection_cote="PF")
    # Sans fonds ni collection : la collection qui porte le DOI le reçoit.
    rapport = rapatrier_collection(session, client, PF)
    assert rapport.fonds_cote == "PRESSE"
    assert [c.action for c in rapport.cibles] == [CIBLE_EXISTANTE]
    assert rapport.deja_existants == ["PF-pf001", "PF-pf002"]
    assert session.scalar(select(func.count(Item.id))) == 2


def test_nouveau_fonds_depuis_une_collection(session) -> None:
    rapport = rapatrier_collection(session, _client_por_favor(), PF)
    assert rapport.fonds_cree
    assert [(c.collection_cote, c.action) for c in rapport.cibles] == [
        ("716dhx95", CIBLE_MIROIR)
    ]
    fonds = session.scalar(select(Fonds).where(Fonds.cote == "716dhx95"))
    assert fonds.titre == "Por Favor"
    assert fonds.collection_miroir.doi_nakala == PF
    assert _item(session, "716dhx95-pf001") is not None


def test_le_dry_run_ne_cree_rien(session) -> None:
    creer_fonds(session, FormulaireFonds(cote="SOM", titre="Armonía Somers"))
    client = _Client({SOM_A: ("M", None, ["m1"]), SOM_B: ("C", None, ["c1"])})
    rapport = rapatrier_collections(
        session, client, [SOM_A, SOM_B], fonds_cote="SOM", dry_run=True
    )
    assert [c.action for c in rapport.cibles] == [CIBLE_CREEE, CIBLE_CREEE]
    assert rapport.crees == ["soma0001-m1", "somb0002-c1"]
    assert session.scalar(select(func.count(Collection.id))) == 1  # la miroir
    assert session.scalar(select(func.count(Item.id))) == 0


@pytest.mark.parametrize(
    ("kwargs", "champ"),
    [
        ({"dois": [SOM_A, SOM_B]}, "fonds"),
        (
            {"dois": [SOM_A, SOM_B], "fonds_cote": "SOM", "collection_cote": "X"},
            "collection",
        ),
        ({"dois": [SOM_A], "fonds_cote": "SOM", "prefixe": "A B"}, "prefixe"),
    ],
)
def test_cibles_ambigues_refusees(session, kwargs, champ) -> None:
    creer_fonds(session, FormulaireFonds(cote="SOM", titre="Armonía Somers"))
    client = _Client({SOM_A: ("M", None, ["m1"]), SOM_B: ("C", None, ["c1"])})
    dois = kwargs.pop("dois")
    with pytest.raises(RapatriementInvalide) as exc:
        rapatrier_collections(session, client, dois, **kwargs)
    assert champ in exc.value.erreurs
    assert session.scalar(select(func.count(Item.id))) == 0


def test_une_collection_deja_rapatriee_ailleurs_est_refusee(session) -> None:
    _presse(session)
    client = _client_por_favor()
    rapatrier_collection(session, client, PF, fonds_cote="PRESSE", collection_cote="PF")
    creer_fonds(session, FormulaireFonds(cote="AUTRE", titre="Autre"))
    with pytest.raises(RapatriementInvalide, match="déjà rapatriée"):
        rapatrier_collection(session, client, PF, fonds_cote="AUTRE")


def test_une_cible_qui_porte_un_autre_doi_est_refusee(session) -> None:
    pf = _presse(session)
    pf.doi_nakala = "10.34847/nkl.autre"
    session.commit()
    with pytest.raises(RapatriementInvalide, match="nkl.autre"):
        rapatrier_collection(
            session, _client_por_favor(), PF, fonds_cote="PRESSE", collection_cote="PF"
        )


# ---- Fonds d'un autre déposant : un nouveau fonds reçoit ses collections à plat
# (décision du 2026-12-16)


def _client_somers() -> _Client:
    return _Client(
        {
            SOM_A: ("Archivo Somers / Manuscritos", None, ["m1", "commun"]),
            SOM_B: ("Archivo Somers / Correspondencia", None, ["c1", "commun"]),
        }
    )


def test_un_nouveau_fonds_recoit_les_collections_a_plat(session) -> None:
    rapport = rapatrier_collections(
        session,
        _client_somers(),
        [SOM_A, SOM_B],
        nouveau_fonds_cote="SOM",
        nouveau_fonds_titre="Archivo Armonía Somers",
    )
    assert rapport.fonds_cree and rapport.nouveau_fonds
    fonds = session.scalar(select(Fonds).where(Fonds.cote == "SOM"))
    assert fonds.titre == "Archivo Armonía Somers"
    cols = {
        c.cote: c
        for c in session.scalars(
            select(Collection).where(
                Collection.fonds_id == fonds.id, Collection.doi_nakala.is_not(None)
            )
        )
    }
    assert set(cols) == {"soma0001", "somb0002"}
    assert all(c.parent_id is None and not c.est_miroir for c in cols.values())
    assert fonds.collection_miroir.doi_nakala is None  # la miroir ne prend aucun DOI
    # Préfixe par défaut : la cote du nouveau fonds ; la donnée commune une fois.
    cotes = sorted(session.scalars(select(Item.cote)))
    assert cotes == ["SOM-c1", "SOM-commun", "SOM-m1"]
    commun = session.scalar(select(Item).where(Item.cote == "SOM-commun"))
    assert {c.cote for c in commun.collections} >= {"soma0001", "somb0002"}


def test_le_dry_run_d_un_nouveau_fonds_compte_chaque_donnee_une_fois(session) -> None:
    rapport = rapatrier_collections(
        session,
        _client_somers(),
        [SOM_A, SOM_B],
        nouveau_fonds_cote="SOM",
        dry_run=True,
    )
    assert rapport.nouveau_fonds and not rapport.fonds_cree
    assert sorted(rapport.crees) == ["SOM-c1", "SOM-commun", "SOM-m1"]
    assert [c.action for c in rapport.cibles] == [CIBLE_CREEE, CIBLE_CREEE]
    assert session.scalar(select(func.count(Fonds.id))) == 0


def test_une_seule_collection_dans_un_nouveau_fonds_nomme_devient_sa_miroir(
    session,
) -> None:
    rapatrier_collections(session, _client_somers(), [SOM_A], nouveau_fonds_cote="SOM")
    fonds = session.scalar(select(Fonds).where(Fonds.cote == "SOM"))
    assert fonds.collection_miroir.doi_nakala == SOM_A
    assert fonds.titre == "Archivo Somers / Manuscritos"


def test_la_miroir_d_un_nouveau_fonds_nomme_garde_le_titre_nakala(session) -> None:
    """Vérification d'ORG-1 : un fonds nommé autrement que la collection
    Nakala ; sa miroir envoie le titre Nakala lu, pas celui du fonds (sinon
    la synchronisation renommerait la collection sur Nakala)."""
    from archives_tool.api.services.nakala_depot import collection_vers_metas

    rapatrier_collections(
        session,
        _client_somers(),
        [SOM_A],
        nouveau_fonds_cote="SOM",
        nouveau_fonds_titre="Fonds Somers",
    )
    fonds = session.scalar(select(Fonds).where(Fonds.cote == "SOM"))
    miroir = fonds.collection_miroir
    assert miroir.titre == "Fonds Somers"
    assert miroir.titre_nakala == "Archivo Somers / Manuscritos"
    titres = [
        m["value"]
        for m in collection_vers_metas(miroir)
        if m["propertyUri"] == f"{_NKL}title"
    ]
    assert titres == ["Archivo Somers / Manuscritos"]


def test_la_miroir_d_un_fonds_existant_qui_recoit_le_doi_garde_le_titre_nakala(
    session,
) -> None:
    creer_fonds(session, FormulaireFonds(cote="PRESSE", titre="Fonds de presse"))
    rapatrier_collection(
        session, _client_por_favor(), PF, fonds_cote="PRESSE", collection_cote="PRESSE"
    )
    miroir = session.scalar(
        select(Fonds).where(Fonds.cote == "PRESSE")
    ).collection_miroir
    assert miroir.doi_nakala == PF
    assert titre_nakala_effectif(miroir) == "Por Favor"


@pytest.mark.parametrize(
    ("kwargs", "motif"),
    [
        ({"fonds_cote": "SOM", "nouveau_fonds_cote": "NEUF"}, "pas les deux"),
        ({"nouveau_fonds_cote": "SOM"}, "déjà la cote SOM"),
        ({"nouveau_fonds_cote": "A B"}, "lettres, chiffres"),
    ],
)
def test_un_nouveau_fonds_invalide_est_refuse(session, kwargs, motif) -> None:
    creer_fonds(session, FormulaireFonds(cote="SOM", titre="Armonía Somers"))
    with pytest.raises(RapatriementInvalide, match=motif):
        rapatrier_collections(session, _client_somers(), [SOM_A, SOM_B], **kwargs)
    assert session.scalar(select(func.count(Item.id))) == 0


def test_un_nouveau_fonds_ne_reprend_pas_une_collection_deja_rapatriee(session) -> None:
    rapatrier_collections(session, _client_somers(), [SOM_A], nouveau_fonds_cote="SOM")
    with pytest.raises(RapatriementInvalide, match="déjà rapatriée"):
        rapatrier_collections(
            session, _client_somers(), [SOM_A, SOM_B], nouveau_fonds_cote="NEUF"
        )
