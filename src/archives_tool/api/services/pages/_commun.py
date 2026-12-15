"""Briques communes aux pages : répartition des états, résumés de collection
et de fonds, traçabilité, libellés des métadonnées.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.affichage.formatters import temps_relatif
from archives_tool.models import (
    EtatCatalogage,
    Item,
    TypeCollection,
)


# Clés de répartition des états de catalogage utilisées par le composant
# `avancement.html`. L'ordre n'a pas d'importance ici (le template les
# itère lui-même dans son ordre de présentation), mais on garantit que
# toutes les clés sont présentes (à 0) pour éviter les `KeyError`
# côté Jinja.
_ETATS_REPARTITION: tuple[str, ...] = tuple(e.value for e in EtatCatalogage)


def _repartition_vide() -> dict[str, int]:
    return {k: 0 for k in _ETATS_REPARTITION}


@dataclass(frozen=True)
class CollectionResume:
    cote: str
    titre: str
    type_collection: str  # "miroir" ou "libre"
    nb_items: int
    fonds_id: int | None  # None pour transversale
    nb_fichiers: int = 0
    href: str = ""
    repartition_etats: dict[str, int] = field(default_factory=_repartition_vide)
    modifie_par: str | None = None
    modifie_le: datetime | None = None
    phase: str | None = None  # PhaseChantier (libelle court côté Collection)
    # Arbre (ORG-1) : profondeur dans l'arbre affiché, nombre de
    # sous-collections directes, items rattachés directement (None quand la
    # page ne le calcule pas). `nb_items` compte le périmètre, sous-collections
    # comprises.
    profondeur: int = 0
    nb_sous_collections: int = 0
    nb_items_directs: int | None = None

    @property
    def est_miroir(self) -> bool:
        return self.type_collection == TypeCollection.MIROIR.value

    @property
    def est_transversale(self) -> bool:
        return self.fonds_id is None

    # ---- Contrat avec la macro `tableau_collections` ----------------
    # La macro Jinja accède à : cote, titre, phase, sous_collections,
    # nb_items, nb_fichiers, repartition, modifie_par, modifie_depuis,
    # href. Les 4 derniers (sous_collections, repartition, modifie_depuis,
    # plus l'absence de `repartition_etats` dans la macro) sont exposés
    # via les @property ci-dessous pour servir une seule classe sur les
    # deux contextes (vue arborescence dashboard + vue tableau page Fonds).
    # Si la macro change (rename d'attribut), seul un test d'intégration
    # de la route `/fonds/{cote}` le remontera — il en existe un.

    @property
    def repartition(self) -> dict[str, int]:
        return self.repartition_etats

    @property
    def modifie_depuis(self) -> str:
        return temps_relatif(self.modifie_le)

    @property
    def sous_collections(self) -> int:
        return self.nb_sous_collections


@dataclass(frozen=True)
class FondsRepresente:
    cote: str
    titre: str


def _plus_recent(
    le_a: datetime | None,
    par_a: str | None,
    le_b: datetime | None,
    par_b: str | None,
) -> tuple[datetime | None, str | None]:
    """Retourne `(le, par)` du tuple le plus récent — utile pour fusionner
    la modif propre d'une entité avec la modif d'une de ses sous-entités
    (par ex. fonds vs son dernier item modifié) sans perdre `par`.

    Si les deux dates sont None, retourne `(None, None)`. Si une seule
    est définie, retourne le couple correspondant. À égalité parfaite,
    on prend `a` (priorité au caller-supplied first argument).
    """
    if le_a is None and le_b is None:
        return None, None
    if le_b is None:
        return le_a, par_a
    if le_a is None or le_a < le_b:
        return le_b, par_b
    return le_a, par_a


def _agreger_repartition(
    rows: list[tuple[int | None, str, int]],
) -> dict[int | None, dict[str, int]]:
    """Convertit un résultat `(group_key, etat, count)` en dict imbriqué
    `{group_key: {etat: count, …}}` avec toutes les clés `_ETATS_REPARTITION`
    présentes (à 0)."""
    par_groupe: dict[int | None, dict[str, int]] = {}
    for cle, etat, n in rows:
        cible = par_groupe.setdefault(cle, _repartition_vide())
        if etat in cible:
            cible[etat] = n
    return par_groupe


def _tracabilite_fusionnee_avec_dernier_item(
    db: Session,
    *,
    portee_items,
    propre_le: datetime | None,
    propre_par: str | None,
) -> tuple[datetime | None, str | None]:
    """Pour une entité (fonds ou collection), fusionne sa propre
    dernière modif avec celle du plus récent de ses items, en
    propageant `modifie_par`.

    `portee_items` est un filtre SQLAlchemy (par ex.
    `Item.fonds_id == X` ou `Item.id.in_(...)`). 1 query émise.
    """
    derniere = db.execute(
        select(Item.modifie_le, Item.modifie_par)
        .where(portee_items, Item.modifie_le.is_not(None))
        .order_by(Item.modifie_le.desc())
        .limit(1)
    ).first()
    if derniere is None:
        return propre_le, propre_par
    return _plus_recent(propre_le, propre_par, derniere[0], derniere[1])


def _extension(nom_fichier: str) -> str:
    if "." in nom_fichier:
        return nom_fichier.rsplit(".", 1)[1].lower()
    return ""


def _valeur_metadonnee_str(valeur: Any) -> str | None:
    """Rend une valeur de `item.metadonnees` en string pour affichage.

    Trois types non-triviaux à gérer :
    - liste (vocabulaires multi-valeurs) → CSV ;
    - dict (décompositions de cote / typologie produites par
      l'importer dans `metadonnees.hierarchie`, `metadonnees.typologie`)
      → `k: v, k: v` à plat ;
    - vide (`None` ou `""`) → `None` pour que la macro Jinja affiche
      « non renseigné » plutôt qu'une chaîne vide.
    """
    if isinstance(valeur, list):
        return ", ".join(str(v) for v in valeur) or None
    if isinstance(valeur, dict):
        return ", ".join(f"{k}: {v}" for k, v in valeur.items()) or None
    if valeur in (None, ""):
        return None
    return str(valeur)


#: Acronymes à conserver en majuscules dans les libellés synthétisés
#: depuis une slug de `metadonnees.<X>` (Trou #3 V0.9.2-import). Sans
#: cette liste, `_libelle_depuis_cle("doi")` retournerait `"Doi"` —
#: laid pour les utilisateurs habitués au DC.
_ACRONYMES_LIBELLES: frozenset[str] = frozenset(
    {
        "doi",
        "iiif",
        "url",
        "uri",
        "ocr",
        "edtf",
        "coar",
        "issn",
        "isbn",
        "ark",
        "id",
        "pdf",
        "tiff",
        "jpeg",
        "png",
        "svg",
    }
)


def _libelle_depuis_cle(cle: str) -> str:
    """Synthétise un libellé humain depuis une clé `metadonnees.<X>`
    sans `ChampPersonnalise` déclaré (Bug C V0.9.2-import).

    `ancienne_cote` → ``Ancienne cote``. Simple capitalisation du
    premier mot (pas `title()` qui mettrait toutes les capitales).
    Les mots dans :data:`_ACRONYMES_LIBELLES` (`doi`, `iiif`,
    `url`...) restent en MAJUSCULES — `doi_collection` →
    `DOI collection`, `iiif_url` → `IIIF URL`. Une clé vide tombe
    sur elle-même pour éviter une ligne sans libellé."""
    mots = cle.replace("_", " ").split()
    if not mots:
        return cle
    rendu: list[str] = []
    for i, mot in enumerate(mots):
        if mot.lower() in _ACRONYMES_LIBELLES:
            rendu.append(mot.upper())
        elif i == 0:
            rendu.append(mot[:1].upper() + mot[1:])
        else:
            rendu.append(mot)
    return " ".join(rendu)
