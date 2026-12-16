"""Mise à jour d'un fonds depuis Nakala, à sens unique (ORG-1, § 6).

Fonds SOM, collection MAN (Manuscritos, à un autre déposant) rapatriée avec
le préfixe AS : AS-aaa1 (lecture seule), AS-bbb2 (modifiable), AS-ddd4. Sur
Nakala depuis : aaa1 change de titre et perd un sujet, bbb2 change de titre,
ccc3 apparaît, ddd4 a disparu, la collection a un nouveau titre, et la clé
a reçu le droit de modifier aaa1.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.items import modifier_item, formulaire_depuis_item
from archives_tool.api.services.nakala import _ranger, rapatrier
from archives_tool.api.services.nakala_mise_a_jour import (
    MiseAJourImpossible,
    appliquer_mise_a_jour,
    planifier_mise_a_jour,
)
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.external.nakala.mapper import mapper_depot
from archives_tool.models import Collection, Fonds, Item, ItemCollection

_NKL = "http://nakala.fr/terms#"
_DCT = "http://purl.org/dc/terms/"
COL = "10.34847/nkl.man"


def _donnee(ident: str, titre: str, sujets: tuple[str, ...] = ()) -> dict:
    metas = [{"propertyUri": f"{_NKL}title", "value": titre, "lang": "es"}]
    metas += [{"propertyUri": f"{_DCT}subject", "value": s} for s in sujets]
    return {
        "identifier": f"10.34847/nkl.{ident}",
        "status": "published",
        "version": 1,
        "metas": metas,
        "files": [],
    }


def _meta_collection(titre: str, drapeaux: bool = False) -> dict:
    return {
        "metas": [{"propertyUri": f"{_NKL}title", "value": titre}],
        "isOwner": drapeaux,
        "isAdmin": drapeaux,
        "isEditor": drapeaux,
        "isDepositor": drapeaux,
    }


class _Nakala:
    base_url = "https://apitest.nakala.fr"

    def __init__(self, donnees, editables, *, titre="Manuscritos", api_key="k"):
        self.donnees = donnees
        self.editables = [f"10.34847/nkl.{e}" for e in editables]
        self.titre = titre
        self.api_key = api_key

    def lire_collection(self, doi):
        return _meta_collection(self.titre)

    def lister_depots_collection(self, doi, *, page=1, taille=25):
        return {
            "data": self.donnees if page == 1 else [],
            "currentPage": page,
            "lastPage": 1,
        }

    def fermer(self):
        pass

    def lister_depots(self, scope, *, page=1, taille=100):
        return {
            "totalRecords": len(self.editables),
            "data": [{"identifier": d} for d in self.editables] if page == 1 else [],
        }


@pytest.fixture
def fonds_tiers(session: Session) -> Fonds:
    return amorcer_fonds_tiers(session)


def amorcer_fonds_tiers(session: Session) -> Fonds:
    """Amorce SOM / MAN / AS-* (aussi pour les tests web et CLI)."""
    fonds = creer_fonds(session, FormulaireFonds(cote="SOM", titre="Somers"))
    man = creer_collection_libre(
        session,
        FormulaireCollection(
            cote="MAN",
            titre="Manuscritos",
            titre_nakala="Manuscritos",
            doi_nakala=COL,
            fonds_id=fonds.id,
        ),
    )
    man.nakala_modifiable = False
    for ident, titre, sujets, modifiable in (
        ("aaa1", "Carta 1", ("amor", "exilio"), False),
        ("bbb2", "Carta 2", (), True),
        ("ddd4", "Carta 4", (), False),
    ):
        brut = _donnee(ident, titre, sujets)
        r = rapatrier(
            session,
            mapper_depot(brut),
            brut,
            fonds_id=fonds.id,
            cote=f"AS-{ident}",
            modifiable=modifiable,
        )
        _ranger(session, r.item_id, man.id, ajoute_par=None)
    session.commit()
    return fonds


def nakala_apres() -> _Nakala:
    return _Nakala(
        [
            _donnee("aaa1", "Carta primera", ("amor",)),
            _donnee("bbb2", "Carta segunda"),
            _donnee("ccc3", "Carta 3"),
        ],
        editables=["aaa1", "bbb2"],
        titre="Manuscritos de Armonía Somers",
    )


#: Couche ColleC posée sur un item avant une mise à jour (tests web et CLI).
COUCHE_COLLEC = {
    "etat_catalogage": "verifie",
    "notes_internes": "à relire",
    "numero": "12",
}


def poser_couche_collec(db: Path, cote: str) -> None:
    """Pose `COUCHE_COLLEC` et une clé de `metadonnees` propre à ColleC."""
    engine = creer_engine(db)
    with creer_session_factory(engine)() as session:
        item = _item(session, cote)
        for champ, valeur in COUCHE_COLLEC.items():
            setattr(item, champ, valeur)
        item.metadonnees = {**(item.metadonnees or {}), "note_collec": "vu"}
        session.commit()
    engine.dispose()


def couche_collec(db: Path, cote: str) -> dict:
    """La couche ColleC de l'item, à comparer à `COUCHE_COLLEC`."""
    engine = creer_engine(db)
    with creer_session_factory(engine)() as session:
        item = _item(session, cote)
        lue = {champ: getattr(item, champ) for champ in COUCHE_COLLEC}
        lue["note_collec"] = (item.metadonnees or {}).get("note_collec")
    engine.dispose()
    return lue


