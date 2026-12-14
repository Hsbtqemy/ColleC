"""Agrégats communs aux synthèses de fonds et de collection : valeurs
fréquentes, distribution temporelle, vignettes, trous catalographiques.
"""

from __future__ import annotations

from dataclasses import dataclass

from datetime import datetime
from collections import Counter
from typing import Any, Literal


from archives_tool.api.services.vocabulaires import (
    LANGUES_OPTIONS,
    libelle_pour_valeur,
)
from archives_tool.api.services.sources_image import (
    resoudre_source_image,
)
from archives_tool.models import (
    Fichier,
)
from archives_tool.api.services.pages._commun import (
    _valeur_metadonnee_str,
)


#: Clés de `Item.metadonnees` qui sont **structurelles** (décompositions
#: de cote, typologies internes) et n'ont pas vocation à apparaître dans
#: les agrégats qualitatifs. Distinct de :data:`_META_FICHIER_TECHNIQUES`
#: (qui couvre les fingerprints Nakala au niveau fichier).
_META_ITEM_STRUCTURELLES: frozenset[str] = frozenset({"hierarchie", "typologie"})


#: Clés de `Item.metadonnees` qui sont **techniques/calculées** (compteurs
#: Nakala, hashes, fingerprints). Exclues des agrégats synthèse parce
#: qu'elles n'apportent rien au « quoi est dedans » — un compte de
#: fichiers par item n'est pas une caractéristique catalographique. Ne
#: touche pas le cartouche (l'utilisateur peut toujours voir et éditer
#: ces clés sur la fiche item).
_META_ITEM_TECHNIQUES_SYNTHESE: frozenset[str] = frozenset(
    {
        "num_files",  # compteur Nakala — bruit
        "hash",
        "sha",
        "sha256",
        "checksum",
        "data_url",
        "embed_url",
        "preview_url",
        "thumb",
        "thumbnail",
        "iiif",
        "iiif_url",
        "iiif_url_nakala",
        "info_json",
        "categories",  # Nakala-side type aggregation, peu utile
    }
)


#: Mapping ISO 639-1 (2 lettres) → ISO 639-3 (3 lettres) pour les
#: langues les plus courantes. :data:`LANGUES_OPTIONS` indexe en ISO
#: 639-3 (`fra`, `spa`…), mais les imports Nakala / DC arrivent souvent
#: en ISO 639-1 (`fr`, `es`…). Ce mapping rattrape l'affichage sans
#: imposer une migration de données.
_LANGUES_ISO1_VERS_ISO3: dict[str, str] = {
    "fr": "fra",
    "en": "eng",
    "es": "spa",
    "it": "ita",
    "de": "deu",
    "pt": "por",
    "nl": "nld",
    "ar": "ara",
    "ru": "rus",
    "el": "ell",
    "la": "lat",
    "oc": "oci",
    "br": "bre",
    "ca": "cat",
}


#: Nombre maximum de valeurs distinctes affichées par agrégat. Au-delà,
#: l'utilisateur ouvre le panneau Filtrer ou la page modifier pour le
#: détail. Cap conservateur — ne pas grossir sans repenser le layout.
_TOP_AGREGAT: int = 5


#: Nombre de vignettes échantillonnées dans la synthèse. 12 tient sur
#: 3 colonnes × 4 lignes ou 6 × 2 selon la largeur disponible.
_NB_VIGNETTES_SYNTHESE: int = 12


def _resoudre_libelle_langue(code: str) -> str:
    """Résout un code langue (ISO 639-3 ou 639-1) vers son libellé
    humain. Fallback ISO 639-1 → ISO 639-3 puis lookup dans
    :data:`LANGUES_OPTIONS`. Si rien ne matche, retourne le code brut
    inchangé (l'utilisateur le voit et peut corriger).
    """
    if not code:
        return code
    lib = libelle_pour_valeur(code, LANGUES_OPTIONS)
    if lib and lib != code:
        return lib
    # Le code n'a pas matché : tente la conversion ISO-1 → ISO-3 puis
    # relookup. Couvre `es` → `spa` → `Espagnol`.
    iso3 = _LANGUES_ISO1_VERS_ISO3.get(code.lower())
    if iso3:
        lib2 = libelle_pour_valeur(iso3, LANGUES_OPTIONS)
        if lib2:
            return lib2
    return code


