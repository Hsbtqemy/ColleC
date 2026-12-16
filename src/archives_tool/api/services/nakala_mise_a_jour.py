"""Mise à jour d'un fonds depuis Nakala, à sens unique (ORG-1, structure-projet § 6).

Tire de Nakala, pour un fonds entier ou une collection (et ses
sous-collections), tout ce qui y a changé depuis le rapatriement, et le
montre en aperçu avant d'écrire :

- les items dont la couche Nakala diffère (champs documentaires et clés de
  `metadonnees` venues de Nakala, clé par clé). Chacun a sa case : cochée
  pour un item en lecture seule (Nakala fait foi), décochée pour un item
  modifiable (la version locale peut être plus récente, à pousser plutôt) ;
- les droits de la clé, relus (portée `editable`) : appliqués d'office ;
- titre Nakala et description des collections d'un autre déposant, miroir
  comprise (celles de la clé se poussent, `nakala_organisation`) : appliqués
  d'office ; ils ne s'éditent pas dans ColleC (`couche_nakala`) ;
- les données apparues dans une collection : proposées, cochées, avec leur
  future cote (même préfixe que leurs voisines) ;
- les données retirées d'une collection : signalées, jamais supprimées.

Les fichiers de chaque item suivent sa case (ajoutés, remplacés en place,
modifiés, ordre ; retirés et binaires locaux différents signalés) :
`nakala_mise_a_jour_fichiers`. Ne touche jamais la couche ColleC (état,
numéro, notes, rangement local, transcription saisie dans ColleC, index,
annotations ; folio, type de page et notes d'un fichier). La description
d'un fichier, elle, vient de Nakala et suit la mise à jour. Décisions du
2026-12-16.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services.arbre_collections import descendants
from archives_tool.api.services.couche_nakala import est_champ_nakala
from archives_tool.api.services.items import (
    ItemInvalide,
    formulaire_depuis_item,
    modifier_item,
)
from archives_tool.api.services.nakala_mise_a_jour_fichiers import (
    ChangementFichier,
    ComparaisonFichiers,
    appliquer_fichiers,
    comparer_fichiers,
)
from archives_tool.api.services.nakala import (
    _CHAMPS_DOCUMENTAIRES,
    ChampDiff,
    RapatriementInvalide,
    _cote_depuis_doi,
    _depot_vers_formulaire,
    _ranger,
    cote_item_rapatrie,
    description_collection_nakala,
    mettre_en_cache_depot,
    rapatrier,
    titre_collection_nakala,
)
from archives_tool.external.nakala.client import (
    ClientLectureNakala,
    ErreurNakala,
    normaliser_identifiant_nakala,
)
from archives_tool.external.nakala.collection import iterer_donnees_collection
from archives_tool.external.nakala.droits import (
    dois_modifiables,
    modifiable_depuis_donnee,
)
from archives_tool.external.nakala.mapper import DepotNakala, mapper_depot
from archives_tool.models import Collection, Fonds, Item, ItemCollection

logger = logging.getLogger(__name__)


@dataclass
class ItemAMettreAJour:
    """Un item dont la couche Nakala diffère de sa donnée."""

    item_id: int
    cote: str
    doi: str
    lecture_seule: bool
    diffs: list[ChampDiff] = field(default_factory=list)  # champs documentaires
    metas: list[ChampDiff] = field(default_factory=list)  # clés de metadonnees
    fichiers: ComparaisonFichiers = field(default_factory=ComparaisonFichiers)

    @property
    def a_faire(self) -> bool:
        return bool(self.diffs or self.metas or self.fichiers.a_faire)

    @property
    def cle(self) -> str:
        return self.cote

    @property
    def coche_par_defaut(self) -> bool:
        return self.lecture_seule


@dataclass
class NouvelleDonnee:
    doi: str
    titre: str | None
    collection_id: int
    collection_cote: str
    cote: str  # cote proposée : préfixe des voisines + identifiant

    @property
    def cle(self) -> str:
        return self.doi


@dataclass
class DonneeRetiree:
    """Item rangé dans une collection dont la donnée n'est plus sur Nakala."""

    cote: str
    doi: str
    collection_cote: str


