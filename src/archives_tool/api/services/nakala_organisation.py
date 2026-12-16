"""Synchronisation de l'organisation d'un fonds avec Nakala (ORG-1).

Le dépôt range chaque nouvel item dans toutes ses collections Nakala, et
rattache les déjà déposés à celles où ils manquent. La synchronisation
traite le reste, une fois l'arbre réorganisé dans ColleC : sous-collections
apparues, titres changés, items déplacés.

`planifier_organisation` compare l'arbre local du fonds (miroir et
collections libres, sans les transversales) aux collections Nakala connues
(celles qui ont un DOI). Il ne fait que lire. Il prévoit :

- **créations** : chaque collection du fonds sans DOI. Toutes sont
  proposées et cochées par défaut ; l'appelant peut en écarter
  (choix du 2026-12-15) ;
- **titres** : titre et description à corriger, par fusion avec les metas
  que ColleC ne gère pas (`fusionner_metas_collection`) ;
- **rattachements** : un item déposé absent d'une collection de son arbre ;
- **détachements** : un item de ColleC présent dans une collection connue
  qui n'est plus dans son arbre. Chacun doit être coché pour être appliqué ;
- **collections vidées** : connues mais plus rien de ColleC n'y est rangé.
  Elles sont signalées et jamais supprimées : `DELETE /collections/{id}`
  détache en silence ce qu'elles contiennent (sonde du 2026-12-15).

Ce qui est inconnu de ColleC n'est jamais touché : les collections Nakala
sans pendant local, et les dépôts d'une collection connue qu'aucun item
local ne porte (`hors_collec`, pour information).

`appliquer_organisation` refait le plan sur l'état du moment (un formulaire
peut dater), puis exécute ce qui est retenu. Les rattachements et les
détachements partent de `collectionsIds`, relu dépôt par dépôt juste avant
l'écriture : Nakala refuse en bloc un rattachement déjà fait ou un
détachement sans objet.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from archives_tool.api.services.arbre_collections import (
    filtre_perimetre,
    ordonner_en_arbre,
    titre_nakala_effectif,
)
from archives_tool.api.services.nakala_depot import (
    ChampPushDiff,
    DepotImpossible,
    collection_vers_metas,
    diff_push,
    fusionner_metas_collection,
)
from archives_tool.external.nakala.droits import modifiable_depuis_donnee
from archives_tool.external.nakala.client import ClientLectureNakala, ErreurNakala
from archives_tool.external.nakala.collection import iterer_donnees_collection
from archives_tool.external.nakala.write_client import (
    NakalaEcritureClient,
    extraire_doi,
)
from archives_tool.models import Collection, Fonds, Item

logger = logging.getLogger(__name__)

#: Taille de page du listing des collections connues (maximum Nakala).
TAILLE_PAGE_LISTING = 100


@dataclass
class CreationPrevue:
    """Une collection du fonds sans DOI, à créer sur Nakala."""

    collection_id: int
    cote: str
    titre_nakala: str
    profondeur: int
    nb_items: int  # items déposés qui y seront rattachés


@dataclass
class TitrePrevu:
    """Titre ou description d'une collection connue à corriger."""

    collection_id: int
    cote: str
    doi: str
    diffs: list[ChampPushDiff]
    metas: list[dict[str, Any]] = field(repr=False)  # corps du PUT, fusionné


@dataclass
class Cible:
    """Une collection où rattacher un item : connue (`doi`) ou à créer."""

    collection_id: int
    cote: str
    doi: str | None


@dataclass
class RattachementPrevu:
    """Un item déposé et les collections de son arbre où il manque."""

    item_id: int
    cote: str
    doi: str
    cibles: list[Cible]


@dataclass
class DetachementPrevu:
    """Un item présent dans une collection connue qui n'est plus dans son
    arbre. N'est appliqué que coché (`cle`)."""

    item_id: int
    item_cote: str
    item_doi: str
    collection_id: int
    collection_cote: str
    collection_doi: str

    @property
    def cle(self) -> str:
        return f"{self.item_id}:{self.collection_id}"


@dataclass
class CollectionVidee:
    """Collection connue où plus aucun item de ColleC n'est rangé."""

    cote: str
    doi: str
    nb_depots_actuels: int