def _item(session: Session, cote: str) -> Item:
    return session.scalar(select(Item).where(Item.cote == cote))


def test_le_plan_montre_tout_ce_qui_a_change_sans_ecrire(
    session: Session, fonds_tiers: Fonds
) -> None:
    plan = planifier_mise_a_jour(session, nakala_apres(), fonds_tiers)

    assert plan.collections == [("MAN", COL)]
    par_cote = {i.cote: i for i in plan.items}
    assert set(par_cote) == {"AS-aaa1", "AS-bbb2"}
    aaa1 = par_cote["AS-aaa1"]
    assert [(d.champ, d.avant, d.apres) for d in aaa1.diffs] == [
        ("titre", "Carta 1", "Carta primera")
    ]
    assert [(d.champ, d.avant, d.apres) for d in aaa1.metas] == [
        ("sujets", "amor | exilio", "amor")
    ]
    # Case cochée pour la lecture seule, décochée pour l'item modifiable.
    assert aaa1.coche_par_defaut and not par_cote["AS-bbb2"].coche_par_defaut
    assert plan.nb_inchanges == 0
    assert [(n.doi, n.cote, n.collection_cote) for n in plan.nouvelles] == [
        ("10.34847/nkl.ccc3", "AS-ccc3", "MAN")
    ]
    assert [(r.cote, r.collection_cote) for r in plan.retirees] == [("AS-ddd4", "MAN")]
    assert [(d.cote, d.avant, d.apres) for d in plan.droits] == [
        ("AS-aaa1", False, True)
    ]
    assert [
        (c.cote, [(d.champ, d.apres) for d in c.diffs])
        for c in plan.collections_tierces
    ] == [("MAN", [("titre_nakala", "Manuscritos de Armonía Somers")])]
    # Rien n'a été écrit.
    assert _item(session, "AS-aaa1").titre == "Carta 1"
    assert _item(session, "AS-ccc3") is None


def test_appliquer_par_defaut_reecrit_la_lecture_seule_et_garde_la_couche_collec(
    session: Session, fonds_tiers: Fonds
) -> None:
    aaa1 = _item(session, "AS-aaa1")
    f = formulaire_depuis_item(aaa1)
    f.notes_internes = "à relire"
    f.etat_catalogage = "verifie"
    f.metadonnees = {**f.metadonnees, "note_collec": "vu"}
    modifier_item(session, aaa1.id, f)

    rapport = appliquer_mise_a_jour(session, nakala_apres(), fonds_tiers, dry_run=False)

    assert rapport.items_ecrits == ["AS-aaa1"]
    aaa1 = _item(session, "AS-aaa1")
    assert aaa1.titre == "Carta primera"
    assert aaa1.metadonnees["sujets"] == ["amor"]
    # Couche ColleC intacte.
    assert aaa1.notes_internes == "à relire"
    assert aaa1.etat_catalogage == "verifie"
    assert aaa1.metadonnees["note_collec"] == "vu"
    # L'item modifiable n'est pas réécrit sans case cochée.
    assert _item(session, "AS-bbb2").titre == "Carta 2"
    # Droits, collection tierce, nouvelle donnée rangée ; la retirée reste.
    assert aaa1.nakala_modifiable is True and rapport.droits_poses == 1
    man = session.scalar(select(Collection).where(Collection.cote == "MAN"))
    assert man.titre_nakala == "Manuscritos de Armonía Somers"
    assert man.titre == "Manuscritos"  # titre local inchangé
    ccc3 = _item(session, "AS-ccc3")
    assert rapport.creees == ["AS-ccc3"] and ccc3.nakala_modifiable is False
    assert session.get(ItemCollection, (ccc3.id, man.id)) is not None
    assert _item(session, "AS-ddd4") is not None


def test_les_cases_choisissent_ce_qui_est_ecrit(
    session: Session, fonds_tiers: Fonds
) -> None:
    rapport = appliquer_mise_a_jour(
        session,
        nakala_apres(),
        fonds_tiers,
        ecrire=["AS-bbb2"],
        creer=[],
        dry_run=False,
    )
    assert rapport.items_ecrits == ["AS-bbb2"] and rapport.creees == []
    assert _item(session, "AS-bbb2").titre == "Carta segunda"
    assert _item(session, "AS-aaa1").titre == "Carta 1"
    assert _item(session, "AS-ccc3") is None


