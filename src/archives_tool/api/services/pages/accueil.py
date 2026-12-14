"""Page d'accueil (tableau de bord) : tous les fonds, les transversales,
l'activité récente.

Les compteurs et listings sont obtenus en agrégats SQL — pas de N+1.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from datetime import datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from archives_tool.affichage.formatters import temps_relatif
from archives_tool.models import (
    Collection,
    EtatCatalogage,
    Fichier,
    Fonds,
    Item,
    ItemCollection,
)
from archives_tool.api.services.pages._commun import (
    CollectionResume,
    FondsRepresente,
    _agreger_repartition,
    _plus_recent,
    _repartition_vide,
)


@dataclass(frozen=True)
class TransversaleResume:
    cote: str
    titre: str
    nb_items: int
    fonds_representes: tuple[FondsRepresente, ...]
    repartition_etats: dict[str, int] = field(default_factory=_repartition_vide)
    modifie_par: str | None = None
    modifie_le: datetime | None = None
    phase: str | None = None


@dataclass(frozen=True)
class FondsArborescence:
    """Vue arborescente d'un fonds pour le dashboard : ses compteurs +
    sa miroir + ses libres rattachées + traçabilité.

    Distinct de `services.fonds.FondsResume` qui sert le listing
    table simple — les deux entités ont des shapes différents. La
    confusion serait subtile, le nom `FondsArborescence` la prévient.
    """

    cote: str
    titre: str
    nb_items: int
    collection_miroir: CollectionResume | None
    collections_libres: tuple[CollectionResume, ...]
    nb_fichiers: int = 0
    repartition_etats: dict[str, int] = field(default_factory=_repartition_vide)
    modifie_par: str | None = None
    modifie_le: datetime | None = None

    # ---- Contrat avec la macro `tableau_collections` ---------------
    # Le dashboard rend chaque fonds comme une rangée du tableau ; les
    # @property ci-dessous projettent les champs internes sur le schéma
    # attendu par la macro (cote, titre, phase, sous_collections,
    # nb_items, nb_fichiers, repartition, modifie_par, modifie_depuis,
    # href). Cohérent avec le contrat déjà exposé par CollectionResume.

    @property
    def href(self) -> str:
        return f"/fonds/{self.cote}"

    @property
    def phase(self) -> str | None:
        # Les fonds ne portent pas de phase (c'est une notion collection).
        return None

    @property
    def sous_collections(self) -> int:
        n = len(self.collections_libres)
        if self.collection_miroir is not None:
            n += 1
        return n

    @property
    def repartition(self) -> dict[str, int]:
        return self.repartition_etats

    @property
    def modifie_depuis(self) -> str:
        return temps_relatif(self.modifie_le)


@dataclass(frozen=True)
class DashboardStats:
    """Compteurs globaux affichés en haut du dashboard."""

    nb_fonds: int
    nb_collections: int  # toutes confondues (miroirs + libres + transversales)
    nb_items: int
    nb_fichiers: int
    nb_items_valides: int

    @property
    def pct_valides(self) -> float:
        return (self.nb_items_valides / self.nb_items * 100) if self.nb_items else 0.0


@dataclass(frozen=True)
class ActiviteRecente:
    """Dernière modification d'une entité, pour le bandeau d'activité."""

    type: Literal["item", "collection", "fonds"]
    cote: str
    titre: str
    fonds_cote: (
        str | None
    )  # cote du fonds parent pour les items et collections rattachées
    modifie_par: str | None
    modifie_le: datetime


@dataclass(frozen=True)
class DashboardResume:
    fonds: tuple[FondsArborescence, ...]
    transversales: tuple[TransversaleResume, ...]
    stats: DashboardStats
    activite_recente: tuple[ActiviteRecente, ...]


def composer_dashboard(db: Session) -> DashboardResume:
    """Charge fonds + collections + transversales + stats globales +
    activité récente en agrégats SQL.

    Coût indépendant du nombre de fonds : ~9-10 queries quel que soit
    le volume (un seul GROUP BY par dimension métier). Les boucles
    Python ne font qu'attacher les agrégats préalablement calculés.
    """
    fonds_rows = list(db.scalars(select(Fonds).order_by(Fonds.cote)).all())
    collection_rows = list(
        db.scalars(select(Collection).order_by(Collection.titre)).all()
    )

    # ---- Répartitions d'états (1 query par dimension) ---------------
    # Les compteurs `nb_items` par fonds / par collection sont dérivés
    # directement des répartitions (somme sur les états), pas
    # re-querysés.
    repartition_par_fonds = _agreger_repartition(
        [
            (fonds_id, etat, n)
            for fonds_id, etat, n in db.execute(
                select(
                    Item.fonds_id, Item.etat_catalogage, func.count(Item.id)
                ).group_by(Item.fonds_id, Item.etat_catalogage)
            ).all()
        ]
    )
    repartition_par_collection = _agreger_repartition(
        [
            (col_id, etat, n)
            for col_id, etat, n in db.execute(
                select(
                    ItemCollection.collection_id,
                    Item.etat_catalogage,
                    func.count(Item.id),
                )
                .join(Item, Item.id == ItemCollection.item_id)
                .group_by(ItemCollection.collection_id, Item.etat_catalogage)
            ).all()
        ]
    )

    nb_items_par_fonds: dict[int, int] = {
        fid: sum(rep.values()) for fid, rep in repartition_par_fonds.items()
    }
    nb_items_par_collection: dict[int, int] = {
        cid: sum(rep.values()) for cid, rep in repartition_par_collection.items()
    }

    # ---- Dernière modification d'un item par fonds : on garde le
    # tuple (modifie_le, modifie_par) du plus récent — pour pouvoir
    # afficher « modifié par Marie · il y a 2h » sur la carte fonds
    # même quand le timestamp le plus récent vient d'un de ses items.
    # 1 query : on récupère tous les couples (fonds_id, le, par)
    # triés par date DESC, et on garde le premier vu par fonds.
    max_modif_item_par_fonds: dict[int, tuple[datetime, str | None]] = {}
    for fid, le, par in db.execute(
        select(Item.fonds_id, Item.modifie_le, Item.modifie_par)
        .where(Item.modifie_le.is_not(None))
        .order_by(Item.modifie_le.desc())
    ).all():
        if fid not in max_modif_item_par_fonds:
            max_modif_item_par_fonds[fid] = (le, par)

    # ---- nb_fichiers par fonds (GROUP BY Fichier ⨝ Item, pas N+1).
    # Item.fonds_id est NOT NULL, donc le total global se dérive de
    # la somme du dict — pas besoin d'une seconde requête COUNT(*).
    nb_fichiers_par_fonds: dict[int, int] = dict(
        db.execute(
            select(Item.fonds_id, func.count(Fichier.id))
            .join(Fichier, Fichier.item_id == Item.id)
            .group_by(Item.fonds_id)
        ).all()
    )
    nb_fichiers: int = sum(nb_fichiers_par_fonds.values())
    # nb_items_valides se dérive de repartition_par_fonds en sommant
    # l'état VALIDE par fonds — pas de requête supplémentaire.
    nb_items_valides = sum(
        rep.get(EtatCatalogage.VALIDE.value, 0)
        for rep in repartition_par_fonds.values()
    )

    nb_items_total = sum(nb_items_par_fonds.values())
    stats = DashboardStats(
        nb_fonds=len(fonds_rows),
        nb_collections=len(collection_rows),
        nb_items=nb_items_total,
        nb_fichiers=nb_fichiers,
        nb_items_valides=nb_items_valides,
    )

    # ---- Index collections par fonds_id pour l'attache rapide.
    collections_par_fonds: dict[int | None, list[Collection]] = {}
    for c in collection_rows:
        collections_par_fonds.setdefault(c.fonds_id, []).append(c)

    def _modifie_de_collection(c: Collection) -> tuple[str | None, datetime | None]:
        """Pour une collection, prend le plus récent de sa propre modif
        et de la dernière modif d'un de ses items."""
        # Dernière modif d'item pour cette collection : on a déjà la
        # répartition par collection mais pas le timestamp. Chercher
        # par requête ciblée serait un N+1 ; on s'appuie ici sur
        # `Collection.modifie_le` seulement (la modif d'un item se
        # reflète sur le fonds, pas sur les collections).
        return c.modifie_par, c.modifie_le

    fonds_resumes: list[FondsArborescence] = []
    for f in fonds_rows:
        cols = collections_par_fonds.get(f.id, [])
        miroir: CollectionResume | None = None
        libres: list[CollectionResume] = []
        for c in cols:
            mod_par, mod_le = _modifie_de_collection(c)
            resume = CollectionResume(
                cote=c.cote,
                titre=c.titre,
                type_collection=c.type_collection,
                nb_items=nb_items_par_collection.get(c.id, 0),
                fonds_id=c.fonds_id,
                repartition_etats=repartition_par_collection.get(
                    c.id, _repartition_vide()
                ),
                modifie_par=mod_par,
                modifie_le=mod_le,
                phase=c.phase,
            )
            if c.est_miroir:
                miroir = resume
            else:
                libres.append(resume)

        # Pour le fonds, on prend le plus récent entre sa propre modif
        # et la modif la plus récente d'un de ses items.
        modif_item = max_modif_item_par_fonds.get(f.id)
        if modif_item is None:
            f_mod_le, f_mod_par = f.modifie_le, f.modifie_par
        else:
            f_mod_le, f_mod_par = _plus_recent(
                f.modifie_le, f.modifie_par, modif_item[0], modif_item[1]
            )

        fonds_resumes.append(
            FondsArborescence(
                cote=f.cote,
                titre=f.titre,
                nb_items=nb_items_par_fonds.get(f.id, 0),
                collection_miroir=miroir,
                collections_libres=tuple(libres),
                nb_fichiers=nb_fichiers_par_fonds.get(f.id, 0),
                repartition_etats=repartition_par_fonds.get(f.id, _repartition_vide()),
                modifie_par=f_mod_par,
                modifie_le=f_mod_le,
            )
        )

    # ---- Transversales (collections sans fonds_id) ------------------
    transversales_rows = [c for c in collection_rows if c.est_transversale]
    fonds_par_transv: dict[int, list[FondsRepresente]] = {}
    if transversales_rows:
        transv_ids = [c.id for c in transversales_rows]
        rows = db.execute(
            select(ItemCollection.collection_id, Fonds.cote, Fonds.titre)
            .join(Item, Item.id == ItemCollection.item_id)
            .join(Fonds, Fonds.id == Item.fonds_id)
            .where(ItemCollection.collection_id.in_(transv_ids))
            .distinct()
        ).all()
        for col_id, cote, titre in rows:
            fonds_par_transv.setdefault(col_id, []).append(
                FondsRepresente(cote=cote, titre=titre)
            )
        for liste in fonds_par_transv.values():
            liste.sort(key=lambda f: f.titre)

    transversales: list[TransversaleResume] = [
        TransversaleResume(
            cote=c.cote,
            titre=c.titre,
            nb_items=nb_items_par_collection.get(c.id, 0),
            fonds_representes=tuple(fonds_par_transv.get(c.id, [])),
            repartition_etats=repartition_par_collection.get(c.id, _repartition_vide()),
            modifie_par=c.modifie_par,
            modifie_le=c.modifie_le,
            phase=c.phase,
        )
        for c in transversales_rows
    ]

    # ---- Activité récente : 10 dernières modifications mélangées ----
    activite = _composer_activite_recente(db, limite=10)

    return DashboardResume(
        fonds=tuple(fonds_resumes),
        transversales=tuple(transversales),
        stats=stats,
        activite_recente=activite,
    )


