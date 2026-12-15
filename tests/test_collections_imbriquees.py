"""Collections imbriquées (REF-4) : `Collection.parent_id` et ses règles.

Règles (docs/developpeurs/structure-projet.md § 3) : parent facultatif, du
même fonds (ou transversal comme l'enfant), sans cycle ; la miroir n'est ni
parent ni enfant ; une collection qui a des enfants ne se supprime pas et
ne change pas de fonds. Seule l'appartenance directe est enregistrée.
"""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from archives_tool.api.services.collections import (
    CollectionInvalide,
    FormulaireCollection,
    OperationCollectionInterdite,
    creer_collection_libre,
    definir_parent,
    formulaire_depuis_collection,
    lire_collection,
    modifier_collection,
    supprimer_collection_libre,
)
from archives_tool.api.services.fonds import (
    FormulaireFonds,
    creer_fonds,
    supprimer_fonds,
)
from archives_tool.models import Collection, Fonds


def _libre(session: Session, cote: str, fonds: Fonds | None) -> Collection:
    return creer_collection_libre(
        session,
        FormulaireCollection(
            cote=cote, titre=f"Collection {cote}", fonds_id=fonds.id if fonds else None
        ),
    )


@pytest.fixture
def presse(session: Session) -> Fonds:
    return creer_fonds(session, FormulaireFonds(cote="PR", titre="Fonds de presse"))


def test_une_collection_se_place_sous_une_autre_du_meme_fonds(
    session: Session, presse: Fonds
) -> None:
    revue = _libre(session, "PF", presse)
    serie = _libre(session, "PF-1974", presse)

    definir_parent(session, serie.id, revue.id, modifie_par="test")

    assert lire_collection(session, serie.id).parent is revue
    assert [c.cote for c in revue.enfants] == ["PF-1974"]
    assert serie.modifie_par == "test"


def test_retirer_le_parent_remet_la_collection_sous_le_fonds(
    session: Session, presse: Fonds
) -> None:
    revue = _libre(session, "PF", presse)
    serie = _libre(session, "PF-1974", presse)
    definir_parent(session, serie.id, revue.id)

    definir_parent(session, serie.id, None)

    assert serie.parent_id is None
    assert revue.enfants == []


def test_le_parent_doit_etre_du_meme_fonds(session: Session, presse: Fonds) -> None:
    autre = creer_fonds(session, FormulaireFonds(cote="AU", titre="Autre"))
    serie = _libre(session, "PF-1974", presse)
    ailleurs = _libre(session, "AU-X", autre)
    transversale = _libre(session, "TR", None)

    for parent in (ailleurs, transversale):
        with pytest.raises(CollectionInvalide) as exc:
            definir_parent(session, serie.id, parent.id)
        assert "même fonds" in exc.value.erreurs["parent_id"]
    assert serie.parent_id is None


def test_les_transversales_s_imbriquent_entre_elles(session: Session) -> None:
    theme = _libre(session, "THEME", None)
    sous_theme = _libre(session, "THEME-A", None)

    definir_parent(session, sous_theme.id, theme.id)

    assert sous_theme.parent is theme


@pytest.mark.parametrize("profondeur", [0, 1, 2])
def test_pas_de_cycle(session: Session, presse: Fonds, profondeur: int) -> None:
    """0 : soi-même ; 1 : son enfant ; 2 : son petit-enfant."""
    chaine = [_libre(session, f"C{i}", presse) for i in range(3)]
    for parent, enfant in zip(chaine, chaine[1:], strict=False):
        definir_parent(session, enfant.id, parent.id)
    racine = chaine[0]

    with pytest.raises(CollectionInvalide) as exc:
        definir_parent(session, racine.id, chaine[profondeur].id)
    assert "cycle" in exc.value.erreurs["parent_id"]
    assert racine.parent_id is None


def test_la_miroir_n_est_ni_parent_ni_enfant(session: Session, presse: Fonds) -> None:
    miroir = presse.collection_miroir
    serie = _libre(session, "PF-1974", presse)

    with pytest.raises(CollectionInvalide):
        definir_parent(session, serie.id, miroir.id)
    with pytest.raises(CollectionInvalide) as exc:
        definir_parent(session, miroir.id, serie.id)
    assert "miroir" in exc.value.erreurs["parent_id"]


def test_une_collection_qui_a_des_enfants_ne_se_supprime_pas(
    session: Session, presse: Fonds
) -> None:
    revue = _libre(session, "PF", presse)
    for cote in ("PF-1974", "PF-1975"):
        definir_parent(session, _libre(session, cote, presse).id, revue.id)

    with pytest.raises(OperationCollectionInterdite) as exc:
        supprimer_collection_libre(session, revue.id)
    assert "PF-1974, PF-1975" in str(exc.value)

    for enfant in list(revue.enfants):
        definir_parent(session, enfant.id, None)
    supprimer_collection_libre(session, revue.id)
    assert session.get(Collection, revue.id) is None


@pytest.mark.parametrize("cote_qui_change", ["PF", "PF-1974"])
def test_une_collection_dans_un_arbre_ne_change_pas_de_fonds(
    session: Session, presse: Fonds, cote_qui_change: str
) -> None:
    """Ni le parent (il a un enfant) ni l'enfant (il a un parent)."""
    autre = creer_fonds(session, FormulaireFonds(cote="AU", titre="Autre"))
    revue = _libre(session, "PF", presse)
    serie = _libre(session, "PF-1974", presse)
    definir_parent(session, serie.id, revue.id)
    cible = revue if cote_qui_change == "PF" else serie

    formulaire = formulaire_depuis_collection(cible)
    formulaire.version = cible.version
    formulaire.fonds_id = autre.id
    with pytest.raises(CollectionInvalide) as exc:
        modifier_collection(session, cible.id, formulaire)
    assert "détacher" in exc.value.erreurs["fonds_id"]


def test_modifier_une_collection_garde_son_parent(
    session: Session, presse: Fonds
) -> None:
    """Le formulaire porte le parent : l'enregistrer tel quel ne l'efface pas."""
    revue = _libre(session, "PF", presse)
    serie = _libre(session, "PF-1974", presse)
    definir_parent(session, serie.id, revue.id)

    formulaire = formulaire_depuis_collection(serie)
    formulaire.version = serie.version
    formulaire.titre = "Année 1974"
    modifier_collection(session, serie.id, formulaire)

    assert serie.parent_id == revue.id


def test_supprimer_le_fonds_garde_l_arbre_en_transversales(
    session: Session, presse: Fonds
) -> None:
    revue = _libre(session, "PF", presse)
    serie = _libre(session, "PF-1974", presse)
    definir_parent(session, serie.id, revue.id)

    supprimer_fonds(session, presse.id)
    session.expire_all()

    assert serie.fonds_id is None and revue.fonds_id is None
    assert serie.parent_id == revue.id


def test_la_base_refuse_de_supprimer_un_parent(session: Session, presse: Fonds) -> None:
    """Filet SQL (ON DELETE RESTRICT) sous la règle du service."""
    revue = _libre(session, "PF", presse)
    definir_parent(session, _libre(session, "PF-1974", presse).id, revue.id)

    with pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM collection WHERE id = :i"), {"i": revue.id})
    session.rollback()


def test_la_base_refuse_qu_une_collection_soit_son_propre_parent(
    session: Session, presse: Fonds
) -> None:
    revue = _libre(session, "PF", presse)

    with pytest.raises(IntegrityError):
        session.execute(
            text("UPDATE collection SET parent_id = id WHERE id = :i"), {"i": revue.id}
        )
    session.rollback()