@dataclass
class FichierSignale:
    """Fichier retiré de Nakala, ou dont le binaire local diffère de celui
    de Nakala : montré, rien n'est écrit."""

    cote: str  # de l'item
    changement: ChangementFichier


@dataclass
class DroitChange:
    item_id: int
    cote: str
    avant: bool | None
    apres: bool


@dataclass
class CollectionTierceAMettreAJour:
    collection_id: int
    cote: str
    doi: str
    diffs: list[ChampDiff] = field(default_factory=list)  # titre_nakala, description


@dataclass
class PlanMiseAJour:
    fonds_cote: str
    collection_cote: str | None  # None : tout le fonds
    collections: list[tuple[str, str]] = field(default_factory=list)  # (cote, doi)
    items: list[ItemAMettreAJour] = field(default_factory=list)
    nb_inchanges: int = 0
    nouvelles: list[NouvelleDonnee] = field(default_factory=list)
    retirees: list[DonneeRetiree] = field(default_factory=list)
    fichiers_signales: list[FichierSignale] = field(default_factory=list)
    droits: list[DroitChange] = field(default_factory=list)
    collections_tierces: list[CollectionTierceAMettreAJour] = field(
        default_factory=list
    )
    erreurs: list[tuple[str, str]] = field(default_factory=list)
    # Interne : ce qu'il faut pour appliquer sans relire Nakala.
    _depots: dict[str, tuple[DepotNakala, dict]] = field(
        default_factory=dict, repr=False
    )
    _metas_collections: dict[int, dict] = field(default_factory=dict, repr=False)
    _droits_nouvelles: dict[str, bool] = field(default_factory=dict, repr=False)

    @property
    def a_faire(self) -> bool:
        return bool(
            self.items or self.nouvelles or self.droits or self.collections_tierces
        )


@dataclass
class RapportMiseAJour:
    plan: PlanMiseAJour
    dry_run: bool
    items_ecrits: list[str] = field(default_factory=list)
    creees: list[str] = field(default_factory=list)
    droits_poses: int = 0
    collections_ecrites: list[str] = field(default_factory=list)
    erreurs: list[tuple[str, str]] = field(default_factory=list)


class MiseAJourImpossible(Exception):
    """Rien à mettre à jour : aucune collection liée à Nakala."""


# ---- lecture -------------------------------------------------------------


def collections_liees(
    db: Session, fonds: Fonds, collection: Collection | None = None
) -> list[Collection]:
    """Collections à relire : celles du fonds qui portent un DOI Nakala, ou
    la collection donnée et ses sous-collections qui en portent un."""
    if collection is None:
        cols = db.scalars(
            select(Collection)
            .where(Collection.fonds_id == fonds.id, Collection.doi_nakala.is_not(None))
            .order_by(Collection.cote)
        ).all()
    else:
        cols = [collection, *descendants(db, collection.id)]
    return [c for c in cols if c.doi_nakala]


def _texte(valeur: Any) -> str | None:
    """Valeur de `metadonnees` lisible dans un aperçu."""
    if valeur in (None, "", [], {}):
        return None
    if isinstance(valeur, list):
        return " | ".join(t for t in (_texte(v) for v in valeur) if t)
    if isinstance(valeur, dict):
        nom = ", ".join(
            str(valeur[k]) for k in ("surname", "givenname") if valeur.get(k)
        )
        return nom or ", ".join(f"{k}={v}" for k, v in sorted(valeur.items()) if v)
    return str(valeur)


def _diffs_metas(avant: dict, apres: dict) -> list[ChampDiff]:
    cles = sorted(k for k in set(avant) | set(apres) if est_champ_nakala(k))
    return [
        ChampDiff(champ=k, avant=_texte(avant.get(k)), apres=_texte(apres.get(k)))
        for k in cles
        if avant.get(k) != apres.get(k)
    ]


