"""Fiche item (`composer_fiche_item`) : agrégats des fichiers, résumé
technique, étiquettes des annotations, modération Nakala.
"""

from __future__ import annotations

from dataclasses import dataclass

# `date` aliasé : des boucles existantes déballent une colonne nommée
# `date` (EDTF) — éviter le shadow (F402) sans les renommer.
from datetime import date as _date
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services.items import (
    ItemIntrouvable,
)
from archives_tool.models import (
    Collection,
    Fichier,
    Fonds,
    Item,
    ItemCollection,
    RessourceExterne,
    SourceExterne,
    TypeCollection,
)
from archives_tool.api.services.pages._commun import (
    _extension,
    _libelle_depuis_cle,
    _valeur_metadonnee_str,
)
from archives_tool.api.services.pages.item import (
    ChampMetadonnee,
    CollectionAppartenance,
    FichierResume,
    NavigationItem,
    _resume_fichier,
    composer_metadonnees_par_section,
    navigation_items,
)


# Clés de `Fichier.metadonnees` considérées comme techniques (URLs
# Nakala / data, extension, chiffre interne) — exclues des agrégats
# de la fiche item et du badge « méta non triviales » sur les
# vignettes. Sans cette liste noire, chaque fichier porterait une
# soixantaine de valeurs uniques (data_url, embed_url, …) et les
# agrégats seraient dominés par ces fingerprints sans valeur
# documentaire.
_META_FICHIER_TECHNIQUES: frozenset[str] = frozenset(
    {
        "data_url",
        "embed_url",
        "preview_url",
        "thumb",
        "thumbnail",
        "iiif",
        "iiif_url",
        "iiif_url_nakala",
        "info_json",
        "chiffre",
        "ext",
        "extension",
        "hash",
        "hash_sha256",
        "sha",
        "sha1",
        "sha256",
        "checksum",
        # Empreintes / statut techniques Nakala (présents sur chaque
        # fichier rapatrié). Sortis des agrégats *documentaires* de la
        # fiche ; `sha1`/`puid` sont surfacés à part dans un bloc replié
        # « Détails techniques », `mime_type`/`embargoed` en résumé format
        # + badge statut (cf. `_resumer_technique_fichiers`).
        "puid",
        "mime_type",
        "mimetype",
        "embargoed",
        "embargo",
    }
)


@dataclass(frozen=True)
class AgregatChampFichier:
    """Synthèse d'une clé de ``Fichier.metadonnees`` sur tous les
    fichiers d'un item : valeurs distinctes + nb d'occurrences.

    Utilisé par la fiche item (V0.9.5) pour montrer en un coup d'œil
    « Dessinateurs (6) : Perich (8) · Maximo (12) … » sans imposer
    le clic page par page.
    """

    cle: str  # clé brute, ex. "collaborateur_dessinateur"
    libelle: str  # synthétisé via `_libelle_depuis_cle`
    valeurs: tuple[tuple[str, int], ...]  # (valeur, count), trié desc puis alpha


@dataclass(frozen=True)
class FichierFicheLigne:
    """Ligne du tableau compact « DÉTAIL » de la colonne fichiers de
    la fiche item. Contient juste ce qui est rendu — pas de source
    image, pas de meta techniques.

    ``ordre`` : valeur du champ `Fichier.ordre` (= numéro de page
    affiché à l'utilisateur, peut avoir des sauts si certains scans
    manquent).
    ``position`` : index 1-based dans la liste triée des fichiers
    de l'item. Utilisé pour construire l'URL visionneuse
    (``?fichier_courant=<position>``) qui attend une position, pas
    un ordre. Différent de ``ordre`` quand il y a des sauts.
    """

    id: int
    ordre: int
    position: int  # 1-indexed dans la liste, pour les liens visionneuse
    nom_fichier: str
    extension: str
    a_meta_documentaires: bool  # True si meta non-triviales (badge ✎)
    meta_extraits: dict[str, str]  # clés non-techniques → str affichable


