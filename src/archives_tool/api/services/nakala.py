"""Service de cache + réconciliation Nakala (P1b).

Met en cache un dépôt Nakala (lu via `external/nakala`) dans les tables
externes (`SourceExterne` / `RessourceExterne`) et le réconcilie avec un
Item ColleC de même DOI (`Item.doi_nakala`) via `LienExterneItem`.

Ne **crée pas** d'item (c'est le rôle de `rapatrier`, P1c) : ici on ne
fait que cacher et lier ce qui existe déjà côté ColleC.

Le mapping dépôt→structure neutre est fait en amont par
`external.nakala.mapper.mapper_depot` ; ce service consomme un
:class:`DepotNakala` + le JSON brut.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services._erreurs import PATTERN_COTE, FormulaireInvalide
from archives_tool.api.services.collections import (
    FormulaireCollection,
    creer_collection_libre,
)
from archives_tool.api.services.couche_nakala import est_champ_nakala
from archives_tool.api.services.fonds import (
    FormulaireFonds,
    creer_fonds,
    lire_fonds_par_cote,
)
from archives_tool.api.services.items import (
    FormulaireItem,
    ItemInvalide,
    creer_item,
    formulaire_depuis_item,
    modifier_item,
)
from archives_tool.external.nakala.client import (
    ClientLectureNakala,
    normaliser_identifiant_nakala,
)
from archives_tool.external.nakala.collection import iterer_donnees_collection
from archives_tool.external.nakala.droits import (
    dois_modifiables,
    modifiable_depuis_donnee,
)
from archives_tool.external.nakala.mapper import DepotNakala, mapper_depot
from archives_tool.files.nakala import construire_source_fichier_nakala
from archives_tool.models import (
    Collection,
    Fichier,
    Fonds,
    Item,
    ItemCollection,
    LienExterneItem,
    RessourceExterne,
    SourceExterne,
    TypeCollection,
)


class RapatriementInvalide(FormulaireInvalide):
    """Données insuffisantes pour rapatrier (cote indérivable, etc.)."""


class RafraichissementImpossible(Exception):
    """Aucun item ColleC n'est lié au DOI demandé (rapatrier d'abord)."""


#: Code stable de la `SourceExterne` Nakala (unique en base).
SOURCE_NAKALA_CODE = "nakala"

#: `type_relation` du lien item ↔ ressource Nakala.
TYPE_RELATION_DEPOT = "depot_nakala"

_URL_BASE_DEFAUT = "https://api.nakala.fr"


def source_nakala(db: Session, *, url_base: str = _URL_BASE_DEFAUT) -> SourceExterne:
    """Récupère (ou crée) la `SourceExterne` « nakala ». Idempotent.

    `url_base` ne sert qu'à la création initiale (informative) ; un appel
    ultérieur retourne la source existante sans la modifier.
    """
    source = db.scalar(
        select(SourceExterne).where(SourceExterne.code == SOURCE_NAKALA_CODE)
    )
    if source is None:
        source = SourceExterne(
            code=SOURCE_NAKALA_CODE,
            libelle="Nakala (Huma-Num)",
            type_api="nakala",
            url_base=url_base,
        )
        db.add(source)
        db.flush()
    return source


def upsert_ressource(
    db: Session,
    source: SourceExterne,
    depot: DepotNakala,
    brut: dict,
) -> RessourceExterne:
    """Insère ou met à jour la `RessourceExterne` du dépôt (clé : source +
    DOI). `recupere_le` est bumpé à chaque pull ; `metadonnees_brutes`
    stocke le JSON Nakala tel quel (forensique + base d'un futur diff)."""
    ressource = db.scalar(
        select(RessourceExterne).where(
            RessourceExterne.source_id == source.id,
            RessourceExterne.identifiant_externe == depot.identifiant,
        )
    )
    if ressource is None:
        ressource = RessourceExterne(
            source_id=source.id, identifiant_externe=depot.identifiant
        )
        db.add(ressource)
    ressource.type = depot.type_coar
    ressource.titre = depot.titre
    ressource.auteurs = depot.createurs or None
    ressource.date = depot.date
    ressource.metadonnees_brutes = brut
    ressource.statut = "actif"
    ressource.recupere_le = datetime.now()
    db.flush()
    return ressource


def reconcilier_item(
    db: Session, ressource: RessourceExterne, *, cree_par: str | None = None
) -> Item | None:
    """Lie la ressource à un Item ColleC de même DOI, si présent.

    Idempotent (le lien unique (item, ressource, type) n'est créé qu'une
    fois). Ne crée pas d'item : retourne `None` si aucun Item ne porte ce
    `doi_nakala` (le rapatriement éventuel relève de P1c).
    """
    item = db.scalar(
        select(Item).where(Item.doi_nakala == ressource.identifiant_externe)
    )
    if item is None:
        return None
    lien = db.scalar(
        select(LienExterneItem).where(
            LienExterneItem.item_id == item.id,
            LienExterneItem.ressource_externe_id == ressource.id,
            LienExterneItem.type_relation == TYPE_RELATION_DEPOT,
        )
    )
    if lien is None:
        db.add(
            LienExterneItem(
                item_id=item.id,
                ressource_externe_id=ressource.id,
                type_relation=TYPE_RELATION_DEPOT,
                cree_par=cree_par,
            )
        )
        db.flush()
    return item


def mettre_en_cache_depot(
    db: Session,
    depot: DepotNakala,
    brut: dict,
    *,
    url_base: str = _URL_BASE_DEFAUT,
    cree_par: str | None = None,
) -> tuple[RessourceExterne, Item | None]:
    """Orchestration P1b : source + upsert ressource + réconciliation,
    en une transaction (commit unique). Retourne la ressource cachée et
    l'Item lié (ou `None` si aucun Item ne porte ce DOI)."""
    source = source_nakala(db, url_base=url_base)
    ressource = upsert_ressource(db, source, depot, brut)
    item = reconcilier_item(db, ressource, cree_par=cree_par)
    db.commit()
    return ressource, item


# ---------------------------------------------------------------------------
# P1c — rapatrier (créer un item depuis un dépôt) / rafraîchir (re-pull)
# ---------------------------------------------------------------------------

#: Champs documentaires d'un item alimentés par Nakala (overwrite à
#: `rafraichir`). Les champs ColleC-only (cote, etat_catalogage,
#: notes_internes, numero*, fonds_id) sont préservés.
_CHAMPS_DOCUMENTAIRES: tuple[str, ...] = (
    "titre",
    "date",
    "type_coar",
    "langue",
    "description",
)


def _cote_depuis_doi(doi: str) -> str | None:
    """Dérive une cote ColleC depuis un DOI Nakala.

    `10.34847/nkl.abcdef12` → `abcdef12` ; versionné `...abcdef12.v2` →
    `abcdef12` (suffixe de version retiré). Garde uniquement
    `[A-Za-z0-9_-]` (conforme à `PATTERN_COTE`). Retourne `None` si rien
    d'exploitable (l'appelant devra fournir une cote explicite).
    """
    s = (doi or "").strip()
    if "nkl." in s:
        s = s.split("nkl.", 1)[1]
    else:
        s = s.rsplit("/", 1)[-1]
    s = s.split(".")[0]  # retire un éventuel suffixe de version .vN
    s = "".join(c for c in s if c.isalnum() or c in "_-")
    return s or None


def _metadonnees_nakala(depot: DepotNakala) -> dict[str, Any]:
    """Clés `metadonnees` alimentées par un dépôt Nakala.

    `createurs` / `sujets` / `licence` sont nommés comme les attend
    l'export (`exporters/nakala.py`, `mapping_dc`) ; `langues` n'est posé
    que s'il y en a plusieurs (la 1re va dans `Item.langue`). Le reste
    (`dcterms_*`) vient du catch-all du mapper.
    """
    m: dict[str, Any] = dict(depot.metadonnees)
    if depot.createurs:
        m["createurs"] = depot.createurs
    if depot.sujets:
        m["sujets"] = depot.sujets
    if depot.licence:
        m["licence"] = depot.licence
    if len(depot.langues) > 1:
        m["langues"] = depot.langues
    return m


def _depot_vers_formulaire(
    depot: DepotNakala,
    *,
    fonds_id: int,
    cote: str,
    base: FormulaireItem | None = None,
    doi_collection: str | None = None,
) -> FormulaireItem:
    """Construit un `FormulaireItem` depuis un dépôt.

    `base` (rafraîchir) : formulaire de l'item existant — on n'écrase que
    les champs documentaires + les clés `metadonnees` issues de Nakala,
    en préservant le reste (cote, état, notes, numéro, version). Les clés
    de la couche Nakala absentes du dépôt sont retirées (un sujet supprimé
    sur Nakala ne survit pas en local). `None` (rapatrier) : création neuve
    (état brouillon par défaut).

    `doi_collection` (pull collection) : rattachement Nakala partagé, posé
    uniquement à la création (jamais en rafraîchir, pour ne pas écraser un
    choix local).
    """
    langue = depot.langues[0] if depot.langues else ""
    metadonnees = (
        {k: v for k, v in base.metadonnees.items() if not est_champ_nakala(k)}
        if base
        else {}
    )
    metadonnees.update(_metadonnees_nakala(depot))

    if base is not None:
        form = base.model_copy(deep=True)
        form.titre = depot.titre or ""
        form.date = depot.date or ""
        form.type_coar = depot.type_coar or ""
        form.langue = langue
        form.description = depot.description or ""
        form.doi_nakala = depot.identifiant
        form.metadonnees = metadonnees
        return form

    return FormulaireItem(
        cote=cote,
        titre=depot.titre or "",
        fonds_id=fonds_id,
        date=depot.date or "",
        type_coar=depot.type_coar or "",
        langue=langue,
        description=depot.description or "",
        doi_nakala=depot.identifiant,
        doi_collection_nakala=doi_collection or "",
        metadonnees=metadonnees,
    )


def materialiser_fichiers_nakala(
    db: Session,
    item: Item,
    brut: dict,
    *,
    base_url: str,
    ajoute_par: str | None = None,
) -> int:
    """Crée les `Fichier` ColleC d'un item depuis les fichiers d'un dépôt.

    Lit directement `brut["files"]` (clés réelles de l'API : `name`,
    `sha1`, `size`, `extension`, `mime_type`, `puid`, `embargoed`) plutôt
    que la projection `DepotNakala.fichiers` (lossy). Chaque fichier reçoit
    une `iiif_url_nakala` construite via `construire_source_fichier_nakala`
    (info.json pour les images, data URL sinon) — seule source disponible
    pour un fichier Nakala-only, et suffisante pour le CHECK.

    Le `sha1` Nakala est rangé dans `Fichier.sha1_nakala` (colonne dédiée
    posée par P3+a, cf. `nakala-depot-future.md` difficulté #4) **et**
    conservé en miroir dans `metadonnees["sha1"]` pour la rétrocompatibilité
    des consommateurs qui le lisaient là (exports, scripts ad-hoc). Surtout
    **pas** dans `hash_sha256` : algos différents (SHA-1 vs SHA-256),
    l'y mettre fausserait la détection de doublons QA.

    Retourne le nombre de fichiers créés. Les fichiers sans `sha1` (URL
    non constructible) sont ignorés.
    """
    doi = (brut.get("identifier") or "").strip()
    fichiers = brut.get("files") or []
    if not doi:
        return 0

    cree = 0
    for f in fichiers:
        if not (f.get("sha1") or "").strip():
            continue  # sans sha1 : URL non constructible (CHECK), on saute
        # `ordre` = rang parmi les fichiers réellement créés (contigu,
        # même si des fichiers sans sha1 ont été sautés) — évite un faux
        # « saut d'ordre » dans le panneau fichiers.
        cree += 1
        fichier = Fichier(item_id=item.id, ordre=cree, ajoute_par=ajoute_par)
        appliquer_fichier_distant(fichier, f, base_url=base_url, doi=doi)
        db.add(fichier)
    return cree


def appliquer_fichier_distant(
    fichier: Fichier, f: dict, *, base_url: str, doi: str
) -> None:
    """Pose sur `fichier` ce que Nakala dit d'une entrée `files[i]` : nom,
    sha1, source (IIIF ou data), taille, format, description, et
    `metadonnees` (sha1, mime_type, puid, embargoed). Sert à la création
    (rapatriement) comme au remplacement en place (mise à jour depuis
    Nakala) ; ne touche pas à ce que ColleC y attache (ordre, folio, type
    de page, notes, annotations). `f["sha1"]` doit être non vide."""
    sha1 = f["sha1"].strip()
    nom = f.get("name") or sha1
    taille = f.get("size")
    try:
        taille_octets = int(taille) if taille not in (None, "") else None
    except (TypeError, ValueError):
        taille_octets = None
    meta_fichier = {
        cle: f[cle]
        for cle in ("sha1", "mime_type", "puid", "embargoed")
        if f.get(cle) not in (None, "", [])
    }
    fichier.nom_fichier = str(nom)
    fichier.iiif_url_nakala = construire_source_fichier_nakala(
        base_url, doi, sha1, nom_fichier=str(nom)
    )
    fichier.sha1_nakala = sha1
    fichier.taille_octets = taille_octets
    fichier.format = f.get("extension") or None
    # S7 — transcription/description publique du scan (round-trip Nakala).
    # `None` si le fichier distant n'en porte pas.
    fichier.description_externe = f.get("description") or None
    fichier.metadonnees = meta_fichier or None


@dataclass
class RapportRapatriement:
    """Résultat d'un `rapatrier`. `item_id`/`cote` None si dry-run pur."""

    cote: str
    fonds_id: int
    dry_run: bool
    deja_existant: bool
    item_id: int | None = None
    nb_fichiers: int = 0  # fichiers Nakala matérialisés (création réelle)
    #: S3 — cotes des Collections ColleC auxquelles l'item a été rattaché
    #: d'après les `collectionsIds` Nakala (réconciliation par doi_nakala).
    collections_liees: list[str] = field(default_factory=list)
    #: DOIs de collections Nakala dont aucune Collection ColleC ne porte le
    #: `doi_nakala` (signalées, jamais auto-créées — scope read-only du pull).
    collections_inconnues: list[str] = field(default_factory=list)


def _resoudre_collections_par_doi(
    db: Session, collections_ids: list[str]
) -> tuple[list[Collection], list[str]]:
    """DOIs Nakala (`collectionsIds`) → (Collections ColleC matchées, DOIs
    inconnus). Lecture seule.

    Matching **normalisé des deux côtés** : le `doi_nakala` stocké peut être
    une forme non canonique selon son origine (import d'un export Nakala avec
    un DOI en forme URL `https://nakala.fr/collection/…`), alors que le
    `collectionsIds` distant est un DOI nu. Sans normaliser le côté stocké, le
    match échouerait silencieusement. Déduplique les DOIs entrants (un même
    DOI listé deux fois ne donne qu'un match).
    """
    vus: set[str] = set()
    dois: list[str] = []
    for brut in collections_ids:
        d = normaliser_identifiant_nakala(brut)
        if d and d not in vus:
            vus.add(d)
            dois.append(d)
    if not dois:
        return [], []
    # Index normalisé des doi_nakala stockés (collections peu nombreuses →
    # une requête, négligeable même en boucle de pull collection).
    par_doi: dict[str, Collection] = {}
    for c in db.scalars(
        select(Collection).where(Collection.doi_nakala.isnot(None))
    ).all():
        cle = normaliser_identifiant_nakala(c.doi_nakala or "")
        if cle:
            par_doi.setdefault(cle, c)
    matchees: list[Collection] = []
    inconnues: list[str] = []
    for d in dois:
        coll = par_doi.get(d)
        if coll is not None:
            matchees.append(coll)
        else:
            inconnues.append(d)
    return matchees, inconnues


def _reconcilier_collections_nakala(
    db: Session,
    item: Item | None,
    fonds_id: int,
    collections_ids: list[str],
    *,
    ajoute_par: str | None = None,
    appliquer: bool = True,
) -> tuple[list[str], list[str]]:
    """Réconcilie l'appartenance d'un item aux collections Nakala (S3).

    Pour chaque DOI de `collections_ids`, trouve la Collection ColleC dont
    `doi_nakala` matche (normalisé des deux côtés) et, si `appliquer`, lie
    l'item via la junction `ItemCollection` (idempotent, **sans commit** : le
    commit englobant — `mettre_en_cache_depot` — persiste tout atomiquement).

    **Additif uniquement** : rejoue l'appartenance Nakala à chaque pull mais
    ne retire **jamais** de lien. Conséquences assumées : (a) les
    appartenances **ColleC-only** (collections sans pendant Nakala) sont
    préservées ; (b) une appartenance retirée manuellement côté ColleC mais
    **toujours présente sur Nakala** sera **ré-ajoutée** au prochain pull (le
    pull réaffirme l'état Nakala) ; (c) une appartenance disparue côté Nakala
    n'est pas retirée localement (pas de réconciliation des suppressions).

    **Ne crée aucune Collection** : un DOI sans pendant ColleC reste
    « inconnu » (signalé, jamais auto-créé — scope lecture). La **miroir du
    fonds** de l'item est **exclue** du rapport : `creer_item` la lie déjà
    automatiquement (invariant 6), ce n'est pas un rattachement S3.

    `appliquer=False` (aperçu / dry-run) : résout et rapporte sans écrire ;
    `item` peut alors être `None`.

    Retourne `(cotes_liees, dois_inconnus)` — `cotes_liees` = collections
    (hors miroir du fonds) auxquelles l'item appartient d'après Nakala.
    """
    matchees, inconnues = _resoudre_collections_par_doi(db, collections_ids)
    liees: list[str] = []
    for coll in matchees:
        # Miroir du fonds : déjà liée par creer_item → on ne la compte pas.
        if (
            coll.type_collection == TypeCollection.MIROIR.value
            and coll.fonds_id == fonds_id
        ):
            continue
        if (
            appliquer
            and item is not None
            and (db.get(ItemCollection, (item.id, coll.id)) is None)
        ):
            db.add(
                ItemCollection(
                    item_id=item.id,
                    collection_id=coll.id,
                    ajoute_par=ajoute_par,
                )
            )
        liees.append(coll.cote)
    return liees, inconnues


def rapatrier(
    db: Session,
    depot: DepotNakala,
    brut: dict,
    *,
    fonds_id: int,
    cote: str | None = None,
    cree_par: str | None = None,
    dry_run: bool = False,
    doi_collection: str | None = None,
    base_url: str | None = None,
    modifiable: bool | None = None,
) -> RapportRapatriement:
    """Crée un Item ColleC depuis un dépôt Nakala, dans `fonds_id`.

    `modifiable` : droit de la clé sur la donnée (ORG-1), posé sur
    `Item.nakala_modifiable` ; None → lu dans `brut` s'il porte les drapeaux
    (`GET /datas/{id}`), sinon laissé tel quel.

    - `cote` explicite, sinon dérivée du DOI (`_cote_depuis_doi`) ;
    - si un item porte déjà ce DOI → ne recrée pas (`deja_existant=True`,
      utiliser `rafraichir`) ;
    - `dry_run` → aucune écriture, retourne juste le plan (cote, fonds,
      déjà-existant) ;
    - réel → `creer_item` + cache + lien (via `mettre_en_cache_depot`) ;
    - `base_url` fourni → matérialise aussi les fichiers Nakala en `Fichier`
      (`iiif_url_nakala`, T2.5), rendant l'item navigable. Absent → item seul
      (rétrocompat : appels directs sans hôte Nakala).
    """
    cote_finale = (cote or _cote_depuis_doi(depot.identifiant) or "").strip()
    if not cote_finale:
        raise RapatriementInvalide(
            {"cote": f"cote indérivable du DOI {depot.identifiant!r} — fournir --cote"}
        )

    if modifiable is None:
        modifiable = modifiable_depuis_donnee(brut)
    deja = db.scalar(select(Item).where(Item.doi_nakala == depot.identifiant))
    if deja is not None:
        # Item déjà présent (rapatrié, créé manuellement, ou échec partiel
        # d'un cache antérieur) : on ne recrée pas, mais sur un run réel on
        # garantit quand même le cache + le lien (idempotent). L'overwrite
        # des champs relève de `rafraichir`.
        # Réconcilie l'appartenance collection (S3). En dry-run : aperçu
        # lecture seule (appliquer=False) pour que le preview liste ce qui
        # SERAIT lié. En réel : lie (avant le commit du cache → atomique).
        liees, inconnues = _reconcilier_collections_nakala(
            db,
            deja,
            deja.fonds_id,
            depot.collections_ids,
            ajoute_par=cree_par,
            appliquer=not dry_run,
        )
        if not dry_run:
            if modifiable is not None:
                deja.nakala_modifiable = modifiable
            mettre_en_cache_depot(db, depot, brut, cree_par=cree_par)
        return RapportRapatriement(
            cote=deja.cote,
            fonds_id=deja.fonds_id,
            dry_run=dry_run,
            deja_existant=True,
            item_id=deja.id,
            collections_liees=liees,
            collections_inconnues=inconnues,
        )

    if dry_run:
        # Aperçu lecture seule des collections qui seraient rattachées (S3).
        liees, inconnues = _reconcilier_collections_nakala(
            db,
            None,
            fonds_id,
            depot.collections_ids,
            appliquer=False,
        )
        return RapportRapatriement(
            cote=cote_finale,
            fonds_id=fonds_id,
            dry_run=True,
            deja_existant=False,
            item_id=None,
            collections_liees=liees,
            collections_inconnues=inconnues,
        )

    form = _depot_vers_formulaire(
        depot, fonds_id=fonds_id, cote=cote_finale, doi_collection=doi_collection
    )
    item = creer_item(db, form, cree_par=cree_par)
    item.nakala_modifiable = modifiable
    nb_fichiers = 0
    if base_url:
        nb_fichiers = materialiser_fichiers_nakala(
            db, item, brut, base_url=base_url, ajoute_par=cree_par
        )
    # Réconcilie l'appartenance aux collections Nakala (S3) avant le commit
    # du cache → persisté atomiquement avec lui.
    liees, inconnues = _reconcilier_collections_nakala(
        db,
        item,
        item.fonds_id,
        depot.collections_ids,
        ajoute_par=cree_par,
        appliquer=True,
    )
    mettre_en_cache_depot(db, depot, brut, cree_par=cree_par)
    return RapportRapatriement(
        cote=item.cote,
        fonds_id=item.fonds_id,
        dry_run=False,
        deja_existant=False,
        item_id=item.id,
        nb_fichiers=nb_fichiers,
        collections_liees=liees,
        collections_inconnues=inconnues,
    )


@dataclass
class ChampDiff:
    champ: str
    avant: str | None
    apres: str | None


@dataclass
class RapportRafraichissement:
    """Diff d'un re-pull. `applique=False` en dry-run."""

    item_cote: str
    item_id: int
    diffs: list[ChampDiff] = field(default_factory=list)
    metadonnees_modifiees: bool = False
    applique: bool = False

    @property
    def a_des_changements(self) -> bool:
        return bool(self.diffs) or self.metadonnees_modifiees


def _item_lie_au_doi(db: Session, doi: str) -> Item:
    item = db.scalar(select(Item).where(Item.doi_nakala == doi))
    if item is None:
        raise RafraichissementImpossible(
            f"Aucun item ColleC ne porte le DOI {doi!r} — rapatrier d'abord."
        )
    return item


def rafraichir(
    db: Session,
    depot: DepotNakala,
    brut: dict,
    *,
    modifie_par: str | None = None,
    dry_run: bool = True,
) -> RapportRafraichissement:
    """Re-tire un dépôt et le compare à l'item lié (par DOI).

    `dry_run` (défaut **True**) : calcule le diff des champs documentaires
    + signale si les métadonnées changeraient, sans rien écrire — c'est
    le garde-fou contre l'écrasement silencieux d'un travail local
    (difficulté n°1 du chantier). `dry_run=False` applique l'overwrite
    des champs documentaires + métadonnées Nakala via `modifier_item`
    (bump version/traçabilité) et rafraîchit le cache.
    """
    item = _item_lie_au_doi(db, depot.identifiant)
    base = formulaire_depuis_item(item)
    cible = _depot_vers_formulaire(
        depot, fonds_id=item.fonds_id, cote=item.cote, base=base
    )

    diffs = [
        ChampDiff(
            champ=c, avant=getattr(base, c) or None, apres=getattr(cible, c) or None
        )
        for c in _CHAMPS_DOCUMENTAIRES
        if (getattr(base, c) or None) != (getattr(cible, c) or None)
    ]
    meta_modif = (base.metadonnees or {}) != (cible.metadonnees or {})

    rapport = RapportRafraichissement(
        item_cote=item.cote,
        item_id=item.id,
        diffs=diffs,
        metadonnees_modifiees=meta_modif,
        applique=False,
    )
    if dry_run or not rapport.a_des_changements:
        return rapport

    modifier_item(db, item.id, cible, modifie_par=modifie_par, depuis_nakala=True)
    mettre_en_cache_depot(db, depot, brut, cree_par=modifie_par)
    rapport.applique = True
    return rapport


# ---------------------------------------------------------------------------
# Lot 2 — rapatrier une collection entière (Fonds + N Items)
# ---------------------------------------------------------------------------

_NKL_TITLE = "http://nakala.fr/terms#title"


def titre_collection_nakala(meta: dict) -> str | None:
    """Extrait le `nkl:title` d'une collection Nakala (1er trouvé).

    Public : réutilisé par la CLI (`exporter-tableur`) pour titrer la feuille
    xlsx, en plus du pull collection.
    """
    for m in meta.get("metas") or []:
        if m.get("propertyUri") == _NKL_TITLE and m.get("value"):
            return str(m["value"]).strip()
    return None


_DCT_DESCRIPTION = "http://purl.org/dc/terms/description"


def description_collection_nakala(meta: dict) -> str | None:
    """La première description (`dcterms:description`) d'une collection
    Nakala. Une seule langue est gardée tant que le multilingue n'est pas
    modélisé (ORG-1, § 8 de `structure-projet.md`)."""
    for m in meta.get("metas") or []:
        if m.get("propertyUri") == _DCT_DESCRIPTION and m.get("value"):
            return str(m["value"]).strip()
    return None


#: Ce que le rapatriement fait de la collection ColleC qui reçoit une
#: collection Nakala (ORG-1).
CIBLE_EXISTANTE = "existante"  # une collection porte déjà ce DOI
CIBLE_DOI_POSE = "doi posé"  # collection désignée, sans DOI : il y est posé
CIBLE_CREEE = "créée"  # collection libre créée dans le fonds
CIBLE_MIROIR = "miroir du fonds créé"  # nouveau fonds : sa miroir


@dataclass
class CibleRapatriement:
    """Une collection Nakala et la collection ColleC qui la reçoit."""

    doi: str
    titre_nakala: str
    collection_cote: str
    action: str
    prefixe: str
    description: str | None = None
    crees: list[str] = field(default_factory=list)
    deja_existants: list[str] = field(default_factory=list)
    collection_id: int | None = None  # posé à l'application
    # Droit de la clé sur la collection Nakala (drapeaux lus) ; False : celle
    # d'un autre déposant, ColleC n'y écrira rien. None : inconnu.
    modifiable: bool | None = None


@dataclass
class RapportRapatriementCollection:
    """Résultat agrégé d'un rapatriement d'une ou plusieurs collections."""

    doi_collection: str  # la première, pour les messages à une collection
    fonds_cote: str | None
    dry_run: bool
    fonds_cree: bool = False
    #: Le fonds est (ou serait, en dry-run) créé par ce rapatriement.
    nouveau_fonds: bool = False
    cibles: list[CibleRapatriement] = field(default_factory=list)
    crees: list[str] = field(default_factory=list)
    deja_existants: list[str] = field(default_factory=list)
    erreurs: list[tuple[str, str]] = field(default_factory=list)
    fichiers_crees: int = 0  # total des fichiers Nakala matérialisés
    # Items dont la clé ne peut pas modifier la donnée (ORG-1) : leur couche
    # Nakala est en lecture seule.
    lecture_seule: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return len(self.crees) + len(self.deja_existants) + len(self.erreurs)


def cote_item_rapatrie(prefixe: str | None, doi: str) -> str | None:
    """Cote d'un item rapatrié : préfixe + identifiant du DOI
    (`PF-abcdef12`, décision ORG-1 du 2026-12-15) ; sans préfixe,
    l'identifiant seul."""
    ident = _cote_depuis_doi(doi)
    if not ident:
        return None
    return f"{prefixe}-{ident}" if prefixe else ident


def _index_collections_par_doi(db: Session) -> dict[str, Collection]:
    index: dict[str, Collection] = {}
    for c in db.scalars(
        select(Collection).where(Collection.doi_nakala.isnot(None))
    ).all():
        cle = normaliser_identifiant_nakala(c.doi_nakala or "")
        if cle:
            index.setdefault(cle, c)
    return index


def _fonds_cible(
    db: Session,
    dois: list[str],
    existantes: dict[str, Collection],
    fonds_cote: str | None,
    nouveau_fonds: bool = False,
) -> Fonds | None:
    """Le fonds qui reçoit les collections : celui donné, sinon celui des
    collections qui portent déjà ces DOI ; None : un fonds sera créé."""
    if fonds_cote and nouveau_fonds:
        raise RapatriementInvalide(
            {"fonds": "Un fonds existant ou un nouveau fonds, pas les deux."}
        )
    fonds = lire_fonds_par_cote(db, fonds_cote) if fonds_cote else None
    for doi, col in existantes.items():
        if (
            nouveau_fonds
            or col.fonds_id is None
            or (fonds is not None and col.fonds_id != fonds.id)
        ):
            lieu = col.fonds.cote if col.fonds else "aucun fonds"
            raise RapatriementInvalide(
                {
                    "doi": f"La collection Nakala {doi} est déjà rapatriée dans "
                    f"la collection {col.cote} ({lieu})."
                }
            )
        if fonds is None:
            fonds = col.fonds
    if fonds is None and len(dois) > 1 and not nouveau_fonds:
        raise RapatriementInvalide(
            {
                "fonds": "Indiquez le fonds qui reçoit ces collections, ou la "
                "cote d'un nouveau fonds."
            }
        )
    return fonds


def _verifier_cote(cote: str, champ: str) -> None:
    if not PATTERN_COTE.match(cote):
        raise RapatriementInvalide(
            {champ: f"{cote!r} : lettres, chiffres, tiret et souligné seulement."}
        )


def planifier_cibles(
    db: Session,
    client: ClientLectureNakala,
    dois: list[str],
    *,
    fonds_cote: str | None = None,
    collection_cote: str | None = None,
    prefixe: str | None = None,
    nouveau_fonds_cote: str | None = None,
) -> tuple[Fonds | None, str, list[CibleRapatriement]]:
    """Où va chaque collection Nakala ; ne fait que lire.

    Renvoie `(fonds, cote du fonds, cibles)` ; `fonds` est None quand un
    fonds sera créé : aucun fonds désigné, et une seule collection ou
    `nouveau_fonds_cote` (sinon, cote dérivée du DOI). Règles, pour chaque
    collection Nakala :

    - une collection ColleC porte déjà son DOI → elle la reçoit ;
    - `collection_cote` (une seule collection Nakala) → cette collection du
      fonds, qui reçoit le DOI, ou créée si absente ;
    - nouveau fonds, une seule collection → sa miroir ;
    - sinon → une collection libre créée, de cote dérivée du DOI : un fonds
      tiers arrive à plat (§ 5).

    Le préfixe des cotes d'items est `prefixe`, sinon la cote du nouveau
    fonds quand il reçoit plusieurs collections, sinon la cote de la
    collection qui reçoit. Lève `RapatriementInvalide` si la cible est
    ambiguë ou déjà prise, `FondsIntrouvable` si le fonds n'existe pas."""
    if collection_cote and len(dois) > 1:
        raise RapatriementInvalide(
            {
                "collection": "Une collection cible ne vaut que pour une seule "
                "collection Nakala."
            }
        )
    for valeur, champ in (
        (collection_cote, "collection"),
        (prefixe, "prefixe"),
        (nouveau_fonds_cote, "nouveau_fonds"),
    ):
        if valeur:
            _verifier_cote(valeur, champ)
    index = _index_collections_par_doi(db)
    existantes = {d: index[d] for d in dois if d in index}
    fonds = _fonds_cible(
        db, dois, existantes, fonds_cote, nouveau_fonds=bool(nouveau_fonds_cote)
    )
    plusieurs = len(dois) > 1
    if fonds is None:
        if collection_cote:
            raise RapatriementInvalide(
                {"fonds": "Indiquez le fonds de la collection cible."}
            )
        cote_fonds = nouveau_fonds_cote or _cote_depuis_doi(dois[0]) or dois[0]
        if db.scalar(select(Fonds.id).where(Fonds.cote == cote_fonds)):
            raise RapatriementInvalide(
                {
                    "fonds": f"Un fonds a déjà la cote {cote_fonds} : l'indiquer "
                    "comme fonds cible, ou en choisir un autre."
                }
            )
    else:
        cote_fonds = fonds.cote

    cibles: list[CibleRapatriement] = []
    for doi in dois:
        meta = client.lire_collection(doi)
        titre = titre_collection_nakala(meta) or doi
        if fonds is None and plusieurs:
            cote, action = _cote_depuis_doi(doi) or doi, CIBLE_CREEE
        elif fonds is None:
            cote, action = cote_fonds, CIBLE_MIROIR
        else:
            cote, action = _cible_pour(db, fonds, doi, existantes, collection_cote)
        defaut = cote_fonds if fonds is None and plusieurs else cote
        cibles.append(
            CibleRapatriement(
                doi=doi,
                titre_nakala=titre,
                collection_cote=cote,
                action=action,
                prefixe=prefixe or defaut,
                description=description_collection_nakala(meta),
                modifiable=modifiable_depuis_donnee(meta),
            )
        )
    return fonds, cote_fonds, cibles


def _cible_pour(
    db: Session,
    fonds: Fonds | None,
    doi: str,
    existantes: dict[str, Collection],
    collection_cote: str | None,
) -> tuple[str, str]:
    if doi in existantes:
        return existantes[doi].cote, CIBLE_EXISTANTE
    if fonds is None:
        return "", CIBLE_MIROIR
    cote = collection_cote or _cote_depuis_doi(doi) or ""
    col = db.scalar(
        select(Collection).where(
            Collection.fonds_id == fonds.id, Collection.cote == cote
        )
    )
    if col is None:
        return cote, CIBLE_CREEE
    if collection_cote and not col.doi_nakala:
        return cote, CIBLE_DOI_POSE
    raise RapatriementInvalide(
        {
            "collection": f"La collection {cote} du fonds {fonds.cote} existe déjà"
            + (f" avec le DOI {col.doi_nakala}." if col.doi_nakala else ".")
            + " Désignez la collection cible."
        }
    )


def _preparer_cible(
    db: Session, fonds: Fonds, cible: CibleRapatriement, *, cree_par: str | None
) -> None:
    """Crée la collection cible ou y pose le DOI (réel seulement), et note
    son id. Le titre Nakala lu va dans `titre_nakala` : un push suivant le
    garde au lieu de le recalculer depuis l'arbre. Miroir comprise : sinon
    elle enverrait le titre du fonds, et la synchronisation renommerait la
    collection Nakala (vérification d'ORG-1, apitest, 2026-12-16). Le droit
    de la clé sur la collection Nakala va dans `nakala_modifiable`."""
    if cible.action == CIBLE_CREEE:
        col = creer_collection_libre(
            db,
            FormulaireCollection(
                cote=cible.collection_cote,
                titre=cible.titre_nakala,
                titre_nakala=cible.titre_nakala,
                description=cible.description or "",
                doi_nakala=cible.doi,
                fonds_id=fonds.id,
            ),
            cree_par=cree_par,
        )
        col.nakala_modifiable = cible.modifiable
        db.commit()
        cible.collection_id = col.id
        return
    col = db.scalar(
        select(Collection).where(
            Collection.fonds_id == fonds.id,
            Collection.cote == cible.collection_cote,
        )
    )
    if cible.action in (CIBLE_DOI_POSE, CIBLE_MIROIR):
        col.doi_nakala = cible.doi
        if not col.titre_nakala:
            col.titre_nakala = cible.titre_nakala
        if not col.description and cible.description:
            col.description = cible.description
    if cible.modifiable is not None:
        col.nakala_modifiable = cible.modifiable
    db.commit()
    cible.collection_id = col.id


def rapatrier_collections(
    db: Session,
    client: ClientLectureNakala,
    dois: list[str],
    *,
    fonds_cote: str | None = None,
    collection_cote: str | None = None,
    prefixe: str | None = None,
    nouveau_fonds_cote: str | None = None,
    nouveau_fonds_titre: str | None = None,
    cree_par: str | None = None,
    dry_run: bool = False,
) -> RapportRapatriementCollection:
    """Rapatrie une ou plusieurs collections Nakala dans un même fonds
    (ORG-1). Chacune est reçue par une collection ColleC (`planifier_cibles`)
    et ses données deviennent des items de cote « préfixe-identifiant ».

    Chaque donnée passe par le `rapatrier` unitaire (Item + Fichiers + cache
    + appartenances, `doi_collection_nakala` posé). Une donnée présente dans
    plusieurs collections n'est créée qu'une fois, puis rattachée aux
    suivantes. Une donnée en échec (cote prise) est notée sans arrêter le
    lot. Dry-run : rien n'est créé, ni fonds, ni collection, ni item.

    `nouveau_fonds_cote` / `nouveau_fonds_titre` : le fonds à créer quand
    aucun n'est désigné (obligatoire pour plusieurs collections) ; ses
    collections arrivent à plat (§ 5)."""
    dois = list(dict.fromkeys(normaliser_identifiant_nakala(d) for d in dois))
    fonds, cote_fonds, cibles = planifier_cibles(
        db,
        client,
        dois,
        fonds_cote=fonds_cote,
        collection_cote=collection_cote,
        prefixe=prefixe,
        nouveau_fonds_cote=nouveau_fonds_cote,
    )
    rapport = RapportRapatriementCollection(
        doi_collection=dois[0],
        fonds_cote=cote_fonds,
        dry_run=dry_run,
        cibles=cibles,
        nouveau_fonds=fonds is None,
    )
    # Droits de la clé : le listing d'une collection ne les porte pas.
    modifiables = dois_modifiables(client)
    if fonds is None and not dry_run:
        fonds = creer_fonds(
            db,
            FormulaireFonds(
                cote=cote_fonds,
                titre=(nouveau_fonds_titre or "").strip() or cibles[0].titre_nakala,
                description=(cibles[0].description or "") if len(cibles) == 1 else "",
            ),
            cree_par=cree_par,
        )
        rapport.fonds_cree = True
    vus: set[str] = set()
    for cible in cibles:
        if fonds is not None and not dry_run:
            _preparer_cible(db, fonds, cible, cree_par=cree_par)
        for brut in iterer_donnees_collection(client, cible.doi):
            _rapatrier_donnee(
                db,
                client,
                fonds,
                cible,
                brut,
                vus,
                rapport,
                modifiables=modifiables,
                cree_par=cree_par,
                dry_run=dry_run,
            )
    return rapport


def _rapatrier_donnee(
    db: Session,
    client: ClientLectureNakala,
    fonds: Fonds | None,
    cible: CibleRapatriement,
    brut: dict,
    vus: set[str],
    rapport: RapportRapatriementCollection,
    *,
    modifiables: set[str],
    cree_par: str | None,
    dry_run: bool,
) -> None:
    depot = mapper_depot(brut)
    deja_vu = depot.identifiant in vus
    vus.add(depot.identifiant)
    cote = cote_item_rapatrie(cible.prefixe, depot.identifiant)
    modifiable = normaliser_identifiant_nakala(depot.identifiant) in modifiables
    if not deja_vu and not modifiable:
        rapport.lecture_seule.append(cote or depot.identifiant)
    if fonds is None:
        # Dry-run d'un fonds à créer : tout serait créé, une fois.
        if deja_vu:
            return
        cible.crees.append(cote or depot.identifiant)
        rapport.crees.append(cote or depot.identifiant)
        return
    if deja_vu and dry_run:
        return  # déjà compté avec une collection précédente
    try:
        r = rapatrier(
            db,
            depot,
            brut,
            fonds_id=fonds.id,
            cote=cote,
            cree_par=cree_par,
            dry_run=dry_run,
            doi_collection=cible.doi,
            base_url=client.base_url,
            modifiable=modifiable,
        )
    except (RapatriementInvalide, ItemInvalide) as e:
        detail = getattr(e, "erreurs", None) or str(e)
        rapport.erreurs.append((depot.identifiant, str(detail)))
        return
    if not dry_run and r.item_id is not None:
        _ranger(db, r.item_id, cible.collection_id, ajoute_par=cree_par)
    if r.deja_existant:
        cible.deja_existants.append(r.cote)
        if not deja_vu:
            rapport.deja_existants.append(r.cote)
    else:
        cible.crees.append(r.cote)
        rapport.crees.append(r.cote)
        rapport.fichiers_crees += r.nb_fichiers


def _ranger(
    db: Session, item_id: int, collection_id: int | None, *, ajoute_par: str | None
) -> None:
    """Range l'item dans la collection qui reçoit sa collection Nakala, sans
    compter sur les `collectionsIds` du listing. La miroir est déjà liée par
    `creer_item`."""
    if collection_id is None or db.get(ItemCollection, (item_id, collection_id)):
        return
    col = db.get(Collection, collection_id)
    if col is None or col.est_miroir:
        return
    db.add(
        ItemCollection(
            item_id=item_id, collection_id=collection_id, ajoute_par=ajoute_par
        )
    )
    db.commit()


def rapatrier_collection(
    db: Session,
    client: ClientLectureNakala,
    doi_collection: str,
    *,
    fonds_cote: str | None = None,
    collection_cote: str | None = None,
    prefixe: str | None = None,
    cree_par: str | None = None,
    dry_run: bool = False,
) -> RapportRapatriementCollection:
    """Une seule collection Nakala : voir `rapatrier_collections`."""
    return rapatrier_collections(
        db,
        client,
        [doi_collection],
        fonds_cote=fonds_cote,
        collection_cote=collection_cote,
        prefixe=prefixe,
        cree_par=cree_par,
        dry_run=dry_run,
    )


# ---------------------------------------------------------------------------
# T2.3 — rafraîchir une collection entière (re-pull + diff par item lié)
# ---------------------------------------------------------------------------


@dataclass
class RapportRafraichissementCollection:
    """Résultat agrégé d'un `rafraichir_collection`."""

    doi_collection: str
    dry_run: bool
    #: Diffs des données liées à un Item ColleC (modifiées ou non).
    rapports: list[RapportRafraichissement] = field(default_factory=list)
    #: DOIs présents dans la collection mais sans Item ColleC (à rapatrier).
    non_lies: list[str] = field(default_factory=list)
    erreurs: list[tuple[str, str]] = field(default_factory=list)

    @property
    def modifies(self) -> list[RapportRafraichissement]:
        return [r for r in self.rapports if r.a_des_changements]

    @property
    def inchanges(self) -> list[RapportRafraichissement]:
        return [r for r in self.rapports if not r.a_des_changements]


def rafraichir_collection(
    db: Session,
    client: ClientLectureNakala,
    doi_collection: str,
    *,
    modifie_par: str | None = None,
    dry_run: bool = True,
) -> RapportRafraichissementCollection:
    """Re-tire toute une collection Nakala et la compare aux items liés.

    Boucle le `rafraichir` unitaire sur chaque donnée :

    - donnée liée à un Item ColleC (par DOI) → diff documentaire + métadonnées
      (overwrite si ``dry_run=False`` et qu'il y a des changements) ;
    - donnée **sans** Item lié → ajoutée à ``non_lies`` (informatif : c'est
      attendu si la collection a grossi depuis le rapatriement — utiliser
      `rapatrier-collection` pour les nouvelles) ;
    - overwrite invalide (ex. dépôt sans titre) → collecté dans ``erreurs``.

    `dry_run` défaut **True** (garde-fou contre l'écrasement silencieux,
    cohérent avec `rafraichir`). Comme le `rafraichir` unitaire, **les
    fichiers ne sont pas re-synchronisés** (champs documentaires seulement).
    """
    rapport = RapportRafraichissementCollection(
        doi_collection=doi_collection, dry_run=dry_run
    )
    for brut in iterer_donnees_collection(client, doi_collection):
        depot = mapper_depot(brut)
        try:
            r = rafraichir(db, depot, brut, modifie_par=modifie_par, dry_run=dry_run)
        except RafraichissementImpossible:
            rapport.non_lies.append(depot.identifiant)
            continue
        except ItemInvalide as e:
            detail = getattr(e, "erreurs", None) or str(e)
            rapport.erreurs.append((depot.identifiant, str(detail)))
            continue
        rapport.rapports.append(r)
    return rapport
