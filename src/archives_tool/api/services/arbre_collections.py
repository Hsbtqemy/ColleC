"""Arbre des collections : ancêtres, descendants, périmètre, comptes (ORG-1).

Seule l'appartenance **directe** d'un item est enregistrée
(`item_collection`) ; l'appartenance aux ancêtres se calcule ici
(structure-projet.md § 3). Une collection « contient » donc ses items
directs et ceux de toutes ses sous-collections : c'est son **périmètre**,
celui des pages, des comptes et des exports. Les écritures (ajouter,
retirer) restent directes.

Les requêtes passent par une CTE récursive (SQLAlchemy Core) : une seule
requête quelle que soit la profondeur. `UNION` plutôt que `UNION ALL` :
l'absence de cycle est garantie par le service, mais une base abîmée ne
ferait pas tourner la requête en boucle.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import ColumnElement, Select, case, func, select
from sqlalchemy.orm import Session

from archives_tool.models import (
    Collection,
    Fichier,
    Item,
    ItemCollection,
    TypeCollection,
)

#: Séparateurs du titre Nakala calculé : « Fonds / Série – Sous-série »,
#: la convention observée sur les fonds publics (structure-projet.md § 2).
SEPARATEUR_FONDS = " / "
SEPARATEUR_NIVEAU = " – "


# ---------------------------------------------------------------------------
# Périmètre d'une collection
# ---------------------------------------------------------------------------


def ids_sous_arbre(collection_id: int) -> Select:
    """Sous-requête des ids de la collection et de tous ses descendants."""
    depart = (
        select(Collection.id.label("id"))
        .where(Collection.id == collection_id)
        .cte("sous_arbre", recursive=True)
    )
    suite = select(Collection.id).join(depart, Collection.parent_id == depart.c.id)
    return select(depart.union(suite).c.id)


def items_du_perimetre(collection_id: int) -> Select:
    """Sous-requête des ids des items de la collection, sous-collections
    comprises. Sans doublon à l'usage (`IN`), même si un item est rattaché
    directement à une collection et à l'une de ses sous-collections."""
    return select(ItemCollection.item_id).where(
        ItemCollection.collection_id.in_(ids_sous_arbre(collection_id))
    )


def filtre_perimetre(collection_id: int) -> ColumnElement[bool]:
    """Condition sur `Item` : l'item est dans le périmètre de la collection."""
    return Item.id.in_(items_du_perimetre(collection_id))


def collections_et_ancetres_de_item(db: Session, item_id: int) -> list[Collection]:
    """Les collections d'un item, directes et calculées : ses collections
    directes et tous leurs ancêtres (une requête, CTE récursive montante)."""
    depart = (
        select(ItemCollection.collection_id.label("id"))
        .where(ItemCollection.item_id == item_id)
        .cte("montee", recursive=True)
    )
    suite = (
        select(Collection.parent_id)
        .join(depart, Collection.id == depart.c.id)
        .where(Collection.parent_id.is_not(None))
    )
    ids = select(depart.union(suite).c.id)
    return list(
        db.scalars(
            select(Collection).where(Collection.id.in_(ids)).order_by(Collection.id)
        ).all()
    )


# ---------------------------------------------------------------------------
# Ancêtres et descendants
# ---------------------------------------------------------------------------


def ancetres(db: Session, collection: Collection) -> list[Collection]:
    """Les ancêtres de la collection, de la racine au parent direct."""
    chaine: list[Collection] = []
    vus: set[int] = {collection.id}
    parent_id = collection.parent_id
    while parent_id is not None and parent_id not in vus:
        parent = db.get(Collection, parent_id)
        if parent is None:
            break
        chaine.append(parent)
        vus.add(parent.id)
        parent_id = parent.parent_id
    chaine.reverse()
    return chaine


def descendants(db: Session, collection_id: int) -> list[Collection]:
    """Tous les descendants de la collection (elle exclue), en ordre d'arbre."""
    lignes = db.scalars(
        select(Collection)
        .where(
            Collection.id.in_(ids_sous_arbre(collection_id)),
            Collection.id != collection_id,
        )
        .order_by(Collection.titre)
    ).all()
    return [c for c, _ in ordonner_en_arbre(lignes)]


# ---------------------------------------------------------------------------
# Mise en arbre
# ---------------------------------------------------------------------------