@dataclass(frozen=True)
class LigneTechniqueFichier:
    """Empreintes techniques d'un fichier pour le bloc replié « Détails
    techniques » de la fiche (sha1 / puid / mime / embargo). Présentes
    pour l'intégrité et le round-trip Nakala, hors de la lecture
    archivistique courante."""

    ordre: int
    nom_fichier: str
    mime_type: str | None
    sha1: str | None
    puid: str | None
    embargo: str | None  # date formatée jj/mm/aaaa, ou None


@dataclass(frozen=True)
class ResumeTechniqueFichiers:
    """Synthèse technique des fichiers d'un item pour la fiche notice.

    Sépare ce qui a une valeur de consultation (format en résumé, statut
    d'embargo) des empreintes pures (sha1/puid, repliées). Construit par
    :func:`_resumer_technique_fichiers`.
    """

    nb_total: int
    formats_texte: str  # « 36 images · 1 PDF · 1 tableur »
    embargo_texte: str | None  # ligne de statut prête à afficher, ou None
    embargo_actif: bool  # True = au moins un embargo encore en cours
    lignes: tuple[LigneTechniqueFichier, ...]

    @property
    def a_technique(self) -> bool:
        """Au moins une empreinte sha1/puid à montrer dans le bloc replié."""
        return any(ligne.sha1 or ligne.puid for ligne in self.lignes)


@dataclass(frozen=True)
class TagAnnotationAgrege:
    """Tag agrégé au niveau item, calculé depuis les annotations
    W3C de tous ses fichiers (V0.9.7 γ-fiche).

    Permet d'afficher sur la fiche notice une vue d'ensemble des
    dessinateurs / sujets / personnes annotés dans le contenu du
    numéro, sans devoir ouvrir chaque fichier.

    ``libelle`` est l'étiquette humaine (`Copi`). ``uri`` peut être
    None pour un tag libre, sinon l'URI d'autorité (Wikidata, VIAF…).
    ``nb`` est le nombre d'annotations distinctes (régions) portant
    ce tag dans l'item.
    """

    libelle: str
    uri: str | None
    nb: int


@dataclass(frozen=True)
class FicheItem:
    """Notice complète d'un item, sans visionneuse (V0.9.5).

    Composée par :func:`composer_fiche_item` ; rendue par
    ``pages/item_fiche.html``. Three columns : item-level metadata,
    fichier aggregates + compact list, vignettes scrollables.
    """

    item: Item
    fonds: Fonds
    collections: tuple[CollectionAppartenance, ...]
    metadonnees_par_section: dict[str, list[ChampMetadonnee]]
    fichiers: tuple[FichierResume, ...]  # source des vignettes col 3
    nb_fichiers: int
    agregats_fichier: tuple[AgregatChampFichier, ...]
    lignes_fichier: tuple[FichierFicheLigne, ...]  # liste compacte col 2
    #: Synthèse technique (format, embargo, empreintes sha1/puid) sortie
    #: des agrégats documentaires — résumé + bloc replié sur la fiche.
    resume_technique_fichiers: ResumeTechniqueFichiers
    navigation: NavigationItem
    #: Tags annotations agrégés depuis les `AnnotationRegion` des
    #: fichiers de l'item — triés par fréquence décroissante puis
    #: alphabétique. Vide si aucune annotation. Permet sur la fiche
    #: notice de voir d'un coup d'œil « qui dessine / qui est représenté »
    #: sans ouvrir page par page (V0.9.7 γ-fiche).
    tags_annotations: tuple[TagAnnotationAgrege, ...] = ()
    #: Tampon de modération Nakala (lecture seule, lu du cache au rendu) —
    #: None si l'item n'est pas déposé ou n'a aucune trace de modération.
    moderation_nakala: ModerationNakala | None = None