def _comparer(item: Item, depot: DepotNakala, brut: dict) -> ItemAMettreAJour:
    base = formulaire_depuis_item(item)
    cible = _depot_vers_formulaire(
        depot, fonds_id=item.fonds_id, cote=item.cote, base=base
    )
    return ItemAMettreAJour(
        item_id=item.id,
        cote=item.cote,
        doi=item.doi_nakala or depot.identifiant,
        lecture_seule=item.nakala_en_lecture_seule,
        diffs=[
            ChampDiff(c, getattr(base, c) or None, getattr(cible, c) or None)
            for c in _CHAMPS_DOCUMENTAIRES
            if (getattr(base, c) or None) != (getattr(cible, c) or None)
        ],
        metas=_diffs_metas(base.metadonnees or {}, cible.metadonnees or {}),
        fichiers=comparer_fichiers(item, brut.get("files") or []),
    )


def _membres_locaux(db: Session, collection: Collection) -> list[Item]:
    """Items liés à Nakala rangés directement dans la collection (tout le
    fonds pour la miroir)."""
    if collection.est_miroir:
        return list(
            db.scalars(
                select(Item).where(
                    Item.fonds_id == collection.fonds_id,
                    Item.doi_nakala.is_not(None),
                )
            ).all()
        )
    return list(
        db.scalars(
            select(Item)
            .join(ItemCollection, ItemCollection.item_id == Item.id)
            .where(
                ItemCollection.collection_id == collection.id,
                Item.doi_nakala.is_not(None),
            )
        ).all()
    )


def _prefixe(db: Session, collection: Collection) -> str:
    """Préfixe des cotes de la collection : le plus fréquent parmi ses items
    rapatriés (« préfixe-identifiant »), sinon sa cote."""
    prefixes: Counter[str] = Counter()
    for item in _membres_locaux(db, collection):
        ident = _cote_depuis_doi(item.doi_nakala or "")
        if ident and item.cote.endswith(f"-{ident}"):
            prefixes[item.cote[: -len(ident) - 1]] += 1
    return prefixes.most_common(1)[0][0] if prefixes else collection.cote


def planifier_mise_a_jour(
    db: Session,
    client: ClientLectureNakala,
    fonds: Fonds,
    collection: Collection | None = None,
) -> PlanMiseAJour:
    """Ce que la mise à jour ferait ; ne fait que lire."""
    cols = collections_liees(db, fonds, collection)
    if not cols:
        raise MiseAJourImpossible(
            f"Aucune collection de {collection.cote if collection else fonds.cote} "
            "n'est liée à Nakala : rien à mettre à jour."
        )
    plan = PlanMiseAJour(
        fonds_cote=fonds.cote, collection_cote=collection.cote if collection else None
    )
    par_doi = {
        normaliser_identifiant_nakala(i.doi_nakala or ""): i
        for i in db.scalars(select(Item).where(Item.doi_nakala.is_not(None))).all()
    }
    vus: set[str] = set()
    for col in cols:
        plan.collections.append((col.cote, col.doi_nakala or ""))
        try:
            _lire_collection(db, client, col, plan, par_doi, vus)
        except ErreurNakala as exc:
            plan.erreurs.append((col.cote, str(exc)))
    _relire_droits(client, plan, par_doi)
    plan.items.sort(key=lambda i: i.cote)
    return plan


def _lire_collection(
    db: Session,
    client: ClientLectureNakala,
    col: Collection,
    plan: PlanMiseAJour,
    par_doi: dict[str, Item],
    vus: set[str],
) -> None:
    meta = client.lire_collection(col.doi_nakala)
    plan._metas_collections[col.id] = meta
    if col.nakala_en_lecture_seule or modifiable_depuis_donnee(meta) is False:
        _comparer_collection_tierce(col, meta, plan)
    presents: set[str] = set()
    prefixe: str | None = None
    for brut in iterer_donnees_collection(client, col.doi_nakala):
        depot = mapper_depot(brut)
        doi = normaliser_identifiant_nakala(depot.identifiant)
        presents.add(doi)
        item = par_doi.get(doi)
        if item is None:
            if doi in vus:
                continue  # déjà proposée avec une collection précédente
            vus.add(doi)
            prefixe = prefixe or _prefixe(db, col)
            plan.nouvelles.append(
                NouvelleDonnee(
                    doi=depot.identifiant,
                    titre=depot.titre,
                    collection_id=col.id,
                    collection_cote=col.cote,
                    cote=cote_item_rapatrie(prefixe, depot.identifiant)
                    or depot.identifiant,
                )
            )
            plan._depots[doi] = (depot, brut)
            continue
        if doi in vus:
            continue
        vus.add(doi)
        plan._depots[doi] = (depot, brut)
        comparaison = _comparer(item, depot, brut)
        plan.fichiers_signales += [
            FichierSignale(item.cote, c) for c in comparaison.fichiers.signales
        ]
        if comparaison.a_faire:
            plan.items.append(comparaison)
        else:
            plan.nb_inchanges += 1
    for item in _membres_locaux(db, col):
        if normaliser_identifiant_nakala(item.doi_nakala or "") not in presents:
            plan.retirees.append(
                DonneeRetiree(item.cote, item.doi_nakala or "", col.cote)
            )