def ordonner_en_arbre(
    collections: Sequence[Collection],
) -> list[tuple[Collection, int]]:
    """Ordonne des collections en parcours d'arbre, avec leur profondeur.

    Les sœurs gardent l'ordre reçu (le plus souvent le titre). La miroir
    passe en tête. Une collection dont le parent n'est pas dans la liste
    est une racine (profondeur 0) : les descendants d'une collection,
    sans elle, commencent donc au niveau 0."""
    presents = {c.id for c in collections}
    enfants: dict[int | None, list[Collection]] = {}
    for c in collections:
        cle = c.parent_id if c.parent_id in presents else None
        enfants.setdefault(cle, []).append(c)
    racines = sorted(
        enfants.get(None, []),
        key=lambda c: c.type_collection != TypeCollection.MIROIR.value,
    )

    resultat: list[tuple[Collection, int]] = []
    vus: set[int] = set()

    def _parcourir(noeud: Collection, profondeur: int) -> None:
        if noeud.id in vus:
            return
        vus.add(noeud.id)
        resultat.append((noeud, profondeur))
        for enfant in enfants.get(noeud.id, []):
            _parcourir(enfant, profondeur + 1)

    for racine in racines:
        _parcourir(racine, 0)
    return resultat


def parents_possibles(
    db: Session, *, fonds_id: int | None, collection: Collection | None = None
) -> list[tuple[Collection, int]]:
    """Collections qui peuvent servir de parent, en ordre d'arbre : les
    libres du même fonds (ou les transversales pour une transversale),
    sauf la collection elle-même et ses descendants (pas de cycle)."""
    stmt = select(Collection).where(
        Collection.type_collection == TypeCollection.LIBRE.value,
        Collection.fonds_id.is_(None)
        if fonds_id is None
        else Collection.fonds_id == fonds_id,
    )
    if collection is not None and collection.id is not None:
        stmt = stmt.where(Collection.id.not_in(ids_sous_arbre(collection.id)))
    return ordonner_en_arbre(db.scalars(stmt.order_by(Collection.titre)).all())


# ---------------------------------------------------------------------------
# Comptes directs et totaux
# ---------------------------------------------------------------------------


def _fermeture(collection_ids: Iterable[int] | None):
    """CTE (ancetre, descendant) : chaque collection avec elle-même et
    chacun de ses descendants. `None` : toutes les collections."""
    depart = select(
        Collection.id.label("ancetre"),
        Collection.id.label("descendant"),
    )
    if collection_ids is not None:
        depart = depart.where(Collection.id.in_(list(collection_ids)))
    depart = depart.cte("fermeture", recursive=True)
    suite = select(depart.c.ancetre, Collection.id).join(
        Collection, Collection.parent_id == depart.c.descendant
    )
    return depart.union(suite)


def repartition_et_directs(
    db: Session, collection_ids: Iterable[int] | None
) -> tuple[dict[int, dict[str, int]], dict[int, int]]:
    """Par collection, en une requête : la répartition par état des items
    distincts du périmètre, et le nombre d'items rattachés directement.
    Un item n'ayant qu'un état, la somme de la répartition donne le nombre
    total d'items distincts. `None` : toutes les collections."""
    ids = None if collection_ids is None else list(collection_ids)
    if ids == []:
        return {}, {}
    f = _fermeture(ids)
    direct = case((f.c.ancetre == f.c.descendant, Item.id))
    repartition: dict[int, dict[str, int]] = {}
    directs: dict[int, int] = {}
    for ancetre, etat, n, n_directs in db.execute(
        select(
            f.c.ancetre,
            Item.etat_catalogage,
            func.count(func.distinct(Item.id)),
            func.count(func.distinct(direct)),
        )
        .select_from(f)
        .join(ItemCollection, ItemCollection.collection_id == f.c.descendant)
        .join(Item, Item.id == ItemCollection.item_id)
        .group_by(f.c.ancetre, Item.etat_catalogage)
    ).all():
        repartition.setdefault(ancetre, {})[etat] = n
        directs[ancetre] = directs.get(ancetre, 0) + n_directs
    return repartition, directs


def repartition_totale(
    db: Session, collection_ids: Iterable[int] | None
) -> dict[int, dict[str, int]]:
    """Par collection : items distincts du périmètre, par état."""
    return repartition_et_directs(db, collection_ids)[0]


def nb_fichiers_total(db: Session, collection_ids: Iterable[int]) -> dict[int, int]:
    """Par collection : nombre de fichiers distincts des items du
    périmètre. Une requête."""
    ids = list(collection_ids)
    if not ids:
        return {}
    f = _fermeture(ids)
    return {
        ancetre: n
        for ancetre, n in db.execute(
            select(f.c.ancetre, func.count(func.distinct(Fichier.id)))
            .select_from(f)
            .join(ItemCollection, ItemCollection.collection_id == f.c.descendant)
            .join(Fichier, Fichier.item_id == ItemCollection.item_id)
            .group_by(f.c.ancetre)
        ).all()
    }