@dataclass
class PlanOrganisation:
    fonds_cote: str
    creations: list[CreationPrevue] = field(default_factory=list)
    titres: list[TitrePrevu] = field(default_factory=list)
    rattachements: list[RattachementPrevu] = field(default_factory=list)
    detachements: list[DetachementPrevu] = field(default_factory=list)
    videes: list[CollectionVidee] = field(default_factory=list)
    # Dépôts d'une collection connue qu'aucun item local ne porte :
    # (cote de la collection, DOI du dépôt). Jamais touchés.
    hors_collec: list[tuple[str, str]] = field(default_factory=list)
    # Collections connues illisibles sur Nakala : (cote, détail).
    erreurs: list[tuple[str, str]] = field(default_factory=list)
    # Collections d'un autre déposant (la clé n'a pas le droit de les
    # modifier) : ni titre corrigé, ni donnée rangée ou retirée (cotes).
    collections_lecture_seule: list[str] = field(default_factory=list)

    @property
    def a_faire(self) -> bool:
        return bool(
            self.creations or self.titres or self.rattachements or self.detachements
        )


@dataclass
class RapportOrganisation:
    """Ce que `appliquer_organisation` a fait (ou ferait, en dry-run)."""

    plan: PlanOrganisation
    dry_run: bool
    creees: list[tuple[str, str]] = field(default_factory=list)  # (cote, doi)
    titres_corriges: list[str] = field(default_factory=list)
    nb_rattachements: int = 0  # couples (item, collection)
    nb_detachements: int = 0
    erreurs: list[tuple[str, str]] = field(default_factory=list)


def _collections_du_fonds(db: Any, fonds: Fonds) -> list[tuple[Collection, int]]:
    """Miroir et collections libres du fonds, en ordre d'arbre."""
    cols = db.scalars(
        select(Collection)
        .where(Collection.fonds_id == fonds.id)
        .order_by(Collection.titre)
    ).all()
    return ordonner_en_arbre(cols)


def _items_deposes_par_collection(
    db: Any, collections: Iterable[Collection]
) -> dict[int, dict[str, Item]]:
    """Pour chaque collection, ses items déposés (périmètre : elle et ses
    sous-collections), indexés par DOI."""
    voulus: dict[int, dict[str, Item]] = {}
    for c in collections:
        items = db.scalars(
            select(Item).where(filtre_perimetre(c.id), Item.doi_nakala.is_not(None))
        ).all()
        voulus[c.id] = {i.doi_nakala: i for i in items}
    return voulus


def _membres_nakala(client: ClientLectureNakala, doi: str) -> set[str]:
    return {
        str(d.get("identifier"))
        for d in iterer_donnees_collection(client, doi, taille=TAILLE_PAGE_LISTING)
        if d.get("identifier")
    }


def _collection_modifiable(brut: dict, collection: Collection) -> bool:
    """Droit de la clé sur la collection : les drapeaux lus sur Nakala, à
    défaut ce que la base en sait (vide = modifiable)."""
    lu = modifiable_depuis_donnee(brut)
    return lu if lu is not None else not collection.nakala_en_lecture_seule