def _meta_documentaires(meta: dict[str, Any] | None) -> dict[str, str]:
    """Sous-ensemble de ``Fichier.metadonnees`` jugé documentaire :
    on retire les URLs Nakala, hash, extension, chiffre interne
    (cf. :data:`_META_FICHIER_TECHNIQUES`). Renvoie un dict normalisé
    (valeurs converties en str non vide) — vide si rien d'utile.
    """
    if not isinstance(meta, dict):
        return {}
    out: dict[str, str] = {}
    for cle, val in meta.items():
        if cle in _META_FICHIER_TECHNIQUES:
            continue
        s = _valeur_metadonnee_str(val)
        if s:
            out[cle] = s
    return out


def _agreger_fichier_metadonnees(
    fichiers: list[Fichier],
) -> tuple[AgregatChampFichier, ...]:
    """Pour chaque clé non-technique présente dans les
    `Fichier.metadonnees`, agrège les valeurs distinctes + comptes.
    Trié par fréquence décroissante (utile pour la fiche : on voit
    d'abord les valeurs les plus représentées).

    Coût : O(N fichiers × M clés). 7454 × ~5 clés sur PF = 37k ops,
    instantané. Pas d'index SQL : pour des items avec 10k+ fichiers
    il faudrait passer à un GROUP BY json_extract — pas le cas
    aujourd'hui.
    """
    par_cle: dict[str, Counter[str]] = {}
    for f in fichiers:
        for cle, val in _meta_documentaires(f.metadonnees).items():
            par_cle.setdefault(cle, Counter())[val] += 1
    agregats: list[AgregatChampFichier] = []
    for cle, counter in sorted(par_cle.items()):
        valeurs = tuple(sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])))
        agregats.append(
            AgregatChampFichier(
                cle=cle,
                libelle=_libelle_depuis_cle(cle),
                valeurs=valeurs,
            )
        )
    return tuple(agregats)


#: mime → libellé de format humain (singulier) pour le résumé fichiers.
_FORMATS_PLURIELS: frozenset[str] = frozenset({"image", "tableur", "texte", "vidéo"})


#: extension de fichier → libellé de format humain (repli quand le mime
#: type est absent, cas des corpus non-Nakala / locaux).
_EXT_VERS_FORMAT: dict[str, str] = {
    **{
        e: "image"
        for e in (
            "jpg",
            "jpeg",
            "png",
            "gif",
            "webp",
            "bmp",
            "tif",
            "tiff",
            "jp2",
            "svg",
        )
    },
    "pdf": "PDF",
    "json": "JSON",
    **{e: "tableur" for e in ("xls", "xlsx", "ods", "csv")},
    **{e: "texte" for e in ("txt", "md")},
    **{e: "audio" for e in ("mp3", "wav", "ogg", "flac", "m4a", "aac")},
    **{e: "vidéo" for e in ("mp4", "mov", "webm", "avi", "mkv")},
}


def _libelle_format(mime: str | None, nom_fichier: str | None = None) -> str:
    """Regroupe un fichier en libellé de format humain singulier (« image »,
    « PDF », « tableur »…), d'abord par mime type, sinon par extension.

    Mime inconnu → renvoyé tel quel. Sans mime, repli sur l'extension
    (`_EXT_VERS_FORMAT`, puis l'extension brute). Rien d'exploitable →
    « inconnu »."""
    m = (mime or "").lower().strip()
    if m.startswith("image/"):
        return "image"
    if m == "application/pdf":
        return "PDF"
    if m == "application/json":
        return "JSON"
    if m.startswith("text/"):
        return "texte"
    if m.startswith("audio/"):
        return "audio"
    if m.startswith("video/"):
        return "vidéo"
    if "spreadsheet" in m or m.endswith("ms-excel"):
        return "tableur"
    if m:
        return m
    # Pas de mime → repli sur l'extension du fichier.
    ext = _extension(nom_fichier or "")
    if ext in _EXT_VERS_FORMAT:
        return _EXT_VERS_FORMAT[ext]
    return ext or "inconnu"


def _date_iso(val: object) -> _date | None:
    """Parse les 10 premiers caractères d'une date ISO (`2025-05-15T…`).
    None si non parsable."""
    if not isinstance(val, str) or len(val) < 10:
        return None
    try:
        return _date.fromisoformat(val[:10])
    except ValueError:
        return None