def _comparer_collection_tierce(
    col: Collection, meta: dict, plan: PlanMiseAJour
) -> None:
    lus = {
        "titre_nakala": titre_collection_nakala(meta),
        "description": description_collection_nakala(meta),
    }
    diffs = [
        ChampDiff(champ, getattr(col, champ) or None, valeur)
        for champ, valeur in lus.items()
        if valeur and (getattr(col, champ) or None) != valeur
    ]
    if diffs:
        plan.collections_tierces.append(
            CollectionTierceAMettreAJour(col.id, col.cote, col.doi_nakala or "", diffs)
        )


def _nouvelles_en_lecture_seule(plan: PlanMiseAJour) -> None:
    for nouvelle in plan.nouvelles:
        plan._droits_nouvelles[normaliser_identifiant_nakala(nouvelle.doi)] = False


def _relire_droits(
    client: ClientLectureNakala, plan: PlanMiseAJour, par_doi: dict[str, Item]
) -> None:
    """Droits de la clé relus sur la portée `editable`. Sans clé, ou si la
    portée est illisible, on ne sait rien : les droits connus restent tels
    quels, et une nouvelle donnée arrive en lecture seule, comme au
    rapatriement (vérification d'ORG-1, 2026-12-16)."""
    if not getattr(client, "api_key", None):
        _nouvelles_en_lecture_seule(plan)
        return
    try:
        modifiables = dois_modifiables(client)
    except ErreurNakala as exc:
        plan.erreurs.append(("droits", str(exc)))
        _nouvelles_en_lecture_seule(plan)
        return
    for doi in plan._depots:
        item = par_doi.get(doi)
        if item is None:
            continue
        apres = doi in modifiables
        if item.nakala_modifiable is not apres:
            plan.droits.append(
                DroitChange(item.id, item.cote, item.nakala_modifiable, apres)
            )
    plan.droits.sort(key=lambda d: d.cote)
    for nouvelle in plan.nouvelles:
        doi = normaliser_identifiant_nakala(nouvelle.doi)
        plan._droits_nouvelles[doi] = doi in modifiables


# ---- application ---------------------------------------------------------


def appliquer_mise_a_jour(
    db: Session,
    client: ClientLectureNakala,
    fonds: Fonds,
    collection: Collection | None = None,
    *,
    ecrire: Iterable[str] | None = None,
    creer: Iterable[str] | None = None,
    modifie_par: str | None = None,
    dry_run: bool = True,
) -> RapportMiseAJour:
    """Refait le plan puis applique ce qui est retenu.

    `ecrire` : cotes des items à réécrire (`None` = les cases cochées par
    défaut, c.-à-d. les items en lecture seule). `creer` : DOI des nouvelles
    données à rapatrier (`None` = toutes). Droits et collections d'un autre
    déposant sont appliqués d'office. Une erreur sur un item est notée et
    n'arrête pas le reste. Dry-run (défaut) : le plan, sans écrire."""
    plan = planifier_mise_a_jour(db, client, fonds, collection)
    rapport = RapportMiseAJour(plan=plan, dry_run=dry_run)
    if dry_run:
        return rapport
    retenus = (
        {i.cle for i in plan.items if i.coche_par_defaut}
        if ecrire is None
        else set(ecrire)
    )
    a_creer = {n.cle for n in plan.nouvelles} if creer is None else set(creer)
    _ecrire_items(db, client, plan, retenus, rapport, modifie_par)
    _poser_droits(db, plan, rapport)
    _ecrire_collections(db, plan, rapport)
    _creer_nouvelles(db, client, fonds, plan, a_creer, rapport, modifie_par)
    logger.info(
        "mise a jour fonds=%s collection=%s items=%d creees=%d droits=%d "
        "collections=%d erreurs=%d",
        fonds.cote,
        plan.collection_cote or "—",
        len(rapport.items_ecrits),
        len(rapport.creees),
        rapport.droits_poses,
        len(rapport.collections_ecrites),
        len(rapport.erreurs),
    )
    return rapport