def _composer_activite_recente(
    db: Session, *, limite: int = 10
) -> tuple[ActiviteRecente, ...]:
    """Mélange items + collections + fonds modifiés, garde les `limite`
    plus récents.

    Implémentation : trois requêtes (une par type) limitées à `limite`
    chacune, puis tri Python. Volumétrie minuscule (3 × `limite` lignes)
    et indépendante du volume total — pas la peine d'un UNION SQL plus
    complexe.
    """
    candidats: list[ActiviteRecente] = []

    # Items : on a besoin de la cote du fonds parent.
    rows_items = db.execute(
        select(Item, Fonds.cote)
        .join(Fonds, Fonds.id == Item.fonds_id)
        .where(Item.modifie_le.is_not(None))
        .order_by(Item.modifie_le.desc())
        .limit(limite)
    ).all()
    for item, fonds_cote in rows_items:
        candidats.append(
            ActiviteRecente(
                type="item",
                cote=item.cote,
                titre=item.titre or "",
                fonds_cote=fonds_cote,
                modifie_par=item.modifie_par,
                modifie_le=item.modifie_le,
            )
        )

    # Collections : la cote du fonds parent peut être null (transversales).
    rows_cols = db.execute(
        select(Collection, Fonds.cote)
        .outerjoin(Fonds, Fonds.id == Collection.fonds_id)
        .where(Collection.modifie_le.is_not(None))
        .order_by(Collection.modifie_le.desc())
        .limit(limite)
    ).all()
    for col, fonds_cote in rows_cols:
        candidats.append(
            ActiviteRecente(
                type="collection",
                cote=col.cote,
                titre=col.titre,
                fonds_cote=fonds_cote,
                modifie_par=col.modifie_par,
                modifie_le=col.modifie_le,
            )
        )

    # Fonds.
    rows_fonds = db.execute(
        select(Fonds)
        .where(Fonds.modifie_le.is_not(None))
        .order_by(Fonds.modifie_le.desc())
        .limit(limite)
    ).all()
    for (fonds,) in rows_fonds:
        candidats.append(
            ActiviteRecente(
                type="fonds",
                cote=fonds.cote,
                titre=fonds.titre,
                fonds_cote=fonds.cote,
                modifie_par=fonds.modifie_par,
                modifie_le=fonds.modifie_le,
            )
        )

    candidats.sort(key=lambda a: a.modifie_le, reverse=True)
    return tuple(candidats[:limite])
