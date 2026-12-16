"""Page collection (`composer_page_collection`, filtres du tableau d'items)
et synthèse de collection (`composer_synthese_collection`).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from datetime import datetime
from collections import Counter
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services.arbre_collections import (
    ancetres,
    descendants,
    filtre_perimetre,
    items_du_perimetre,
    nb_fichiers_total,
    ordonner_en_arbre,
    repartition_et_directs,
)
from archives_tool.api.services._filtres_communs import (
    clamper_annee,
    csv_to_liste,
)
from archives_tool.api.services.items import (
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
    Etiquette,
    Fichier,
    Fonds,
    Item,
    ItemEtiquette,
    TypeCollection,
)
from archives_tool.api.services.pages._commun import (
    CollectionResume,
    FondsRepresente,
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
# Page collection (lecture)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OptionsFiltresCollection:
    """Valeurs distinctes présentes dans la collection, pour alimenter
    les sélecteurs du panneau de filtres."""

    langues: tuple[str, ...] = ()
    types_coar: tuple[str, ...] = ()
    annee_min: int | None = None
    annee_max: int | None = None
    #: Étiquettes présentes sur au moins un item de la collection (objets
    #: ORM : id/libelle/couleur pour le sélecteur). Vide → pas de filtre étiquette.
    etiquettes: tuple[Etiquette, ...] = ()


@dataclass(frozen=True)
class FiltresCollection:
    """Filtres effectivement actifs sur la page Collection.

    Construits par `parser_filtres_collection` à partir de la query
    string + des `OptionsFiltresCollection` de la collection. Les
    valeurs hors whitelist sont silencieusement ignorées (jamais
    de 400 sur paramètre invalide).
    """

    etats: tuple[str, ...] = ()
    langues: tuple[str, ...] = ()
    types_coar: tuple[str, ...] = ()
    annee_de: int | None = None
    annee_a: int | None = None
    etiquettes: tuple[int, ...] = ()  # ids d'étiquettes

    @property
    def actifs(self) -> bool:
        return bool(
            self.etats
            or self.langues
            or self.types_coar
            or self.annee_de is not None
            or self.annee_a is not None
            or self.etiquettes
        )

    @property
    def nb_filtres_actifs(self) -> int:
        n = (
            (1 if self.etats else 0)
            + (1 if self.langues else 0)
            + (1 if self.types_coar else 0)
            + (1 if self.etiquettes else 0)
        )
        if self.annee_de is not None or self.annee_a is not None:
            n += 1
        return n

    @property
    def compteur_libelle(self) -> str:
        n = self.nb_filtres_actifs
        if n == 0:
            return "aucun"
        return f"{n} actif{'s' if n > 1 else ''}"

    def to_query_string(
        self,
        *,
        retire_etat: str | None = None,
        retire_langue: str | None = None,
        retire_type_coar: str | None = None,
        retire_periode: bool = False,
        retire_etiquette: int | None = None,
    ) -> str:
        """Sérialise les filtres actifs en query string.

        Optionnellement, retire une valeur précise (par ex. pour les
        pastilles cliquables qui ouvrent le retrait d'un seul filtre)
        ou la période entière. Les autres filtres sont conservés tels
        quels.

        Retourne une chaîne sans `?` initial (à concaténer par le
        caller). Vide si aucun filtre n'est actif.
        """
        params: list[str] = []
        etats = tuple(e for e in self.etats if e != retire_etat)
        if etats:
            params.append("etat=" + ",".join(etats))
        langues = tuple(lang for lang in self.langues if lang != retire_langue)
        if langues:
            params.append("langue=" + ",".join(langues))
        types_coar = tuple(t for t in self.types_coar if t != retire_type_coar)
        if types_coar:
            params.append("type_coar=" + ",".join(types_coar))
        if not retire_periode:
            if self.annee_de is not None:
                params.append(f"annee_de={self.annee_de}")
            if self.annee_a is not None:
                params.append(f"annee_a={self.annee_a}")
        etiquettes = tuple(e for e in self.etiquettes if e != retire_etiquette)
        if etiquettes:
            params.append("etiquette=" + ",".join(str(e) for e in etiquettes))
        return "&".join(params)


def _parse_int_ou_none(valeur: str) -> int | None:
    try:
        return int(valeur)
    except (TypeError, ValueError):
        return None


def parser_filtres_collection(
    *,
    etat: str | list[str] | None,
    langue: str | list[str] | None,
    type_coar: str | list[str] | None,
    annee_de: int | None,
    annee_a: int | None,
    options: OptionsFiltresCollection,
    etiquette: str | list[str] | None = None,
) -> FiltresCollection:
    """Parse les filtres reçus en query string + valide contre les
    options dynamiques de la collection. Les valeurs hors whitelist
    sont silencieusement ignorées.

    Accepte les multi-valeurs via deux serialisations :
    - clés répétées (`?etat=a&etat=b`, format browser pour
      `<select multiple>`),
    - CSV (`?etat=a,b`, format pour les liens forgés à la main).

    `annee_de` / `annee_a` : entiers, clampés à `[annee_min, annee_max]`.
    Si `annee_de > annee_a` (intervalle inversé), on swap pour donner
    une plage cohérente plutôt qu'un résultat vide muet.

    Note : etat est validé contre l'enum global `EtatCatalogage`
    (pas contre les options de la collection) — cohérent avec la
    page Collection qui affiche tous les états même non présents,
    pour permettre de pré-filtrer avant d'avoir des items à cet état.
    """
    etats_valides = {e.value for e in EtatCatalogage}
    etats = tuple(e for e in csv_to_liste(etat) if e in etats_valides)
    langues = tuple(lang for lang in csv_to_liste(langue) if lang in options.langues)
    types_coar = tuple(t for t in csv_to_liste(type_coar) if t in options.types_coar)

    de = clamper_annee(annee_de, options.annee_min, options.annee_max)
    a = clamper_annee(annee_a, options.annee_min, options.annee_max)
    if de is not None and a is not None and de > a:
        # Intervalle inversé : on swap pour donner un résultat
        # exploitable (la pastille affichera la plage normalisée).
        de, a = a, de

    ids_etiquettes_valides = {e.id for e in options.etiquettes}
    etiquettes = tuple(
        i
        for x in csv_to_liste(etiquette)
        if (i := _parse_int_ou_none(x)) is not None and i in ids_etiquettes_valides
    )

    return FiltresCollection(
        etats=etats,
        langues=langues,
        types_coar=types_coar,
        annee_de=de,
        annee_a=a,
        etiquettes=etiquettes,
    )


@dataclass(frozen=True)
class CollectionDetail:
    collection: Collection  # modèle ORM
    nb_items: int
    nb_fichiers: int
    fonds_parent: Fonds | None  # None pour transversale
    fonds_representes: tuple[FondsRepresente, ...]  # vide si rattachée à un fonds
    repartition_etats: dict[str, int] = field(default_factory=_repartition_vide)
    modifie_par: str | None = None
    modifie_le: datetime | None = None
    options_filtres: OptionsFiltresCollection = field(
        default_factory=OptionsFiltresCollection
    )
    # Arbre (ORG-1) : ancêtres de la racine au parent ; sous-collections
    # en ordre d'arbre avec leurs comptes ; items rattachés directement
    # (`nb_items` compte tout le périmètre).
    ancetres: tuple[Collection, ...] = ()
    sous_collections: tuple[CollectionResume, ...] = ()
    nb_items_directs: int = 0
    #: ORG-1 : la collection ou l'une de ses sous-collections a un DOI
    #: Nakala — alimente le bouton « Mettre à jour depuis Nakala ».
    liee_a_nakala: bool = False

    @property
    def est_miroir(self) -> bool:
        return self.collection.type_collection == TypeCollection.MIROIR.value

    @property
    def est_transversale(self) -> bool:
        return self.collection.fonds_id is None

    @property
    def est_libre_rattachee(self) -> bool:
        return not self.est_miroir and not self.est_transversale


def composer_options_filtres(
    db: Session, collection: Collection
) -> OptionsFiltresCollection:
    """Options dynamiques du panneau de filtres d'une collection : langues /
    types / bornes d'année (1 query distinct) + étiquettes présentes (1 query).

    Extrait de `composer_page_collection` pour être appelable **seul** sur les
    swaps HTMX (tri / pagination) : ceux-ci ont besoin de valider les filtres
    portés en query string, mais pas du reste du contexte de page (répartition,
    traçabilité, fonds) — qu'on évite ainsi de recalculer à chaque swap."""
    langues_set: set[str] = set()
    types_set: set[str] = set()
    annee_min: int | None = None
    annee_max: int | None = None
    for lang, type_coar, annee in db.execute(
        select(Item.langue, Item.type_coar, Item.annee)
        .where(filtre_perimetre(collection.id))
        .distinct()
    ).all():
        if lang:
            langues_set.add(lang)
        if type_coar:
            types_set.add(type_coar)
        if annee is not None:
            annee_min = annee if annee_min is None else min(annee_min, annee)
            annee_max = annee if annee_max is None else max(annee_max, annee)
    etiquettes_presentes = tuple(
        db.scalars(
            select(Etiquette)
            .join(ItemEtiquette, ItemEtiquette.etiquette_id == Etiquette.id)
            .where(ItemEtiquette.item_id.in_(items_du_perimetre(collection.id)))
            .distinct()
            .order_by(Etiquette.libelle)
        ).all()
    )
    return OptionsFiltresCollection(
        langues=tuple(sorted(langues_set)),
        types_coar=tuple(sorted(types_set)),
        annee_min=annee_min,
        annee_max=annee_max,
        etiquettes=etiquettes_presentes,
    )


def composer_page_collection(db: Session, collection: Collection) -> CollectionDetail:
    """Charge le contexte d'affichage d'une collection : compteurs,
    répartition d'états, traçabilité, options de filtres dynamiques.

    `collection` doit déjà être chargée (la route fait le lookup +
    désambiguïsation, ce service ne re-lit pas la DB pour ça).

    Coût SQL : ~7 queries indépendamment du volume (deux de plus quand
    la collection a des sous-collections, une par niveau d'ancêtre)."""
    # ---- Arbre et répartition d'états du périmètre (ORG-1) ----------
    # La répartition de la collection vient de la même requête que les
    # comptes de ses sous-collections.
    arbre = _composer_arbre(db, collection)
    chaine_ancetres, sous_collections, nb_items_directs, repartition, liee = arbre
    nb_items = sum(repartition.values())

    # ---- Compteurs fichiers (1 query) -------------------------------
    nb_fichiers: int = (
        db.scalar(
            select(func.count(Fichier.id))
            .join(Item, Item.id == Fichier.item_id)
            .where(filtre_perimetre(collection.id))
        )
        or 0
    )

    # ---- Options dynamiques pour le panneau filtres -----------------
    options_filtres = composer_options_filtres(db, collection)

    # ---- Traçabilité fusionnée avec le dernier item de la collection
    c_mod_le, c_mod_par = _tracabilite_fusionnee_avec_dernier_item(
        db,
        portee_items=Item.id.in_(items_du_perimetre(collection.id)),
        propre_le=collection.modifie_le,
        propre_par=collection.modifie_par,
    )

    fonds_parent: Fonds | None = None
    fonds_representes: tuple[FondsRepresente, ...] = ()

    if collection.fonds_id is not None:
        fonds_parent = db.get(Fonds, collection.fonds_id)
    else:
        # Transversale : agrégation des fonds représentés via JOIN.
        rows = db.execute(
            select(Fonds.cote, Fonds.titre)
            .join(Item, Item.fonds_id == Fonds.id)
            .where(filtre_perimetre(collection.id))
            .distinct()
            .order_by(Fonds.titre)
        ).all()
        fonds_representes = tuple(
            FondsRepresente(cote=cote, titre=titre) for cote, titre in rows
        )

    return CollectionDetail(
        collection=collection,
        nb_items=nb_items,
        nb_fichiers=nb_fichiers,
        fonds_parent=fonds_parent,
        fonds_representes=fonds_representes,
        repartition_etats=repartition,
        modifie_par=c_mod_par,
        modifie_le=c_mod_le,
        options_filtres=options_filtres,
        ancetres=chaine_ancetres,
        sous_collections=sous_collections,
        nb_items_directs=nb_items_directs,
        liee_a_nakala=liee,
    )


def _composer_arbre(
    db: Session, collection: Collection
) -> tuple[
    tuple[Collection, ...], tuple[CollectionResume, ...], int, dict[str, int], bool
]:
    """Ancêtres, sous-collections (avec leurs comptes, en ordre d'arbre),
    nombre d'items rattachés directement, répartition par état du
    périmètre de la collection, et si l'arbre porte un DOI Nakala. Deux requêtes sans sous-collection, trois
    avec, plus une par niveau d'ancêtre."""
    chaine = tuple(ancetres(db, collection))
    sous = descendants(db, collection.id)
    ids = [collection.id, *(c.id for c in sous)]
    repartition, directs = repartition_et_directs(db, ids)
    fichiers = nb_fichiers_total(db, [c.id for c in sous]) if sous else {}
    nb_enfants: dict[int, int] = {}
    for c in sous:
        if c.parent_id is not None:
            nb_enfants[c.parent_id] = nb_enfants.get(c.parent_id, 0) + 1
    fonds_q = f"?fonds={collection.fonds.cote}" if collection.fonds else ""
    resumes = tuple(
        CollectionResume(
            cote=c.cote,
            titre=c.titre,
            type_collection=c.type_collection,
            nb_items=sum(repartition.get(c.id, {}).values()),
            fonds_id=c.fonds_id,
            nb_fichiers=fichiers.get(c.id, 0),
            href=f"/collection/{c.cote}{fonds_q}",
            repartition_etats={**_repartition_vide(), **repartition.get(c.id, {})},
            modifie_par=c.modifie_par,
            modifie_le=c.modifie_le,
            phase=c.phase,
            profondeur=profondeur,
            nb_sous_collections=nb_enfants.get(c.id, 0),
            nb_items_directs=directs.get(c.id, 0),
        )
        for c, profondeur in ordonner_en_arbre(sous)
    )
    return (
        chaine,
        resumes,
        directs.get(collection.id, 0),
        {**_repartition_vide(), **repartition.get(collection.id, {})},
        any(c.doi_nakala for c in (collection, *sous)),
    )


@dataclass(frozen=True)
class SyntheseCollection:
    """Vue d'ensemble d'une collection : qualitatif + temporel +
    visuel + trous + activité. Rendue par
    ``components/synthese_collection.html`` au-dessus du tableau
    d'items.

    Garde-fou SQL : 4 requêtes principales indépendamment du volume
    (items + sans-fichier + ids-ordonnes + items-echantillonnes).
    """

    distribution_temporelle: DistributionTemporelle
    agregats: tuple[AgregatItemQuali, ...]
    vignettes: tuple[VignetteSynthese, ...]
    trous: tuple[TrouCatalographique, ...]
    items_recents: tuple[ItemRecemmentModifie, ...]
    nb_items_total: int
    # Identifiant Nakala de la collection elle-même (V0.9.6) — exposé
    # dans la synthèse pour édition inline directe sans détour par la
    # page Modifier. None si non renseigné.
    doi_nakala: str | None = None

    @property
    def vide(self) -> bool:
        """Aucune information à afficher — la collection est vide ou
        sans rien d'agrégable. Le composant peut être masqué."""
        return (
            not self.agregats
            and not self.vignettes
            and self.distribution_temporelle.vide
            and not self.trous
            and not self.items_recents
        )


def composer_synthese_collection(
    db: Session,
    collection: Collection,
    fonds_query: str | None = None,
) -> SyntheseCollection:
    """Composition d'une vue d'ensemble d'une collection.

    Distincte de :func:`composer_page_collection` qui produit les
    données du **bandeau** (compteurs, états, traçabilité) et des
    filtres dynamiques. La synthèse ajoute le **qualitatif** (top N
    auteurs/sujets/types/langues), le **temporel** (mini-timeline),
    le **visuel** (vignettes échantillonnées) et l'**activité**
    (5 derniers items modifiés + trous catalographiques).

    ``fonds_query`` est la cote du fonds telle que présente dans la
    query string courante (pour construire les liens de filtres
    cohérents). ``None`` pour les transversales.

    Garde-fou SQL : 4 requêtes principales pour les compteurs +
    métadonnées, 1 pour les items récents, 2 pour les vignettes. Total
    7, indépendant du volume.
    """
    # ---- 1. Pass principale : tous les items, attributs nécessaires
    #    aux agrégats + au calcul des trous (sauf "sans fichier"). ----
    #    `Item.date` sert de fallback à `Item.annee` quand l'import a
    #    rempli la chaîne EDTF mais pas l'entier dérivé (cas PF —
    #    l'importer Nakala laisse `annee` à NULL).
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
        .where(filtre_perimetre(collection.id))
        .order_by(Item.cote)
    ).all()
    nb_items_total = len(lignes_items)

    # ---- 1a. Agrégats + résolution année effective ----
    #    On dérive l'année effective = `Item.annee` si présent, sinon
    #    extrait des 4 premiers chiffres de `Item.date` (EDTF).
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
    # Langue + type_coar en tête (les plus structurants), avec libellés
    # humains résolus via les vocabulaires hardcoded + fallback ISO 639-1.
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
    # Puis les agrégats meta — filtrés contre les champs identifiant-like
    # (toutes les valeurs distinctes apparaissent une seule fois → pas
    # d'agrégation possible, juste du bruit) puis triés par nb total
    # d'occurrences décroissant. Cap à ~6 pour rester compact ; au-delà
    # ça devient un mur, l'utilisateur ouvre les pages individuelles.
    agregats_meta_candidats: list[AgregatItemQuali] = []
    for cle, counter in par_cle_meta.items():
        # Heuristique anti-identifiant : si la valeur la plus fréquente
        # n'apparaît qu'une seule fois ET on a au moins 5 valeurs
        # distinctes, c'est presque sûrement un identifiant (cas PF :
        # `ancienne_cote = "Por Favor_1974_ano-1_num-N"`). On l'écarte
        # pour ne pas saturer la colonne.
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

    # ---- 2. Trou « sans fichier » ----
    #    Compte les items de la collection qui n'ont aucun Fichier
    #    rattaché. Une seule query agrégée.
    nb_sans_fichier = (
        db.scalar(
            select(func.count(Item.id)).where(
                filtre_perimetre(collection.id),
                ~Item.fichiers.any(),
            )
        )
        or 0
    )

    # Lien deep pour le trou « à corriger » (les autres trous n'ont pas
    # encore de filtre dédié dans `parser_filtres_collection`).
    base_url = f"/collection/{collection.cote}"
    sep_fonds = f"&fonds={fonds_query}" if fonds_query else ""
    url_a_corriger: str | None = (
        f"{base_url}?etat=a_corriger{sep_fonds}" if nb_a_corriger > 0 else None
    )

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
                filtre_url=url_a_corriger,
            )
        )

    # ---- 3. Items récemment modifiés ----
    items_recents_rows = db.execute(
        select(
            Item.cote,
            Item.titre,
            Item.modifie_par,
            Item.modifie_le,
            Fonds.cote.label("fonds_cote"),
        )
        .join(Fonds, Fonds.id == Item.fonds_id)
        .where(filtre_perimetre(collection.id))
        .order_by(Item.modifie_le.desc())
        .limit(5)
    ).all()
    items_recents = tuple(
        ItemRecemmentModifie(
            cote=cote,
            titre=titre or cote,
            fonds_cote=fonds_cote,
            modifie_par=mod_par,
            modifie_le=mod_le,
        )
        for cote, titre, mod_par, mod_le, fonds_cote in items_recents_rows
        if mod_le is not None
    )

    # ---- 4. Vignettes échantillonnées ----
    ids_ordonnes = [id_ for id_, *_ in lignes_items]
    ids_echantillon = _ids_echantillonnes(ids_ordonnes, _NB_VIGNETTES_SYNTHESE)
    vignettes: tuple[VignetteSynthese, ...] = ()
    if ids_echantillon:
        items_avec_fichier = db.execute(
            select(Item, Fonds.cote.label("fonds_cote"))
            .options(selectinload(Item.fichiers))
            .join(Fonds, Fonds.id == Item.fonds_id)
            .where(Item.id.in_(ids_echantillon))
        ).all()
        items_par_id = {
            item.id: (item, fonds_cote) for item, fonds_cote in items_avec_fichier
        }
        vignettes_liste: list[VignetteSynthese] = []
        for id_ in ids_echantillon:
            entry = items_par_id.get(id_)
            if entry is None:
                continue
            item, fonds_cote = entry
            f_vig = _choisir_fichier_vignette(item.fichiers)
            src = resoudre_source_image(f_vig) if f_vig else None
            vignettes_liste.append(
                VignetteSynthese(
                    item_cote=item.cote,
                    item_titre=item.titre or item.cote,
                    fonds_cote=fonds_cote,
                    vignette_url=src.vignette_url if src else None,
                    extension=_extension(f_vig.nom_fichier) if f_vig else "",
                )
            )
        vignettes = tuple(vignettes_liste)

    return SyntheseCollection(
        distribution_temporelle=distribution,
        agregats=tuple(agregats),
        vignettes=vignettes,
        trous=tuple(trous),
        items_recents=items_recents,
        nb_items_total=nb_items_total,
        doi_nakala=collection.doi_nakala,
    )