@dataclass(frozen=True)
class TopValeur:
    """Une entrée du top N d'un agrégat qualitatif."""

    valeur: str
    count: int


@dataclass(frozen=True)
class AgregatItemQuali:
    """Synthèse d'un champ qualitatif sur les items d'une collection.

    ``cle`` est la clé technique (ex. ``"auteur"``, ``"type_coar"``,
    ``"langue"``). ``libelle`` est le libellé humain affiché. ``top``
    contient au plus :data:`_TOP_AGREGAT` valeurs ; ``nb_distinct``
    est le total — l'écart révèle « il y a N - 5 autres valeurs ».
    """

    cle: str
    libelle: str
    top: tuple[TopValeur, ...]
    nb_distinct: int

    @property
    def est_uniforme(self) -> bool:
        """True si une seule valeur distincte couvre toute l'agrégat.

        Le template peut alors basculer en rendu compact (une ligne
        « Langue : Espagnol (172) ») plutôt que header + énumération.
        """
        return self.nb_distinct == 1


@dataclass(frozen=True)
class BarreTemporelle:
    """Une barre de la mini-distribution temporelle."""

    annee_debut: int  # inclus
    annee_fin: int  # inclus (= annee_debut si pas annuel)
    count: int


@dataclass(frozen=True)
class DistributionTemporelle:
    """Cartographie temporelle : bornes + barres.

    ``pas`` vaut ``"annee"`` si la plage est étroite (≤ 30 ans), sinon
    ``"decennie"``. Les barres couvrent l'intervalle [annee_min,
    annee_max] sans trou — les années sans item ont count=0 (utile
    visuellement : on voit les vides du chantier).
    """

    annee_min: int | None
    annee_max: int | None
    pas: Literal["annee", "decennie"] | None
    barres: tuple[BarreTemporelle, ...]

    @property
    def vide(self) -> bool:
        return not self.barres

    @property
    def count_max(self) -> int:
        return max((b.count for b in self.barres), default=0)


@dataclass(frozen=True)
class VignetteSynthese:
    """Une vignette échantillonnée — pointe sur la fiche item."""

    item_cote: str
    item_titre: str
    fonds_cote: str
    vignette_url: str | None
    extension: str


@dataclass(frozen=True)
class TrouCatalographique:
    """Une lacune catalographique repérée sur la collection.

    ``filtre_url`` ouvre le tableau d'items filtré si possible (cas
    « à corriger » qui réutilise `?etat=a_corriger`). Sinon ``None`` —
    on signale, on ne deep-link pas (les autres trous demanderaient
    des filtres dédiés non implémentés).
    """

    code: Literal["sans_titre", "sans_annee", "sans_fichier", "a_corriger"]
    libelle: str
    nb: int
    filtre_url: str | None


@dataclass(frozen=True)
class ItemRecemmentModifie:
    """Item récemment modifié — affiché dans la section « Activité »."""

    cote: str
    titre: str
    fonds_cote: str
    modifie_par: str | None
    modifie_le: datetime


