"""Couche Nakala d'un item ou d'une collection (ORG-1, structure-projet.md § 6).

Ce que Nakala tient d'une donnée : les champs que le push envoie
(`nakala_depot.item_vers_slugs`) et les clés de `metadonnees` que le
rapatriement remplit (`nakala._metadonnees_nakala`), plus les DOI qui lient
l'item à sa donnée. Sans droit de modifier la donnée
(`Item.nakala_en_lecture_seule`), cette couche ne s'édite pas dans ColleC :
elle ne change que par une mise à jour tirée de Nakala. Le reste (état,
numéro, notes, organisation, transcription saisie dans ColleC, index,
annotations) forme la couche ColleC, toujours modifiable ; la description
d'un fichier est à Nakala.

Une collection a la même règle sur ce que son push envoie : titre Nakala,
description, et le DOI qui la lie à sa collection Nakala
(`Collection.nakala_en_lecture_seule`).
"""

from __future__ import annotations

from typing import Any

#: Colonnes d'item de la couche Nakala (`FormulaireItem` les porte toutes).
CHAMPS_ITEM_NAKALA: frozenset[str] = frozenset(
    {
        "titre",
        "type_coar",
        "date",
        "langue",
        "description",
        "doi_nakala",
        "doi_collection_nakala",
    }
)

#: Colonnes de collection de la couche Nakala (`nakala_depot.collection_vers_metas`).
CHAMPS_COLLECTION_NAKALA: frozenset[str] = frozenset(
    {"titre_nakala", "description", "doi_nakala"}
)

#: Clés de `metadonnees` remplies depuis Nakala ; s'y ajoutent les `dcterms_*`.
CLES_METADONNEES_NAKALA: frozenset[str] = frozenset(
    {"createurs", "auteurs", "sujets", "licence", "langues"}
)


def est_champ_nakala(cle: str) -> bool:
    """La colonne ou clé de `metadonnees` appartient à la couche Nakala."""
    return (
        cle in CHAMPS_ITEM_NAKALA
        or cle in CLES_METADONNEES_NAKALA
        or cle.startswith("dcterms_")
    )


def champs_figes(item: Any, cles_perso: Any = ()) -> frozenset[str]:
    """Champs du formulaire d'item à rendre non éditables : la couche Nakala
    d'un item en lecture seule (colonnes et clés personnalisées), rien sinon."""
    if not item.nakala_en_lecture_seule:
        return frozenset()
    return CHAMPS_ITEM_NAKALA | {c for c in cles_perso if est_champ_nakala(c)}


def garder_couche_nakala(formulaire: Any, item: Any) -> None:
    """Remet dans `formulaire` les valeurs de la couche Nakala de `item` :
    ce qu'un formulaire y change est ignoré (item en lecture seule)."""
    for champ in CHAMPS_ITEM_NAKALA:
        setattr(formulaire, champ, getattr(item, champ) or "")
    actuelles = item.metadonnees or {}
    meta = {k: v for k, v in formulaire.metadonnees.items() if not est_champ_nakala(k)}
    meta.update({k: v for k, v in actuelles.items() if est_champ_nakala(k)})
    formulaire.metadonnees = meta


def champs_figes_collection(collection: Any) -> frozenset[str]:
    """Champs du formulaire de collection à rendre non éditables : la couche
    Nakala d'une collection en lecture seule, rien sinon."""
    if not collection.nakala_en_lecture_seule:
        return frozenset()
    return CHAMPS_COLLECTION_NAKALA


def garder_couche_nakala_collection(formulaire: Any, collection: Any) -> None:
    """Remet dans `formulaire` la couche Nakala de `collection` : ce qu'un
    formulaire y change est ignoré (collection en lecture seule)."""
    for champ in CHAMPS_COLLECTION_NAKALA:
        setattr(formulaire, champ, getattr(collection, champ) or "")