def _jma(d: _date) -> str:
    return f"{d.day:02d}/{d.month:02d}/{d.year}"


def _resumer_technique_fichiers(
    fichiers: list[Fichier], *, today: _date | None = None
) -> ResumeTechniqueFichiers:
    """Synthèse technique des fichiers : résumé format (mime regroupé),
    statut d'embargo (échéance la plus proche, actif vs échu) et lignes
    d'empreintes (sha1/puid) pour le bloc replié de la fiche.

    `today` injectable pour des tests déterministes (défaut : aujourd'hui).
    """
    today = today or _date.today()
    formats: Counter[str] = Counter()
    lignes: list[LigneTechniqueFichier] = []
    embargo_dates: list[_date] = []
    for f in fichiers:
        meta = f.metadonnees if isinstance(f.metadonnees, dict) else {}
        mime = meta.get("mime_type") or meta.get("mimetype")
        emb_brut = meta.get("embargoed") or meta.get("embargo")
        formats[_libelle_format(mime, f.nom_fichier)] += 1
        d = _date_iso(emb_brut)
        if d is not None:
            embargo_dates.append(d)
        lignes.append(
            LigneTechniqueFichier(
                ordre=f.ordre,
                nom_fichier=f.nom_fichier,
                mime_type=mime,
                sha1=meta.get("sha1"),
                puid=meta.get("puid"),
                embargo=_jma(d) if d is not None else None,
            )
        )

    ordonne = sorted(formats.items(), key=lambda kv: (-kv[1], kv[0]))
    formats_texte = " · ".join(
        f"{n} {lib}s" if n > 1 and lib in _FORMATS_PLURIELS else f"{n} {lib}"
        for lib, n in ordonne
    )

    embargo_texte: str | None = None
    embargo_actif = False
    if embargo_dates:
        actifs = [d for d in embargo_dates if d >= today]
        if actifs:
            embargo_actif = True
            embargo_texte = (
                f"Sous embargo · {len(actifs)} fichier"
                f"{'s' if len(actifs) > 1 else ''} jusqu'au {_jma(max(actifs))}"
            )
        else:
            embargo_texte = f"Embargo échu ({_jma(max(embargo_dates))})"

    return ResumeTechniqueFichiers(
        nb_total=len(fichiers),
        formats_texte=formats_texte,
        embargo_texte=embargo_texte,
        embargo_actif=embargo_actif,
        lignes=tuple(lignes),
    )


@dataclass(frozen=True)
class ModerationNakala:
    """Tampon de modération Nakala (lecture seule), lu depuis le cache.

    Le statut ``moderated`` = donnée publiée **validée par un modérateur**
    Huma-Num ; elle reste publiquement lisible. ``lastModerator`` /
    ``lastModerationDate`` **persistent comme trace** même après un revert
    vers ``published`` (cf. nakala-savoir-api §6). ColleC ne fait que
    *lire* ces champs — l'action de modération est hors scope (réservée au
    rôle modérateur via l'outil officiel MSHB).
    """

    #: ``status == "moderated"`` au dernier pull (validation courante).
    est_moderee: bool
    #: Nom lisible du dernier modérateur, ou None.
    moderateur: str | None
    #: Date de modération (AAAA-MM-JJ), ou None.
    date: str | None