def _calculer_distribution_temporelle(
    annees: list[int],
) -> DistributionTemporelle:
    """Construit la distribution temporelle à partir des années non
    nulles des items. Choisit ``"annee"`` si la plage est ≤ 30 ans,
    ``"decennie"`` au-delà. Garantit des barres sans trou pour
    visualiser les vides.
    """
    if not annees:
        return DistributionTemporelle(
            annee_min=None, annee_max=None, pas=None, barres=()
        )
    a_min = min(annees)
    a_max = max(annees)
    span = a_max - a_min
    pas: Literal["annee", "decennie"]
    barres: list[BarreTemporelle] = []
    if span <= 30:
        pas = "annee"
        counts: Counter[int] = Counter(annees)
        for an in range(a_min, a_max + 1):
            barres.append(
                BarreTemporelle(annee_debut=an, annee_fin=an, count=counts[an])
            )
    else:
        pas = "decennie"
        # Décennie alignée sur le multiple de 10 inférieur — `1973` →
        # décennie `1970`. L'utilisateur reconnaît mieux « années 70 »
        # qu'un découpage `1973-1982`.
        dec_min = (a_min // 10) * 10
        dec_max = (a_max // 10) * 10
        counts_dec: Counter[int] = Counter((a // 10) * 10 for a in annees)
        for dec in range(dec_min, dec_max + 10, 10):
            barres.append(
                BarreTemporelle(
                    annee_debut=dec, annee_fin=dec + 9, count=counts_dec[dec]
                )
            )
    return DistributionTemporelle(
        annee_min=a_min, annee_max=a_max, pas=pas, barres=tuple(barres)
    )


def _agreger_item_metadonnees_quali(
    items_meta: list[dict[str, Any] | None],
) -> dict[str, Counter[str]]:
    """Agrège les valeurs documentaires de ``Item.metadonnees`` pour
    les items d'une collection. Skip les clés structurelles
    (``hierarchie``, ``typologie``), les clés techniques/fingerprints
    (cf. :data:`_META_ITEM_TECHNIQUES_SYNTHESE`), et les valeurs vides.
    Les listes (vocabs multi-valeurs) sont dépiles : chaque valeur
    incrémente son propre compteur.
    """
    par_cle: dict[str, Counter[str]] = {}
    for meta in items_meta:
        if not isinstance(meta, dict):
            continue
        for cle, val in meta.items():
            if cle in _META_ITEM_STRUCTURELLES:
                continue
            if cle in _META_ITEM_TECHNIQUES_SYNTHESE:
                continue
            if isinstance(val, dict):
                # Décomposition structurée — skip ici (montré ailleurs).
                continue
            if isinstance(val, list):
                for v in val:
                    s = _valeur_metadonnee_str(v)
                    if s:
                        par_cle.setdefault(cle, Counter())[s] += 1
            else:
                s = _valeur_metadonnee_str(val)
                if s:
                    par_cle.setdefault(cle, Counter())[s] += 1
    return par_cle


def _agregat_depuis_counter(
    cle: str,
    libelle: str,
    counter: Counter[str],
) -> AgregatItemQuali:
    """Convertit un Counter en AgregatItemQuali (top N + tri stable)."""
    top_items = counter.most_common(_TOP_AGREGAT)
    top = tuple(TopValeur(valeur=v, count=c) for v, c in top_items)
    return AgregatItemQuali(
        cle=cle,
        libelle=libelle,
        top=top,
        nb_distinct=len(counter),
    )


def _ids_echantillonnes(ids_ordonnes: list[int], n: int) -> list[int]:
    """Sélectionne n ids uniformément répartis dans la liste ordonnée.

    Si la liste est plus petite que n, retourne tout. Sinon utilise un
    stride flottant pour répartir équitablement (au lieu de prendre
    les n premiers, qui ne sont pas représentatifs).
    """
    total = len(ids_ordonnes)
    if total == 0:
        return []
    if total <= n:
        return list(ids_ordonnes)
    stride = total / n
    return [ids_ordonnes[int(i * stride)] for i in range(n)]


def _choisir_fichier_vignette(fichiers: list[Fichier]) -> Fichier | None:
    """Sélectionne le fichier le plus pertinent pour la vignette de synthèse.

    Préfère le **premier fichier qui produit une vraie vignette image**
    (JPG/JP2/PNG… — dérivé local ou thumb IIIF Nakala) au premier fichier
    par ordre. Sans ça, un item à fac-similé dont la 1ʳᵉ entrée est un
    `.xls`/`.pdf`/`.json` n'affichait qu'un placeholder alors qu'il a des
    dizaines de scans image exploitables (cas Por Favor : ~36 JPG/item).

    Retombe sur le premier fichier (placeholder d'extension) si aucun ne
    donne de vignette ; `None` si l'item n'a aucun fichier.
    """
    if not fichiers:
        return None
    for f in fichiers:
        if resoudre_source_image(f).vignette_url:
            return f
    return fichiers[0]