def planifier_organisation(
    db: Any, client: ClientLectureNakala, fonds: Fonds
) -> PlanOrganisation:
    """Ce que la synchronisation ferait pour le fonds ; ne fait que lire.

    Exige une miroir déposée (`DepotImpossible` sinon : c'est d'abord
    « Déposer sur Nakala »)."""
    arbre = _collections_du_fonds(db, fonds)
    miroir = next((c for c, _ in arbre if c.est_miroir), None)
    if miroir is None or not miroir.doi_nakala:
        raise DepotImpossible(
            f"Fonds {fonds.cote!r} : la collection miroir n'est pas déposée "
            "sur Nakala ; la déposer d'abord."
        )
    plan = PlanOrganisation(fonds_cote=fonds.cote)
    voulus = _items_deposes_par_collection(db, (c for c, _ in arbre))
    a_rattacher: dict[int, RattachementPrevu] = {}

    def _rattacher(item: Item, cible: Cible) -> None:
        r = a_rattacher.get(item.id)
        if r is None:
            r = a_rattacher[item.id] = RattachementPrevu(
                item_id=item.id, cote=item.cote, doi=item.doi_nakala, cibles=[]
            )
        r.cibles.append(cible)

    # Membres actuels des collections connues, lus avant toute décision.
    # Ranger une donnée dépend des droits sur la collection, pas sur la
    # donnée (sonde du 2026-12-16) : une collection d'un autre déposant est
    # laissée entière de côté, les données des autres se rangent ailleurs.
    membres: dict[int, set[str]] = {}
    for c, _ in arbre:
        if not c.doi_nakala:
            continue
        try:
            brut = client.lire_collection(c.doi_nakala)
            if not _collection_modifiable(brut, c):
                plan.collections_lecture_seule.append(c.cote)
                continue
            distant = brut.get("metas") or []
            membres[c.id] = _membres_nakala(client, c.doi_nakala)
        except ErreurNakala as exc:
            plan.erreurs.append((c.cote, str(exc)))
            continue
        fusionnees = fusionner_metas_collection(distant, c)
        diffs = diff_push(distant, fusionnees)
        if diffs:
            plan.titres.append(
                TitrePrevu(c.id, c.cote, c.doi_nakala, diffs, fusionnees)
            )

    # Items locaux portant un DOI vu dans une collection connue.
    vus = set().union(*membres.values()) if membres else set()
    locaux = (
        {
            i.doi_nakala: i
            for i in db.scalars(select(Item).where(Item.doi_nakala.in_(vus))).all()
        }
        if vus
        else {}
    )

    for c, profondeur in arbre:
        attendus = voulus[c.id]
        a_ranger = sorted(attendus.values(), key=lambda i: i.cote)
        if not c.doi_nakala:
            plan.creations.append(
                CreationPrevue(
                    c.id, c.cote, titre_nakala_effectif(c), profondeur, len(a_ranger)
                )
            )
            for item in a_ranger:
                _rattacher(item, Cible(c.id, c.cote, None))
            continue
        if c.id not in membres:
            continue  # illisible ou à un autre déposant : déjà noté
        actuels = membres[c.id]
        for item in a_ranger:
            if item.doi_nakala not in actuels:
                _rattacher(item, Cible(c.id, c.cote, c.doi_nakala))
        for doi in sorted(actuels - set(attendus)):
            item = locaux.get(doi)
            if item is None:
                plan.hors_collec.append((c.cote, doi))
                continue
            plan.detachements.append(
                DetachementPrevu(item.id, item.cote, doi, c.id, c.cote, c.doi_nakala)
            )
        if not attendus:
            plan.videes.append(CollectionVidee(c.cote, c.doi_nakala, len(actuels)))

    plan.rattachements = sorted(a_rattacher.values(), key=lambda r: r.cote)
    plan.detachements.sort(key=lambda d: (d.item_cote, d.collection_cote))
    return plan


def appliquer_organisation(
    db: Any,
    client_lecture: ClientLectureNakala,
    client_ecriture: NakalaEcritureClient,
    fonds: Fonds,
    *,
    creer: Iterable[int] | None = None,
    detacher: Iterable[str] = (),
    statut_collection: str = "private",
    dry_run: bool = True,
) -> RapportOrganisation:
    """Refait le plan puis applique ce qui est retenu.

    `creer` : ids des collections à créer parmi celles du plan (`None` =
    toutes, le défaut proposé) ; une collection écartée l'est aussi comme
    cible de rattachement. `detacher` : `cle` des détachements cochés ;
    aucun par défaut. Les titres et les rattachements sont appliqués sans
    sélection. Une erreur Nakala sur un item ou une collection est notée et
    n'arrête pas le reste. Dry-run (défaut) : le plan, sans écrire."""
    plan = planifier_organisation(db, client_lecture, fonds)
    rapport = RapportOrganisation(plan=plan, dry_run=dry_run)
    if dry_run:
        return rapport
    retenues = (
        {c.collection_id for c in plan.creations} if creer is None else set(creer)
    )
    cochees = set(detacher)
    logger.info(
        "organisation START fonds=%s creations=%d titres=%d rattachements=%d "
        "detachements=%d",
        fonds.cote,
        len([c for c in plan.creations if c.collection_id in retenues]),
        len(plan.titres),
        len(plan.rattachements),
        len([d for d in plan.detachements if d.cle in cochees]),
    )
    nouveaux = _creer_collections(
        db, client_ecriture, plan, retenues, rapport, statut_collection
    )
    _corriger_titres(client_ecriture, plan, rapport)
    _rattacher_et_detacher(client_ecriture, plan, nouveaux, cochees, rapport)
    logger.info(
        "organisation END fonds=%s creees=%d titres=%d rattachements=%d "
        "detachements=%d erreurs=%d",
        fonds.cote,
        len(rapport.creees),
        len(rapport.titres_corriges),
        rapport.nb_rattachements,
        rapport.nb_detachements,
        len(rapport.erreurs),
    )
    return rapport