def nb_items_directs(db: Session, collection_ids: Iterable[int]) -> dict[int, int]:
    """Par collection : nombre d'items rattachés directement. Une requête."""
    ids = list(collection_ids)
    if not ids:
        return {}
    return dict(
        db.execute(
            select(ItemCollection.collection_id, func.count(ItemCollection.item_id))
            .where(ItemCollection.collection_id.in_(ids))
            .group_by(ItemCollection.collection_id)
        ).all()
    )


@dataclass(frozen=True)
class Comptes:
    """Comptes d'une collection : directs et totaux (périmètre)."""

    items_directs: int
    items_total: int
    fichiers_total: int
    sous_collections: int


def comptes(db: Session, collection: Collection) -> Comptes:
    """Comptes d'une seule collection (quatre requêtes)."""
    rep = repartition_totale(db, [collection.id]).get(collection.id, {})
    return Comptes(
        items_directs=nb_items_directs(db, [collection.id]).get(collection.id, 0),
        items_total=sum(rep.values()),
        fichiers_total=nb_fichiers_total(db, [collection.id]).get(collection.id, 0),
        sous_collections=db.scalar(
            select(func.count(Collection.id)).where(
                Collection.parent_id == collection.id
            )
        )
        or 0,
    )


# ---------------------------------------------------------------------------
# Titre Nakala
# ---------------------------------------------------------------------------


def titre_nakala_calcule(
    collection: Collection, chaine_ancetres: Sequence[Collection]
) -> str:
    """« Fonds / Série – Sous-série » depuis l'arbre. La miroir garde son
    titre (c'est la collection Nakala du fonds) ; une transversale n'a pas
    de préfixe de fonds."""
    if collection.type_collection == TypeCollection.MIROIR.value:
        return collection.titre
    niveaux = SEPARATEUR_NIVEAU.join(
        c.titre for c in [*chaine_ancetres, collection] if c.titre
    )
    if collection.fonds is None:
        return niveaux
    return f"{collection.fonds.titre}{SEPARATEUR_FONDS}{niveaux}"


def _ancetres_par_relation(collection: Collection) -> list[Collection]:
    """Ancêtres par la relation `parent` (sans requête explicite : pour
    les appelants qui n'ont que l'objet, comme le dépôt Nakala)."""
    chaine: list[Collection] = []
    vus: set[int] = {collection.id}
    parent = collection.parent
    while parent is not None and parent.id not in vus:
        chaine.append(parent)
        vus.add(parent.id)
        parent = parent.parent
    chaine.reverse()
    return chaine


def titre_nakala_effectif(collection: Collection) -> str:
    """Le titre envoyé à Nakala : `titre_nakala` s'il est rempli, sinon le
    titre calculé depuis l'arbre."""
    if collection.titre_nakala and collection.titre_nakala.strip():
        return collection.titre_nakala.strip()
    return titre_nakala_calcule(collection, _ancetres_par_relation(collection))


# ---------------------------------------------------------------------------
# Choix du parent dans les formulaires
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OptionParent:
    """Une collection proposée comme parent. `prefixe_nakala` : le début du
    titre Nakala calculé d'un enfant, à compléter par son titre."""

    id: int
    cote: str
    titre: str
    profondeur: int
    prefixe_nakala: str


def prefixe_nakala_racine(titre_fonds: str | None) -> str:
    """Début du titre Nakala calculé d'une collection sans parent."""
    return f"{titre_fonds}{SEPARATEUR_FONDS}" if titre_fonds else ""


def options_parent(
    db: Session,
    *,
    fonds_id: int | None,
    titre_fonds: str | None,
    collection: Collection | None = None,
) -> list[OptionParent]:
    """Les parents possibles, en ordre d'arbre, chacun avec le préfixe du
    titre Nakala qu'aurait un enfant placé sous lui."""
    options: list[OptionParent] = []
    chaines: dict[int, str] = {}
    for col, profondeur in parents_possibles(
        db, fonds_id=fonds_id, collection=collection
    ):
        parent_chaine = chaines.get(col.parent_id) if col.parent_id else None
        if parent_chaine is None and col.parent_id is not None:
            parent_chaine = SEPARATEUR_NIVEAU.join(c.titre for c in ancetres(db, col))
        chaine = (
            f"{parent_chaine}{SEPARATEUR_NIVEAU}{col.titre}"
            if parent_chaine
            else col.titre
        )
        chaines[col.id] = chaine
        options.append(
            OptionParent(
                id=col.id,
                cote=col.cote,
                titre=col.titre,
                profondeur=profondeur,
                prefixe_nakala=(
                    f"{prefixe_nakala_racine(titre_fonds)}{chaine}{SEPARATEUR_NIVEAU}"
                ),
            )
        )
    return options
