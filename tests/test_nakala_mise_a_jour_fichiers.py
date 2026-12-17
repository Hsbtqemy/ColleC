"""Fichiers d'un item mis à jour depuis Nakala (ORG-1, § 6).

Item AS-aaa1 rapatrié avec p1…p4 (sha1 s1…s4). Sur Nakala depuis : p1
renommé « p1-recto.jpg » avec une description, p2 remplacé (même nom,
nouveau contenu), p4 retiré, p5 ajouté, et l'ordre devenu p3, p1, p2, p5.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services.nakala_mise_a_jour import (
    appliquer_mise_a_jour,
    planifier_mise_a_jour,
)
from archives_tool.api.services.nakala_mise_a_jour_fichiers import (
    AJOUTE,
    CONTENU_LOCAL,
    MODIFIE,
    REMPLACE,
    RETIRE,
    appliquer_fichiers,
    comparer_fichiers,
)
from archives_tool.models import Fichier, Item
from test_nakala_mise_a_jour import _Nakala, _donnee, amorcer_fonds_tiers

BASE = "https://apitest.nakala.fr"
DOI = "10.34847/nkl.aaa1"


def _f(nom: str, sha1: str, **autres) -> dict:
    return {"name": nom, "sha1": sha1, "size": 10, "extension": "jpg", **autres}


AVANT = [_f("p1.jpg", "s1"), _f("p2.jpg", "s2"), _f("p3.jpg", "s3"), _f("p4.jpg", "s4")]
APRES = [
    _f("p3.jpg", "s3"),
    _f("p1-recto.jpg", "s1", description="Recto"),
    _f("p2.jpg", "s2b"),
    _f("p5.jpg", "s5"),
]


def _donnee_avec(fichiers: list[dict], titre: str = "Carta 1") -> dict:
    brut = _donnee("aaa1", titre, ("amor", "exilio"))
    brut["files"] = fichiers
    return brut


@pytest.fixture
def item(session: Session) -> Item:
    """AS-aaa1 (lecture seule) avec p1…p4 ; couche ColleC posée sur p2."""
    amorcer_fonds_tiers(session)
    item = session.scalar(select(Item).where(Item.cote == "AS-aaa1"))
    for rang, f in enumerate(AVANT, start=1):
        fichier = Fichier(
            item_id=item.id,
            nom_fichier=f["name"],
            ordre=rang,
            sha1_nakala=f["sha1"],
            iiif_url_nakala=f"{BASE}/iiif/{DOI}/{f['sha1']}/info.json",
        )
        if f["name"] == "p2.jpg":
            fichier.folio = "2r"
            fichier.notes_techniques = "à refaire"
            fichier.apercu_chemin = "apercus/p2.jpg"
            fichier.derive_genere = True
        session.add(fichier)
    session.commit()
    session.refresh(item)
    return item


def _fichiers(item: Item) -> list[Fichier]:
    return sorted(item.fichiers, key=lambda f: f.ordre)


def test_la_comparaison_classe_chaque_fichier(item: Item) -> None:
    comp = comparer_fichiers(item, APRES)
    assert [(c.genre, c.nom, c.champs, c.ancien_nom) for c in comp.changements] == [
        (MODIFIE, "p1-recto.jpg", ["nom", "description"], "p1.jpg"),
        (REMPLACE, "p2.jpg", [], None),
        (AJOUTE, "p5.jpg", [], None),
        (RETIRE, "p4.jpg", [], None),
    ]
    assert comp.ordre_change and comp.a_faire
    assert [c.genre for c in comp.signales] == [RETIRE]


def test_appliquer_suit_nakala_et_garde_la_couche_collec(
    session: Session, item: Item
) -> None:
    appliquer_fichiers(session, item, APRES, base_url=BASE, doi=DOI)
    session.commit()
    session.refresh(item)
    fichiers = _fichiers(item)
    assert [(f.ordre, f.nom_fichier, f.sha1_nakala) for f in fichiers] == [
        (1, "p3.jpg", "s3"),
        (2, "p1-recto.jpg", "s1"),
        (3, "p2.jpg", "s2b"),
        (4, "p5.jpg", "s5"),
        (5, "p4.jpg", "s4"),  # retiré de Nakala : gardé, à la fin
    ]
    p1, p2, p5 = fichiers[1], fichiers[2], fichiers[3]
    assert p1.description_externe == "Recto"
    # Remplacé en place : nouvelle source, couche ColleC gardée, aperçus effacés.
    assert p2.iiif_url_nakala == f"{BASE}/iiif/{DOI}/s2b/info.json"
    assert (p2.folio, p2.notes_techniques) == ("2r", "à refaire")
    assert p2.apercu_chemin is None and p2.derive_genere is False
    assert p5.iiif_url_nakala == f"{BASE}/iiif/{DOI}/s5/info.json"
    # Une nouvelle comparaison n'a plus rien à écrire ; le retiré reste signalé.
    comp = comparer_fichiers(item, APRES)
    assert not comp.a_faire
    assert [(c.genre, c.nom) for c in comp.signales] == [(RETIRE, "p4.jpg")]


def test_un_binaire_local_n_est_que_signale(session: Session, item: Item) -> None:
    p1 = _fichiers(item)[0]
    p1.racine, p1.chemin_relatif = "scans", "p1.jpg"
    session.commit()
    distants = [_f("p1.jpg", "s1b"), *AVANT[1:]]
    comp = comparer_fichiers(item, distants)
    assert [(c.genre, c.nom) for c in comp.changements] == [(CONTENU_LOCAL, "p1.jpg")]
    assert not comp.a_faire
    appliquer_fichiers(session, item, distants, base_url=BASE, doi=DOI)
    session.commit()
    assert _fichiers(item)[0].sha1_nakala == "s1"  # rien de changé


def test_un_fichier_purement_local_n_est_jamais_touche(
    session: Session, item: Item
) -> None:
    session.add(
        Fichier(
            item_id=item.id,
            nom_fichier="local.jpg",
            ordre=5,
            racine="scans",
            chemin_relatif="local.jpg",
        )
    )
    session.commit()
    session.refresh(item)
    comp = comparer_fichiers(item, AVANT)
    assert comp.changements == [] and not comp.ordre_change
    appliquer_fichiers(session, item, APRES, base_url=BASE, doi=DOI)
    session.commit()
    session.refresh(item)
    noms = [f.nom_fichier for f in _fichiers(item)]
    assert noms[-2:] == ["p4.jpg", "local.jpg"]


def test_la_mise_a_jour_porte_les_fichiers_avec_la_case_de_l_item(
    session: Session, item: Item
) -> None:
    """AS-aaa1 n'a changé que par ses fichiers : il apparaît, coché (lecture
    seule), et le retiré est signalé au niveau du plan."""
    fonds = item.fonds
    nakala = _Nakala(
        [_donnee_avec(APRES), _donnee("bbb2", "Carta 2"), _donnee("ddd4", "Carta 4")],
        editables=["bbb2"],
    )
    plan = planifier_mise_a_jour(session, nakala, fonds)
    (a_jour,) = plan.items
    assert a_jour.cote == "AS-aaa1" and a_jour.coche_par_defaut
    assert not a_jour.diffs and not a_jour.metas and a_jour.fichiers.a_faire
    assert [(s.cote, s.changement.genre) for s in plan.fichiers_signales] == [
        ("AS-aaa1", RETIRE)
    ]
    rapport = appliquer_mise_a_jour(session, nakala, fonds, dry_run=False)
    assert rapport.items_ecrits == ["AS-aaa1"]
    session.refresh(item)
    assert [f.nom_fichier for f in _fichiers(item)][:2] == ["p3.jpg", "p1-recto.jpg"]
    plan = planifier_mise_a_jour(session, nakala, fonds)
    assert plan.items == [] and len(plan.fichiers_signales) == 1


def test_case_decochee_rien_n_est_ecrit(session: Session, item: Item) -> None:
    fonds = item.fonds
    nakala = _Nakala([_donnee_avec(APRES)], editables=[])
    appliquer_mise_a_jour(session, nakala, fonds, ecrire=[], dry_run=False)
    session.refresh(item)
    assert [f.sha1_nakala for f in _fichiers(item)] == ["s1", "s2", "s3", "s4"]


# ---------------------------------------------------------------------------
# ORD-1 : ordre des pages tenu dans ColleC
# ---------------------------------------------------------------------------


def test_un_ordre_tenu_dans_collec_n_est_pas_defait(
    session: Session, item: Item
) -> None:
    """Les pages remises en ordre dans ColleC (p4, p3, p2, p1) : la mise à
    jour dit que Nakala diffère, mais garde l'ordre local ; p5, ajouté sur
    Nakala, va en fin."""
    from datetime import datetime

    from archives_tool.api.services.nakala_mise_a_jour_fichiers import (
        _renumeroter,
    )

    _renumeroter(session, _fichiers(item), list(reversed(_fichiers(item))))
    item.ordre_local_le = datetime(2026, 12, 17)
    session.commit()
    session.refresh(item)
    comp = comparer_fichiers(item, AVANT)
    assert comp.ordre_tenu_local and not comp.ordre_change and not comp.a_faire

    distants = [*AVANT, _f("p5.jpg", "s5")]
    assert comparer_fichiers(item, distants).a_faire  # l'ajout, pas l'ordre
    appliquer_fichiers(session, item, distants, base_url=BASE, doi=DOI)
    session.commit()
    session.refresh(item)
    assert [f.nom_fichier for f in _fichiers(item)] == [
        "p4.jpg",
        "p3.jpg",
        "p2.jpg",
        "p1.jpg",
        "p5.jpg",
    ]


def test_sans_marque_l_ordre_suit_nakala(session: Session, item: Item) -> None:
    distants = list(reversed(AVANT))
    comp = comparer_fichiers(item, distants)
    assert comp.ordre_change and not comp.ordre_tenu_local