def _creer_collections(
    db: Any,
    client: NakalaEcritureClient,
    plan: PlanOrganisation,
    retenues: set[int],
    rapport: RapportOrganisation,
    statut: str,
) -> dict[int, str]:
    """Crée les collections retenues, pose leur DOI ; renvoie id → DOI."""
    nouveaux: dict[int, str] = {}
    for creation in plan.creations:
        if creation.collection_id not in retenues:
            continue
        collection = db.get(Collection, creation.collection_id)
        try:
            reponse = client.creer_collection(
                metas=collection_vers_metas(collection), status=statut
            )
        except ErreurNakala as exc:
            rapport.erreurs.append((creation.cote, str(exc)))
            continue
        doi = extraire_doi(reponse)
        if not doi:
            rapport.erreurs.append(
                (creation.cote, "Nakala n'a pas renvoyé d'identifiant.")
            )
            continue
        collection.doi_nakala = doi
        collection.nakala_modifiable = True
        db.commit()
        nouveaux[creation.collection_id] = doi
        rapport.creees.append((creation.cote, doi))
        logger.info("organisation collection CREEE cote=%s doi=%s", creation.cote, doi)
    return nouveaux


def _corriger_titres(
    client: NakalaEcritureClient, plan: PlanOrganisation, rapport: RapportOrganisation
) -> None:
    for titre in plan.titres:
        try:
            client.modifier_collection(titre.doi, metas=titre.metas)
        except ErreurNakala as exc:
            rapport.erreurs.append((titre.cote, str(exc)))
            continue
        rapport.titres_corriges.append(titre.cote)


def _rattacher_et_detacher(
    client: NakalaEcritureClient,
    plan: PlanOrganisation,
    nouveaux: dict[int, str],
    cochees: set[str],
    rapport: RapportOrganisation,
) -> None:
    """Un dépôt à la fois : relit ses collections, puis n'envoie que la
    différence (rattacher et détacher sont tout ou rien sur Nakala)."""
    par_item: dict[int, tuple[str, str, list[str], list[str]]] = {}
    for r in plan.rattachements:
        dois = [c.doi or nouveaux.get(c.collection_id) for c in r.cibles]
        par_item[r.item_id] = (r.cote, r.doi, [d for d in dois if d], [])
    for d in plan.detachements:
        if d.cle not in cochees:
            continue
        entree = par_item.setdefault(d.item_id, (d.item_cote, d.item_doi, [], []))
        entree[3].append(d.collection_doi)

    for cote, doi, a_rattacher, a_detacher in par_item.values():
        if not a_rattacher and not a_detacher:
            continue
        try:
            actuelles = set(client.lire_collections_depot(doi))
            ajout = sorted({c for c in a_rattacher if c not in actuelles})
            retrait = sorted({c for c in a_detacher if c in actuelles})
            client.rattacher_aux_collections(doi, ajout)
            rapport.nb_rattachements += len(ajout)
            client.detacher_des_collections(doi, retrait)
            rapport.nb_detachements += len(retrait)
        except ErreurNakala as exc:
            rapport.erreurs.append((cote, str(exc)))
            continue
        if ajout or retrait:
            logger.info(
                "organisation item cote=%s doi=%s rattache=%s detache=%s",
                cote,
                doi,
                ",".join(ajout) or "-",
                ",".join(retrait) or "-",
            )