def test_une_relance_n_a_plus_rien_a_faire(
    session: Session, fonds_tiers: Fonds
) -> None:
    appliquer_mise_a_jour(
        session,
        nakala_apres(),
        fonds_tiers,
        ecrire=["AS-aaa1", "AS-bbb2"],
        dry_run=False,
    )
    plan = planifier_mise_a_jour(session, nakala_apres(), fonds_tiers)
    assert plan.items == [] and plan.nouvelles == [] and plan.droits == []
    assert plan.collections_tierces == [] and plan.nb_inchanges == 3
    assert [r.cote for r in plan.retirees] == ["AS-ddd4"]  # toujours signalée


def test_sans_cle_les_droits_ne_bougent_pas(
    session: Session, fonds_tiers: Fonds
) -> None:
    nakala = nakala_apres()
    nakala.api_key = None
    plan = planifier_mise_a_jour(session, nakala, fonds_tiers)
    assert plan.droits == []


def test_sans_cle_une_nouvelle_donnee_arrive_en_lecture_seule(
    session: Session, fonds_tiers: Fonds
) -> None:
    """Vérification d'ORG-1 : sans clé, rien n'est modifiable, comme au
    rapatriement ; la nouvelle donnée n'est pas laissée sans droit connu."""
    nakala = nakala_apres()
    nakala.api_key = None
    plan = planifier_mise_a_jour(session, nakala, fonds_tiers)
    assert [n.cote for n in plan.nouvelles] == ["AS-ccc3"]
    appliquer_mise_a_jour(session, nakala, fonds_tiers, dry_run=False)
    ccc3 = _item(session, "AS-ccc3")
    assert ccc3.nakala_modifiable is False
    assert ccc3.nakala_en_lecture_seule


def test_la_portee_d_une_collection(session: Session, fonds_tiers: Fonds) -> None:
    autre = creer_collection_libre(
        session,
        FormulaireCollection(cote="LOC", titre="Locale", fonds_id=fonds_tiers.id),
    )
    with pytest.raises(MiseAJourImpossible):
        planifier_mise_a_jour(session, nakala_apres(), fonds_tiers, autre)
    man = session.scalar(select(Collection).where(Collection.cote == "MAN"))
    plan = planifier_mise_a_jour(session, nakala_apres(), fonds_tiers, man)
    assert plan.collection_cote == "MAN" and plan.collections == [("MAN", COL)]


def test_une_metadonnee_retiree_sur_nakala_disparait_en_local(
    session: Session, fonds_tiers: Fonds
) -> None:
    """aaa1 perd tous ses sujets sur Nakala : la clé `sujets` ne survit pas."""
    nakala = _Nakala([_donnee("aaa1", "Carta 1")], editables=[])
    plan = planifier_mise_a_jour(session, nakala, fonds_tiers)
    (aaa1,) = plan.items
    assert [(d.champ, d.apres) for d in aaa1.metas] == [("sujets", None)]
    appliquer_mise_a_jour(session, nakala, fonds_tiers, dry_run=False)
    assert "sujets" not in (_item(session, "AS-aaa1").metadonnees or {})


def test_la_mise_a_jour_tire_la_couche_nakala_d_une_collection_tierce(
    session: Session, fonds_tiers: Fonds
) -> None:
    man = session.scalar(select(Collection).where(Collection.cote == "MAN"))
    man.titre = "Manuscrits (titre local)"
    man.description_interne = "Note d'équipe"
    man.description_publique = "Texte du site"
    man.phase = "revision"
    session.commit()

    appliquer_mise_a_jour(session, nakala_apres(), fonds_tiers, dry_run=False)

    session.refresh(man)
    assert man.titre_nakala == "Manuscritos de Armonía Somers"
    assert man.titre == "Manuscrits (titre local)"
    assert man.description_interne == "Note d'équipe"
    assert man.description_publique == "Texte du site"
    assert man.phase == "revision"


def test_la_miroir_d_un_fonds_tiers_tire_aussi_son_titre_nakala(
    session: Session, fonds_tiers: Fonds
) -> None:
    """Le rapatriement garde le titre Nakala de la miroir : la mise à jour le
    suit, le titre local du fonds reste."""
    miroir = fonds_tiers.collection_miroir
    miroir.doi_nakala = "10.34847/nkl.som"
    miroir.titre_nakala = "Archivo Somers"
    miroir.nakala_modifiable = False
    session.commit()

    plan = planifier_mise_a_jour(session, nakala_apres(), fonds_tiers)
    assert ("SOM", [("titre_nakala", "Manuscritos de Armonía Somers")]) in [
        (c.cote, [(d.champ, d.apres) for d in c.diffs])
        for c in plan.collections_tierces
    ]
    appliquer_mise_a_jour(session, nakala_apres(), fonds_tiers, dry_run=False)
    session.refresh(miroir)
    assert miroir.titre_nakala == "Manuscritos de Armonía Somers"
    assert miroir.titre == "Somers"
