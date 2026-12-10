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


def _fonds_avec_editeur(session, cote: str, editeur: str | None) -> None:
    f = creer_fonds(session, FormulaireFonds(cote=cote, titre=cote))
    if editeur is not None:
        f.editeur = editeur
    session.commit()


def test_suggerer_valeurs_distinct_trie_et_ignore_vides(session) -> None:
    _fonds_avec_editeur(session, "A", "Éditions du Square")
    _fonds_avec_editeur(session, "B", "Éditions du Square")  # doublon
    _fonds_avec_editeur(session, "C", "Hara-Kiri SARL")
    _fonds_avec_editeur(session, "D", None)  # éditeur vide → ignoré

    vals = suggerer_valeurs(session, type_entite="fonds", champ="editeur")
    assert vals == ["Hara-Kiri SARL", "Éditions du Square"]  # distinct + trié


def test_suggerer_valeurs_filtre_prefixe(session) -> None:
    _fonds_avec_editeur(session, "A", "Éditions du Square")
    _fonds_avec_editeur(session, "C", "Hara-Kiri SARL")
    vals = suggerer_valeurs(
        session, type_entite="fonds", champ="editeur", prefixe="hara"
    )
    assert vals == ["Hara-Kiri SARL"]  # insensible à la casse


def test_suggerer_valeurs_whitelist(session) -> None:
    """Une colonne hors whitelist (ex. item.titre) renvoie [] — pas
    d'accès arbitraire à une colonne via la query string."""
    _fonds_avec_editeur(session, "A", "Square")
    assert suggerer_valeurs(session, type_entite="item", champ="titre") == []
    assert suggerer_valeurs(session, type_entite="fonds", champ="notes") == []


def test_suggerer_valeurs_collection_generique(session) -> None:
    """Le service est générique : il sait suggérer côté collection aussi."""
    creer_fonds(session, FormulaireFonds(cote="HK", titre="HK"))
    fonds = lire_fonds_par_cote(session, "HK")
    col = creer_collection_libre(
        session, FormulaireCollection(cote="LIB", titre="Lib", fonds_id=fonds.id)
    )
    col.editeur = "Éditeur collection"
    session.commit()
    assert "Éditeur collection" in suggerer_valeurs(
        session, type_entite="collection", champ="editeur"
    )