def _nom_moderateur(raw: Any) -> str | None:
    """Nom lisible d'un ``lastModerator`` Nakala (``{username, …}``)."""
    if isinstance(raw, dict):
        for cle in ("fullName", "name", "username"):
            valeur = raw.get(cle)
            if isinstance(valeur, str) and valeur.strip():
                return valeur.strip()
        return None
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def _moderation_nakala(db: Session, item: Item) -> ModerationNakala | None:
    """Tampon de modération depuis le **cache** Nakala de l'item, ou None.

    Lecture seule, **zéro réseau** : lit le JSON brut déjà mis en cache au
    pull (``RessourceExterne.metadonnees_brutes``). Renvoie None si l'item
    n'a pas de DOI Nakala, pas de ressource en cache, ou aucune trace de
    modération. Une seule requête SQL, et uniquement pour les items déposés.
    """
    doi = item.doi_nakala
    if not doi:
        return None
    # Source + ressource en une requête (jointure) ; jamais de création de
    # source ici (on est sur un rendu en lecture). Code source = "nakala".
    from archives_tool.api.services.nakala import SOURCE_NAKALA_CODE

    ressource = db.scalar(
        select(RessourceExterne)
        .join(SourceExterne, SourceExterne.id == RessourceExterne.source_id)
        .where(
            SourceExterne.code == SOURCE_NAKALA_CODE,
            RessourceExterne.identifiant_externe == doi,
        )
    )
    brut = ressource.metadonnees_brutes if ressource is not None else None
    if not isinstance(brut, dict):
        return None
    est_moderee = brut.get("status") == "moderated"
    moderateur = _nom_moderateur(brut.get("lastModerator"))
    date = brut.get("lastModerationDate")
    if isinstance(date, str) and date.strip():
        date = date.strip().split("T", 1)[0]  # AAAA-MM-JJ
    else:
        date = None
    # Rien à afficher sans statut modéré ni trace historique.
    if not est_moderee and not moderateur and not date:
        return None
    return ModerationNakala(est_moderee=est_moderee, moderateur=moderateur, date=date)


def composer_fiche_item(
    db: Session,
    cote: str,
    fonds: Fonds,
) -> FicheItem:
    """Notice complète d'un item, sans visionneuse (V0.9.5).

    Mêmes briques que :func:`composer_page_item` (réutilise items,
    fichiers, collections, champs perso) + nouvelles :
    - ``agregats_fichier`` : synthèse des clés documentaires de
      ``Fichier.metadonnees`` sur les N fichiers de l'item ;
    - ``lignes_fichier`` : projection compacte pour le tableau de
      droite (sans `source_image` ni URLs techniques, allégée par
      rapport à `FichierResume`).

    Garde-fou SQL : ≤ 4 requêtes (item + fichiers eager, collections,
    champs perso). Agrégats calculés en Python pour rester portable
    (SQLite + Postgres futur sans JSON ops vendor-specific).
    """
    item = db.scalar(
        select(Item)
        .options(selectinload(Item.fichiers))
        .where(Item.cote == cote, Item.fonds_id == fonds.id)
    )
    if item is None:
        raise ItemIntrouvable(f"cote={cote!r} dans le fonds {fonds.id}")

    fichiers_resume = tuple(_resume_fichier(f) for f in item.fichiers)
    nb_fichiers = len(fichiers_resume)

    # Lignes compactes pour le tableau colonne fichiers. Position
    # 1-indexed = index dans la liste triée par ordre — différent
    # de `Fichier.ordre` si l'item a des sauts dans ses ordres
    # (cas observé sur fac-similés incomplets, scans manquants).
    lignes: list[FichierFicheLigne] = []
    for idx, f in enumerate(item.fichiers, start=1):
        meta_doc = _meta_documentaires(f.metadonnees)
        lignes.append(
            FichierFicheLigne(
                id=f.id,
                ordre=f.ordre,
                position=idx,
                nom_fichier=f.nom_fichier,
                extension=_extension(f.nom_fichier),
                a_meta_documentaires=bool(meta_doc),
                meta_extraits=meta_doc,
            )
        )

    # Collections d'appartenance + métadonnées item — identique au
    # composer_page_item (même flot). Pas DRY'd parce que cohérence
    # de signature vs duplication minime.
    rows = db.execute(
        select(
            Collection.cote,
            Collection.titre,
            Collection.type_collection,
            Collection.fonds_id,
            Fonds.cote.label("fonds_cote"),
        )
        .join(ItemCollection, ItemCollection.collection_id == Collection.id)
        .outerjoin(Fonds, Fonds.id == Collection.fonds_id)
        .where(ItemCollection.item_id == item.id)
        .order_by(
            (Collection.type_collection != TypeCollection.MIROIR.value),
            Collection.titre,
        )
    ).all()
    collections = tuple(
        CollectionAppartenance(
            cote=cote_c,
            titre=titre,
            type_collection=type_c,
            fonds_id=fonds_id_c,
            fonds_cote=fonds_cote,
        )
        for cote_c, titre, type_c, fonds_id_c, fonds_cote in rows
    )

    from archives_tool.api.services.champs_personnalises import (
        lister_champs_actifs_pour_item,
    )

    champs = lister_champs_actifs_pour_item(db, item.id)

    # Tags annotations agrégés depuis tous les fichiers de l'item.
    # Une seule requête SQL pour charger les bodies des annotations,
    # puis agrégation Python par libellé. Voir _agreger_tags_item.
    tags_annotations = _agreger_tags_item(db, item.id)

    return FicheItem(
        item=item,
        fonds=fonds,
        collections=collections,
        metadonnees_par_section=composer_metadonnees_par_section(item, champs),
        fichiers=fichiers_resume,
        nb_fichiers=nb_fichiers,
        agregats_fichier=_agreger_fichier_metadonnees(list(item.fichiers)),
        lignes_fichier=tuple(lignes),
        resume_technique_fichiers=_resumer_technique_fichiers(list(item.fichiers)),
        navigation=navigation_items(db, item, fonds),
        tags_annotations=tags_annotations,
        moderation_nakala=_moderation_nakala(db, item),
    )