def _ecrire_items(
    db: Session,
    client: ClientLectureNakala,
    plan: PlanMiseAJour,
    retenus: set[str],
    rapport: RapportMiseAJour,
    modifie_par: str | None,
) -> None:
    for a_jour in plan.items:
        if a_jour.cle not in retenus:
            continue
        item = db.get(Item, a_jour.item_id)
        depot, brut = plan._depots[normaliser_identifiant_nakala(a_jour.doi)]
        cible = _depot_vers_formulaire(
            depot,
            fonds_id=item.fonds_id,
            cote=item.cote,
            base=formulaire_depuis_item(item),
        )
        try:
            if a_jour.diffs or a_jour.metas:
                modifier_item(
                    db, item.id, cible, modifie_par=modifie_par, depuis_nakala=True
                )
            if a_jour.fichiers.a_faire:
                appliquer_fichiers(
                    db,
                    item,
                    brut.get("files") or [],
                    base_url=client.base_url,
                    doi=(brut.get("identifier") or a_jour.doi).strip(),
                    ajoute_par=modifie_par,
                )
                db.commit()
        except ItemInvalide as exc:
            db.rollback()
            detail = getattr(exc, "erreurs", None) or str(exc)
            rapport.erreurs.append((a_jour.cote, str(detail)))
            continue
        mettre_en_cache_depot(db, depot, brut, cree_par=modifie_par)
        rapport.items_ecrits.append(a_jour.cote)


def _poser_droits(db: Session, plan: PlanMiseAJour, rapport: RapportMiseAJour) -> None:
    for droit in plan.droits:
        db.get(Item, droit.item_id).nakala_modifiable = droit.apres
        rapport.droits_poses += 1
    if plan.droits:
        db.commit()


def _ecrire_collections(
    db: Session, plan: PlanMiseAJour, rapport: RapportMiseAJour
) -> None:
    for a_jour in plan.collections_tierces:
        col = db.get(Collection, a_jour.collection_id)
        for diff in a_jour.diffs:
            setattr(col, diff.champ, diff.apres)
        rapport.collections_ecrites.append(a_jour.cote)
    if plan.collections_tierces:
        db.commit()


def _creer_nouvelles(
    db: Session,
    client: ClientLectureNakala,
    fonds: Fonds,
    plan: PlanMiseAJour,
    a_creer: set[str],
    rapport: RapportMiseAJour,
    modifie_par: str | None,
) -> None:
    for nouvelle in plan.nouvelles:
        if nouvelle.cle not in a_creer:
            continue
        doi = normaliser_identifiant_nakala(nouvelle.doi)
        depot, brut = plan._depots[doi]
        col = db.get(Collection, nouvelle.collection_id)
        try:
            r = rapatrier(
                db,
                depot,
                brut,
                fonds_id=fonds.id,
                cote=nouvelle.cote,
                cree_par=modifie_par,
                doi_collection=col.doi_nakala,
                base_url=client.base_url,
                modifiable=plan._droits_nouvelles.get(doi),
            )
        except (RapatriementInvalide, ItemInvalide) as exc:
            db.rollback()
            detail = getattr(exc, "erreurs", None) or str(exc)
            rapport.erreurs.append((nouvelle.cote, str(detail)))
            continue
        if r.item_id is not None:
            _ranger(db, r.item_id, col.id, ajoute_par=modifie_par)
        rapport.creees.append(r.cote)
