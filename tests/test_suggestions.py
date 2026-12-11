"""Tests du reliquat Lot 3 UI⁺ — autocomplete des valeurs existantes.

- Service `suggerer_valeurs` : distinct, tri, préfixe, exclusion des
  vides, whitelist des colonnes.
- Câblage : l'éditeur en ligne les rend dans un <datalist> (testé dans
  `test_inline_edit.py`, plus de route JSON depuis REF-3).
"""

from __future__ import annotations


from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
)
from archives_tool.api.services.fonds import (
    FormulaireFonds,
    creer_fonds,
    lire_fonds_par_cote,
)
from archives_tool.api.services.suggestions import suggerer_valeurs


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


def _fonds_avec_responsable(session, cote: str, responsable: str | None) -> None:
    f = creer_fonds(session, FormulaireFonds(cote=cote, titre=cote))
    if responsable is not None:
        f.responsable_archives = responsable
    session.commit()


def test_suggerer_valeurs_distinct_trie_et_ignore_vides(session) -> None:
    _fonds_avec_responsable(session, "A", "Éditions du Square")
    _fonds_avec_responsable(session, "B", "Éditions du Square")  # doublon
    _fonds_avec_responsable(session, "C", "Hara-Kiri SARL")
    _fonds_avec_responsable(session, "D", None)  # vide → ignoré

    vals = suggerer_valeurs(session, type_entite="fonds", champ="responsable_archives")
    assert vals == ["Hara-Kiri SARL", "Éditions du Square"]  # distinct + trié


def test_suggerer_valeurs_filtre_prefixe(session) -> None:
    _fonds_avec_responsable(session, "A", "Éditions du Square")
    _fonds_avec_responsable(session, "C", "Hara-Kiri SARL")
    vals = suggerer_valeurs(
        session, type_entite="fonds", champ="responsable_archives", prefixe="hara"
    )
    assert vals == ["Hara-Kiri SARL"]  # insensible à la casse


def test_suggerer_valeurs_whitelist(session) -> None:
    """Une colonne hors whitelist (ex. item.titre) renvoie [] — pas
    d'accès arbitraire à une colonne via la query string."""
    _fonds_avec_responsable(session, "A", "Square")
    assert suggerer_valeurs(session, type_entite="item", champ="titre") == []
    assert suggerer_valeurs(session, type_entite="fonds", champ="notes") == []


def test_plus_de_suggestion_de_periodique(session) -> None:
    """REF-4 : éditeur, lieu et périodicité ont quitté le fonds et la
    collection (structure-projet.md § 3) ; ils ne se suggèrent plus."""
    creer_fonds(session, FormulaireFonds(cote="HK", titre="HK"))
    fonds = lire_fonds_par_cote(session, "HK")
    creer_collection_libre(
        session, FormulaireCollection(cote="LIB", titre="Lib", fonds_id=fonds.id)
    )
    for type_entite in ("fonds", "collection"):
        for champ in ("editeur", "lieu_edition", "periodicite"):
            assert suggerer_valeurs(session, type_entite=type_entite, champ=champ) == []