def _agreger_tags_item(db: Session, item_id: int) -> tuple[TagAnnotationAgrege, ...]:
    """Agrège les tags W3C des AnnotationRegion de tous les fichiers
    de l'item, dédupliqué par (libellé, URI), trié par fréquence
    décroissante puis alphabétique.

    Parcourt les bodies en cherchant :
    - TextualBody purpose=tagging value=<libellé> (tag libre)
    - SpecificResource purpose=tagging source={id, label} (tag avec URI)
    - SpecificResource purpose=identifying source={id, label} (γ.3
      enrichissement)

    Une seule requête : `corps` est JSON sur SQLite, agrégation
    Python. Pour gros volumes (>10k annotations), envisager un index
    fonctionnel JSON. Pas le cas aujourd'hui.
    """
    from archives_tool.models import AnnotationRegion, Fichier

    rows = db.execute(
        select(AnnotationRegion.corps)
        .join(Fichier, Fichier.id == AnnotationRegion.fichier_id)
        .where(Fichier.item_id == item_id)
    ).all()

    # Clé d'agrégation : (libellé, uri) — un tag libre « Copi » et un
    # tag Wikidata « Copi » sont des entrées distinctes (l'URI vaut
    # autorité de la valeur).
    par_cle: dict[tuple[str, str | None], int] = {}
    for (corps,) in rows:
        if not isinstance(corps, list):
            continue
        for body in corps:
            if not isinstance(body, dict):
                continue
            purpose = body.get("purpose")
            if purpose not in ("tagging", "identifying"):
                continue
            libelle: str | None = None
            uri: str | None = None
            # TextualBody : value est le libellé
            if body.get("type") == "TextualBody":
                libelle = body.get("value")
            # SpecificResource : source peut être chaîne URI ou
            # objet {id, label} (Annotorious 2.7 natif)
            elif body.get("type") == "SpecificResource":
                source = body.get("source")
                if isinstance(source, str):
                    libelle = source
                    uri = source if source.startswith(("http://", "https://")) else None
                elif isinstance(source, dict):
                    libelle = source.get("label") or source.get("id")
                    uri = source.get("id")
            if not libelle:
                continue
            cle = (libelle, uri)
            par_cle[cle] = par_cle.get(cle, 0) + 1

    tags = [
        TagAnnotationAgrege(libelle=lib, uri=uri, nb=nb)
        for (lib, uri), nb in par_cle.items()
    ]
    # Tri : fréquence décroissante, libellé asc en cas d'égalité.
    tags.sort(key=lambda t: (-t.nb, t.libelle.lower()))
    return tuple(tags)
