"""Page fonds (`composer_page_fonds`) et synthèse de fonds
(`composer_synthese_fonds`, cartographie des collections).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from datetime import datetime
from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services.arbre_collections import (
    nb_fichiers_total,
    ordonner_en_arbre,
    repartition_et_directs,
)
from archives_tool.api.services.collaborateurs_fonds import (
    CollaborateurFondsResume,
    lister_collaborateurs_fonds,
)
from archives_tool.api.services.fonds import FondsIntrouvable
from archives_tool.api.services.items import (
    ItemResume,
    annee_depuis_date_edtf as _annee_depuis_date_edtf,
)
from archives_tool.api.services.vocabulaires import (
    TYPES_COAR_OPTIONS,
    libelle_pour_valeur,
)
from archives_tool.api.services.sources_image import (
    resoudre_source_image,
)
from archives_tool.models import (
    Collection,
    EtatCatalogage,
    Fichier,
    Fonds,
    Item,
    ItemCollection,
    RoleCollaborateur,
    TypeCollection,
)
from archives_tool.api.services.pages._commun import (
    CollectionResume,
    _agreger_repartition,
    _extension,
    _libelle_depuis_cle,
    _repartition_vide,
    _tracabilite_fusionnee_avec_dernier_item,
)
from archives_tool.api.services.pages.synthese import (
    AgregatItemQuali,
    DistributionTemporelle,
    ItemRecemmentModifie,
    TrouCatalographique,
    VignetteSynthese,
    _NB_VIGNETTES_SYNTHESE,
    _agregat_depuis_counter,
    _agreger_item_metadonnees_quali,
    _calculer_distribution_temporelle,
    _choisir_fichier_vignette,
    _ids_echantillonnes,
    _resoudre_libelle_langue,
)


# ---------------------------------------------------------------------------
# Page fonds (lecture)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AvancementJalons:
    """Lecture par jalons du chantier d'un fonds (cf. `plan-de-chantier.md`).

    Quatre jalons, ordre du moins au plus avancé :

    - **planifies** : items qui existent en base (= `nb_items` du fonds).
      Premier état après création série / import inventaire.
    - **numerises** : items avec au moins un fichier rattaché (étape de
      numérisation faite). Distinct du `nb_fichiers` total qui compte
      les fichiers individuels — ici on compte les items couverts.
    - **verifies** : items dont `etat_catalogage` est `verifie` OU `valide`
      (un item validé l'est aussi par construction). Cohérent avec la
      sémantique du workflow `etat_catalogage` (cf. modèle Item).
    - **valides** : items dont `etat_catalogage` est `valide`. Dérivable
      de `repartition_etats` mais expose ici comme jalon pour la lisibilité.

    Le jalon **OCR** n'est pas dans cette dataclass : ColleC ne stocke
    pas encore d'indication d'OCR par item (module OCR en chantier futur,
    cf. `ocr-module-future.md`). À ajouter en V1.x/V2 quand le module
    OCR pose un flag ou un compteur ALTO.

    Champs annexes (pour le rendu) :

    - **pourcentages** : float ∈ [0.0, 100.0] pour chaque jalon vs
      `planifies`. `planifies = 0` → tous à 0.0 (vide tableau de bord).
    """

    planifies: int
    numerises: int
    verifies: int
    valides: int

    @property
    def vide(self) -> bool:
        """Pas un seul item planifié : on masque la section pour ne pas
        bruiter un fonds tout juste créé."""
        return self.planifies == 0

    def pourcentage(self, jalon: int) -> float:
        """Pourcentage d'un jalon vis-à-vis de `planifies`. Borné [0, 100].

        Cas dégénérés couverts :
        - `planifies == 0` → 0.0 (pas de division par zéro).
        - `jalon > planifies` (donnée incohérente) → 100.0.
        - `jalon < 0` (valeur impossible en pratique mais possible
          via test/usage en API) → 0.0.
        """
        if self.planifies == 0:
            return 0.0
        return max(0.0, min(100.0, 100.0 * jalon / self.planifies))


@dataclass(frozen=True)
class FondsDetail:
    fonds: Fonds  # modèle ORM (le template lit ses champs métadonnées)
    nb_items: int
    nb_fichiers: int
    collections_resume: tuple[CollectionResume, ...]
    items_recents: tuple[ItemResume, ...]
    collaborateurs: tuple[CollaborateurFondsResume, ...] = ()
    repartition_etats: dict[str, int] = field(default_factory=_repartition_vide)
    modifie_par: str | None = None
    modifie_le: datetime | None = None
    #: DOI Nakala de la miroir (si déposée) — conditionne les boutons
    #: Pousser / Synchroniser / Publier de la page fonds.
    doi_nakala_miroir: str | None = None
    #: Avancement par jalons (planifiés / numérisés / vérifiés / validés).
    #: cf. `plan-de-chantier.md` section *Vue de pilotage du chantier*.
    avancement_jalons: AvancementJalons = field(
        default_factory=lambda: AvancementJalons(0, 0, 0, 0)
    )
    #: ORG-1 : items dont la clé Nakala n'a pas le droit de modifier la donnée.
    nb_items_lecture_seule: int = 0
    #: ORG-1 : au moins une collection du fonds a un DOI Nakala — alimente
    #: le bouton « Mettre à jour depuis Nakala ».
    lie_a_nakala: bool = False

    @property
    def nakala_en_lecture_seule(self) -> bool:
        """Tous les items sont en lecture seule sur Nakala : pousser ou
        publier n'aurait rien à écrire. Déposer et synchroniser restent
        possibles : ranger dépend des droits sur les collections."""
        return 0 < self.nb_items == self.nb_items_lecture_seule

    @property
    def miroir_resume(self) -> CollectionResume | None:
        """Référence directe à la miroir, sans dépendre de l'ordre du tri."""
        for c in self.collections_resume:
            if c.est_miroir:
                return c
        return None

    @property
    def collaborateurs_par_role(
        self,
    ) -> dict[RoleCollaborateur, list[CollaborateurFondsResume]]:
        """Groupe les collaborateurs par role pour les rendus qui veulent
        cette vue (CLI montrer). L'UI Fonds, elle, prefere la liste plate
        avec chips pour eviter qu'une personne multi-roles apparaisse
        plusieurs fois — chaque doublon ayant un bouton Supprimer qui
        supprime tout."""
        groupes: dict[RoleCollaborateur, list[CollaborateurFondsResume]] = {}
        for role in RoleCollaborateur:
            membres = [c for c in self.collaborateurs if role in c.roles]
            if membres:
                groupes[role] = membres
        return groupes


def composer_page_fonds(db: Session, cote: str) -> FondsDetail:
    """Charge un fonds + ses collections (enrichies de répartition d'états,
    nb_fichiers, traçabilité) + 10 items les plus récents + collaborateurs
    groupés par rôle.

    Coût SQL borné (≤9 queries) indépendamment du nombre de collections,
    cf. test garde-fou `test_page_fonds_n_emet_pas_plus_de_9_requetes`.

    Lève `FondsIntrouvable` si la cote est inconnue.
    """
    fonds = db.scalar(select(Fonds).where(Fonds.cote == cote))
    if fonds is None:
        raise FondsIntrouvable(cote)

    collections_rows = list(
        db.scalars(
            select(Collection)
            .where(Collection.fonds_id == fonds.id)
            .order_by(Collection.titre)
        ).all()
    )

    # ---- Comptes par collection, sous-collections comprises (2 queries)
    # Le périmètre d'une collection comprend ses sous-collections
    # (arbre_collections) : nb_items, répartition et fichiers sont totaux ;
    # les items directs viennent de la même requête que la répartition.
    col_ids = [c.id for c in collections_rows]
    repartition_par_collection, directs_par_collection = repartition_et_directs(
        db, col_ids
    )
    nb_fichiers_par_collection = nb_fichiers_total(db, col_ids)
    nb_enfants: dict[int, int] = {}
    for c in collections_rows:
        if c.parent_id is not None:
            nb_enfants[c.parent_id] = nb_enfants.get(c.parent_id, 0) + 1

    # ---- Répartition fonds-level (1 query) --------------------------
    # `nb_items` du fonds se dérive ensuite par `sum(rep.values())`.
    # On réutilise `_agreger_repartition` avec une clé bidon `None`. La même
    # requête compte les items en lecture seule sur Nakala (ORG-1).
    lignes_etats = db.execute(
        select(
            Item.etat_catalogage,
            func.count(Item.id),
            func.count(Item.id).filter(Item.nakala_modifiable.is_(False)),
        )
        .where(Item.fonds_id == fonds.id)
        .group_by(Item.etat_catalogage)
    ).all()
    repartition_fonds: dict[str, int] = _agreger_repartition(
        [(None, etat, n) for etat, n, _ in lignes_etats]
    ).get(None, _repartition_vide())
    nb_items = sum(repartition_fonds.values())
    nb_items_lecture_seule = sum(n for _, _, n in lignes_etats)

    # ---- Nb fichiers fonds-level (1 query) --------------------------
    nb_fichiers_fonds: int = (
        db.scalar(
            select(func.count(Fichier.id))
            .join(Item, Item.id == Fichier.item_id)
            .where(Item.fonds_id == fonds.id)
        )
        or 0
    )

    # ---- Avancement par jalons (1 query : items DISTINCT avec fichier)
    # Les jalons verifies/valides se dérivent de `repartition_fonds`
    # (déjà chargé) sans nouvelle query. Seul `numerises` (≥1 fichier)
    # demande un COUNT(DISTINCT) — on ne peut pas le déduire de
    # `nb_fichiers_fonds` qui compte les fichiers, pas les items couverts.
    items_avec_fichier: int = (
        db.scalar(
            select(func.count(func.distinct(Item.id)))
            .join(Fichier, Fichier.item_id == Item.id)
            .where(Item.fonds_id == fonds.id)
        )
        or 0
    )
    avancement_jalons = AvancementJalons(
        planifies=nb_items,
        numerises=items_avec_fichier,
        # `verifie` + `valide` (un item validé l'est aussi par construction).
        # Utilise l'enum plutôt que les strings hardcodées — cohérent avec
        # le reste des composeurs de pages et résistant à un renommage futur.
        verifies=(
            repartition_fonds.get(EtatCatalogage.VERIFIE.value, 0)
            + repartition_fonds.get(EtatCatalogage.VALIDE.value, 0)
        ),
        valides=repartition_fonds.get(EtatCatalogage.VALIDE.value, 0),
    )

    # ---- Traçabilité fusionnée avec le dernier item du fonds (1 query)
    f_mod_le, f_mod_par = _tracabilite_fusionnee_avec_dernier_item(
        db,
        portee_items=Item.fonds_id == fonds.id,
        propre_le=fonds.modifie_le,
        propre_par=fonds.modifie_par,
    )

    # ---- Construction des CollectionResume, en ordre d'arbre ---------
    # Miroir d'abord, puis les racines par titre, chaque collection suivie
    # de ses sous-collections.
    collections_resume = tuple(
        CollectionResume(
            cote=c.cote,
            titre=c.titre,
            type_collection=c.type_collection,
            nb_items=sum(repartition_par_collection.get(c.id, {}).values()),
            fonds_id=c.fonds_id,
            nb_fichiers=nb_fichiers_par_collection.get(c.id, 0),
            href=f"/collection/{c.cote}?fonds={fonds.cote}",
            repartition_etats={
                **_repartition_vide(),
                **repartition_par_collection.get(c.id, {}),
            },
            modifie_par=c.modifie_par,
            modifie_le=c.modifie_le,
            phase=c.phase,
            profondeur=profondeur,
            nb_sous_collections=nb_enfants.get(c.id, 0),
            nb_items_directs=directs_par_collection.get(c.id, 0),
        )
        for c, profondeur in ordonner_en_arbre(collections_rows)
    )

    # ---- Items récents (1 query) ------------------------------------
    items_rows = list(
        db.scalars(
            select(Item)
            .where(Item.fonds_id == fonds.id)
            .order_by(
                func.coalesce(Item.modifie_le, Item.cree_le).desc(),
                Item.cote.desc(),
            )
            .limit(10)
        ).all()
    )
    items_recents = tuple(
        ItemResume(
            id=i.id,
            cote=i.cote,
            titre=i.titre,
            fonds_id=i.fonds_id,
            fonds_cote=fonds.cote,
            etat=i.etat_catalogage,
            date=i.date,
            annee=i.annee,
            type_coar=i.type_coar,
            modifie_le=i.modifie_le,
        )
        for i in items_rows
    )

    doi_nakala_miroir = next(
        (
            c.doi_nakala
            for c in collections_rows
            if c.type_collection == TypeCollection.MIROIR.value and c.doi_nakala
        ),
        None,
    )

    return FondsDetail(
        fonds=fonds,
        nb_items=nb_items,
        nb_items_lecture_seule=nb_items_lecture_seule,
        nb_fichiers=nb_fichiers_fonds,
        collections_resume=collections_resume,
        items_recents=items_recents,
        collaborateurs=tuple(lister_collaborateurs_fonds(db, fonds.id)),
        repartition_etats=repartition_fonds,
        modifie_par=f_mod_par,
        modifie_le=f_mod_le,
        doi_nakala_miroir=doi_nakala_miroir,
        avancement_jalons=avancement_jalons,
        lie_a_nakala=any(c.doi_nakala for c in collections_rows),
    )


# ---------------------------------------------------------------------------
# Synthèse fonds (V0.9.6) — orientation cross-collection
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CollectionDansFonds:
    """Une entrée de la cartographie cross-collection d'un fonds.

    Indique pour chaque collection du fonds : combien d'items elle
    contient, dont combien sont **partagés** avec au moins une autre
    libre (info utile pour repérer les chevauchements thématiques).

    La miroir contient toujours tous les items du fonds par
    invariant ; son nb_partages est égal à `nb_items_dans_au_moins_une_libre`
    (les items présents dans une ou plusieurs libres, plus la miroir).
    """

    cote: str
    titre: str
    type_collection: str  # "miroir" / "libre"
    nb_items: int
    nb_partages: int  # nb items aussi présents dans une autre collection du fonds
    doi_nakala: str | None = None  # DOI public de la collection si publiée
    profondeur: int = 0  # dans l'arbre des collections (ORG-1)

    @property
    def est_miroir(self) -> bool:
        return self.type_collection == TypeCollection.MIROIR.value


@dataclass(frozen=True)
class CartographieCollections:
    """Vue d'ensemble des collections d'un fonds : la miroir + les
    libres avec leurs chevauchements.

    ``nb_items_uniquement_miroir`` : items qui ne sont dans aucune
    libre — la « réserve » non encore classée thématiquement.
    ``nb_items_dans_libres`` : items présents dans au moins une libre.
    ``nb_items_dans_plusieurs_libres`` : items présents dans 2+ libres
    (intersections thématiques).
    """

    entrees: tuple[CollectionDansFonds, ...]
    nb_items_uniquement_miroir: int
    nb_items_dans_libres: int
    nb_items_dans_plusieurs_libres: int

    @property
    def nb_libres(self) -> int:
        return sum(1 for e in self.entrees if not e.est_miroir)

    @property
    def vide(self) -> bool:
        """Vraiment vide : aucune collection rattachée (cas
        pathologique d'un fonds sans miroir). Le composant peut alors
        sauter la section.

        Avant V0.9.6-fix : `nb_libres == 0` — mais ça masquait la
        section sur les fonds usuels qui n'ont que leur miroir, ce qui
        privait l'utilisateur du récap des collections. Maintenant on
        affiche systématiquement la section dès qu'il y a une
        collection (au moins la miroir)."""
        return not self.entrees


@dataclass(frozen=True)
class SyntheseFonds:
    """Vue d'ensemble d'un fonds : qualitatif + temporel + visuel +
    trous + activité + cartographie cross-collection.

    Distincte de :func:`composer_page_fonds` qui produit les données
    du bandeau (compteurs, états, traçabilité) et la liste détaillée
    des collections. La synthèse ajoute l'orientation rapide.

    Garde-fou SQL : ~5 requêtes principales (items + sans-fichier +
    items-récents + vignettes + cross-collection), indépendant du
    volume.
    """

    distribution_temporelle: DistributionTemporelle
    agregats: tuple[AgregatItemQuali, ...]
    vignettes: tuple[VignetteSynthese, ...]
    trous: tuple[TrouCatalographique, ...]
    items_recents: tuple[ItemRecemmentModifie, ...]
    cartographie: CartographieCollections
    nb_items_total: int
    # Période et personnes du fonds, exposées dans la synthèse pour
    # édition inline directe. None si non renseigné. Le bandeau ne
    # garde que titre + description ; le reste a sa place ici.
    date_debut: str | None = None
    date_fin: str | None = None
    personnalite_associee: str | None = None
    responsable_archives: str | None = None

    @property
    def vide(self) -> bool:
        """Aucune information à afficher — fonds sans items, sans rien
        d'agrégable. Le composant peut être masqué."""
        return (
            not self.agregats
            and not self.vignettes
            and self.distribution_temporelle.vide
            and not self.trous
            and not self.items_recents
            and self.cartographie.vide
        )


def _composer_cartographie_collections(
    db: Session, fonds: Fonds
) -> CartographieCollections:
    """Calcule la cartographie cross-collection d'un fonds en 2
    requêtes : nb items par collection + map item_id → set(collection_ids)
    pour identifier les partages.

    `nb_partages` d'une collection = nb items qu'elle a en commun avec
    **au moins une autre collection** du fonds (incluant la miroir).
    Pour la miroir, c'est donc `nb_items_dans_libres` (items dans ≥1
    libre). Pour une libre, c'est `nb_items` de cette libre (puisqu'ils
    sont tous aussi dans la miroir) — sauf si on veut compter les
    partages avec d'autres libres, ce qui est plus informatif.

    Choix sémantique : `nb_partages` ignore la miroir comme « autre »
    (sinon toute libre aurait nb_partages = nb_items, trivial). Pour
    la miroir, on compte les items partagés avec ≥1 libre.
    """
    # 1) Collections du fonds, en ordre d'arbre (miroir en tête).
    collections_avec_profondeur = ordonner_en_arbre(
        db.scalars(
            select(Collection)
            .where(Collection.fonds_id == fonds.id)
            .order_by(Collection.titre)
        ).all()
    )
    collections = [c for c, _ in collections_avec_profondeur]

    if not collections:
        return CartographieCollections(
            entrees=(),
            nb_items_uniquement_miroir=0,
            nb_items_dans_libres=0,
            nb_items_dans_plusieurs_libres=0,
        )

    # 2) Map item_id → set(collection_ids) directs, en une query.
    appartenance_rows = db.execute(
        select(ItemCollection.item_id, ItemCollection.collection_id).where(
            ItemCollection.collection_id.in_([c.id for c in collections])
        )
    ).all()
    directes: dict[int, set[int]] = {}
    for item_id, col_id in appartenance_rows:
        directes.setdefault(item_id, set()).add(col_id)

    # Arbre (ORG-1) : l'appartenance aux ancêtres se calcule. Un item d'une
    # sous-collection est aussi dans ses ancêtres ; partager un item avec
    # un ancêtre ou un descendant n'est pas un partage, c'est l'arbre.
    parent_de = {c.id: c.parent_id for c in collections}

    def _ancetres(col_id: int) -> set[int]:
        vus: set[int] = set()
        courant = parent_de.get(col_id)
        while courant is not None and courant not in vus:
            vus.add(courant)
            courant = parent_de.get(courant)
        return vus

    ancetres_de = {c.id: _ancetres(c.id) for c in collections}
    descendants_de: dict[int, set[int]] = {c.id: set() for c in collections}
    for col_id, ancs in ancetres_de.items():
        for a in ancs:
            descendants_de[a].add(col_id)
    appartenance: dict[int, set[int]] = {
        item_id: cols.union(*(ancetres_de.get(c, set()) for c in cols))
        for item_id, cols in directes.items()
    }

    miroir_id = next(
        (c.id for c in collections if c.type_collection == TypeCollection.MIROIR.value),
        None,
    )
    libre_ids = {
        c.id for c in collections if c.type_collection != TypeCollection.MIROIR.value
    }

    # 3) Compteurs cross-collection. « Plusieurs libres » : l'item est dans
    # au moins deux branches, pas seulement dans une collection et ses
    # ancêtres.
    nb_items_uniquement_miroir = 0
    nb_items_dans_libres = 0
    nb_items_dans_plusieurs_libres = 0
    for item_id, col_set in appartenance.items():
        libres_de_cet_item = col_set & libre_ids
        if libres_de_cet_item:
            nb_items_dans_libres += 1
            feuilles = {
                c for c in libres_de_cet_item if not (descendants_de[c] & col_set)
            }
            if len(feuilles) >= 2:
                nb_items_dans_plusieurs_libres += 1
        elif miroir_id in col_set:
            nb_items_uniquement_miroir += 1

    # 4) Construction des entrées par collection.
    entrees: list[CollectionDansFonds] = []
    for c, profondeur in collections_avec_profondeur:
        # Items de cette collection, sous-collections comprises.
        items_de_c = {
            item_id for item_id, col_set in appartenance.items() if c.id in col_set
        }
        # Partages : pour la miroir, items aussi dans ≥1 libre ; pour
        # une libre, items aussi dans une AUTRE libre hors de sa lignée
        # (la miroir ne compte pas comme « autre », sinon nb_partages =
        # nb_items ; ses ancêtres et descendants non plus).
        if c.id == miroir_id:
            nb_partages = sum(1 for i in items_de_c if appartenance[i] & libre_ids)
        else:
            autres_libres = (
                libre_ids - {c.id} - ancetres_de[c.id] - descendants_de[c.id]
            )
            nb_partages = sum(1 for i in items_de_c if appartenance[i] & autres_libres)
        entrees.append(
            CollectionDansFonds(
                cote=c.cote,
                titre=c.titre,
                type_collection=c.type_collection,
                nb_items=len(items_de_c),
                nb_partages=nb_partages,
                doi_nakala=c.doi_nakala,
                profondeur=profondeur,
            )
        )

    return CartographieCollections(
        entrees=tuple(entrees),
        nb_items_uniquement_miroir=nb_items_uniquement_miroir,
        nb_items_dans_libres=nb_items_dans_libres,
        nb_items_dans_plusieurs_libres=nb_items_dans_plusieurs_libres,
    )


def composer_synthese_fonds(db: Session, fonds: Fonds) -> SyntheseFonds:
    """Composition d'une vue d'ensemble d'un fonds.

    Réutilise les helpers de `composer_synthese_collection` pour
    l'aggregation qualitative + temporelle, mais portée à tous les
    items du fonds (pas juste une collection). Ajoute la cartographie
    cross-collection (`CartographieCollections`) qui n'a de sens
    qu'au niveau fonds.

    Garde-fou SQL : ~5-7 requêtes, indépendant du volume.
    """
    # ---- 1. Items du fonds (tous, via Item.fonds_id) ----
    lignes_items = db.execute(
        select(
            Item.id,
            Item.cote,
            Item.titre,
            Item.langue,
            Item.type_coar,
            Item.annee,
            Item.date,
            Item.etat_catalogage,
            Item.metadonnees,
        )
        .where(Item.fonds_id == fonds.id)
        .order_by(Item.cote)
    ).all()
    nb_items_total = len(lignes_items)

    # ---- 2. Agrégats + résolution année effective (idem collection)
    counter_langue: Counter[str] = Counter()
    counter_type: Counter[str] = Counter()
    metas_brutes: list[dict[str, Any] | None] = []
    annees_effectives: list[int] = []
    nb_a_corriger = 0
    nb_sans_titre = 0
    nb_sans_annee = 0
    for _id, _cote, titre, langue, type_coar, annee, date, etat, meta in lignes_items:
        if langue:
            counter_langue[langue] += 1
        if type_coar:
            counter_type[type_coar] += 1
        metas_brutes.append(meta)
        if etat == EtatCatalogage.A_CORRIGER.value:
            nb_a_corriger += 1
        if not (titre or "").strip():
            nb_sans_titre += 1
        annee_effective = annee if annee is not None else _annee_depuis_date_edtf(date)
        if annee_effective is None:
            nb_sans_annee += 1
        else:
            annees_effectives.append(annee_effective)

    distribution = _calculer_distribution_temporelle(annees_effectives)
    par_cle_meta = _agreger_item_metadonnees_quali(metas_brutes)

    agregats: list[AgregatItemQuali] = []
    if counter_langue:
        counter_langue_humain: Counter[str] = Counter()
        for code, n in counter_langue.items():
            counter_langue_humain[_resoudre_libelle_langue(code)] += n
        agregats.append(
            _agregat_depuis_counter(
                "langue",
                "Langue" if len(counter_langue_humain) == 1 else "Langues",
                counter_langue_humain,
            )
        )
    if counter_type:
        counter_type_humain: Counter[str] = Counter()
        for uri, n in counter_type.items():
            lib = libelle_pour_valeur(uri, TYPES_COAR_OPTIONS) or uri
            counter_type_humain[lib] += n
        agregats.append(
            _agregat_depuis_counter(
                "type_coar",
                "Type" if len(counter_type_humain) == 1 else "Types",
                counter_type_humain,
            )
        )
    agregats_meta_candidats: list[AgregatItemQuali] = []
    for cle, counter in par_cle_meta.items():
        valeur_dominante_count = counter.most_common(1)[0][1] if counter else 0
        if valeur_dominante_count <= 1 and len(counter) >= 5:
            continue
        agregats_meta_candidats.append(
            _agregat_depuis_counter(cle, _libelle_depuis_cle(cle), counter)
        )
    agregats_meta = sorted(
        agregats_meta_candidats,
        key=lambda a: (-sum(tv.count for tv in a.top), a.cle),
    )
    agregats.extend(agregats_meta[:6])

    # ---- 3. Trous (mêmes calculs qu'en collection, à l'échelle fonds)
    nb_sans_fichier = (
        db.scalar(
            select(func.count(Item.id)).where(
                Item.fonds_id == fonds.id, ~Item.fichiers.any()
            )
        )
        or 0
    )

    # Deep-link possible vers la page Fonds qui n'a pas (encore) de
    # filtre par état : pour l'instant on signale sans lien.
    trous: list[TrouCatalographique] = []
    if nb_sans_titre > 0:
        trous.append(
            TrouCatalographique(
                code="sans_titre",
                libelle=f"{nb_sans_titre} sans titre",
                nb=nb_sans_titre,
                filtre_url=None,
            )
        )
    if nb_sans_annee > 0:
        trous.append(
            TrouCatalographique(
                code="sans_annee",
                libelle=f"{nb_sans_annee} sans année",
                nb=nb_sans_annee,
                filtre_url=None,
            )
        )
    if nb_sans_fichier > 0:
        trous.append(
            TrouCatalographique(
                code="sans_fichier",
                libelle=f"{nb_sans_fichier} sans fichier",
                nb=nb_sans_fichier,
                filtre_url=None,
            )
        )
    if nb_a_corriger > 0:
        trous.append(
            TrouCatalographique(
                code="a_corriger",
                libelle=f"{nb_a_corriger} à corriger",
                nb=nb_a_corriger,
                # Pas de filtre par état sur la page fonds aujourd'hui ;
                # on pointe vers la miroir filtrée (cas dominant : fonds
                # = miroir). Pour fonds multi-collection, l'utilisateur
                # ouvre quand même la liste filtrée d'une collection.
                filtre_url=None,
            )
        )

    # ---- 4. Items récemment modifiés ----
    items_recents_rows = db.execute(
        select(
            Item.cote,
            Item.titre,
            Item.modifie_par,
            Item.modifie_le,
        )
        .where(Item.fonds_id == fonds.id)
        .order_by(Item.modifie_le.desc())
        .limit(5)
    ).all()
    items_recents = tuple(
        ItemRecemmentModifie(
            cote=cote,
            titre=titre or cote,
            fonds_cote=fonds.cote,
            modifie_par=mod_par,
            modifie_le=mod_le,
        )
        for cote, titre, mod_par, mod_le in items_recents_rows
        if mod_le is not None
    )

    # ---- 5. Vignettes échantillonnées ----
    ids_ordonnes = [id_ for id_, *_ in lignes_items]
    ids_echantillon = _ids_echantillonnes(ids_ordonnes, _NB_VIGNETTES_SYNTHESE)
    vignettes: tuple[VignetteSynthese, ...] = ()
    if ids_echantillon:
        items_avec_fichier = db.execute(
            select(Item)
            .options(selectinload(Item.fichiers))
            .where(Item.id.in_(ids_echantillon))
        ).all()
        items_par_id = {row[0].id: row[0] for row in items_avec_fichier}
        vignettes_liste: list[VignetteSynthese] = []
        for id_ in ids_echantillon:
            item = items_par_id.get(id_)
            if item is None:
                continue
            f_vig = _choisir_fichier_vignette(item.fichiers)
            src = resoudre_source_image(f_vig) if f_vig else None
            vignettes_liste.append(
                VignetteSynthese(
                    item_cote=item.cote,
                    item_titre=item.titre or item.cote,
                    fonds_cote=fonds.cote,
                    vignette_url=src.vignette_url if src else None,
                    extension=_extension(f_vig.nom_fichier) if f_vig else "",
                )
            )
        vignettes = tuple(vignettes_liste)

    # ---- 6. Cartographie cross-collection ----
    cartographie = _composer_cartographie_collections(db, fonds)

    return SyntheseFonds(
        distribution_temporelle=distribution,
        agregats=tuple(agregats),
        vignettes=vignettes,
        trous=tuple(trous),
        items_recents=items_recents,
        cartographie=cartographie,
        nb_items_total=nb_items_total,
        date_debut=fonds.date_debut,
        date_fin=fonds.date_fin,
        personnalite_associee=fonds.personnalite_associee,
        responsable_archives=fonds.responsable_archives,
    )
