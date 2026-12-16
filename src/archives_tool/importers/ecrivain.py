"""Écrivain d'import : du profil v2 validé aux données en base.

Orchestration :
0. Résout la cible (`importers/cible.py`) : nouveau fonds (`fonds:`) ou
   fonds existant (`fonds_existant:`), collection cible facultative
   (`collection_cible:`, créée si absente). Dans un fonds existant, une
   cote d'item déjà prise fait refuser l'import avant d'écrire.
1. Crée le fonds + sa miroir auto via `creer_fonds` (service métier),
   sauf si le fonds existe.
2. Si la section `collection_miroir:` est présente, applique les
   personnalisations (titre, descriptions, phase, DOI) via
   `modifier_collection`. Crée la collection cible si elle manque.
3. Pour chaque ligne du tableur :
   - lire + transformer → ItemPrepare ;
   - résoudre les fichiers sur disque → list[FichierPrepare].
4. Si granularite_source == "fichier", regroupe les lignes par cote.
5. Crée les items via `creer_item` (auto-rattachement à la miroir,
   invariant 6), puis les range dans la collection cible.
6. Ajoute les Fichier à la session (couche basse, pas de service
   dédié pour l'instant).

Comportement :
- Dry-run par défaut : aucune écriture en base, rapport simulé.
  Pas d'appel aux services qui commitent ; validation Pydantic + lecture
  tableur + résolution fichiers seulement.
- Mode réel : appel aux services métier (qui commitent à chaque entité).
  En cas d'erreur après création du fonds, le fonds créé reste en base
  (les commits sont déjà passés) — l'utilisateur peut le supprimer
  manuellement.
- Hash SHA-256 calculés en mode réel uniquement (rapide en dry-run).
"""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from archives_tool.api.services.collections import (
    CollectionInvalide,
    FormulaireCollection,
    ajouter_items_a_collection,
    creer_collection_libre,
    formulaire_depuis_collection,
    modifier_collection,
)
from archives_tool.api.services.fonds import (
    FondsInvalide,
    FormulaireFonds,
    creer_fonds,
)
from archives_tool.api.services.items import (
    FormulaireItem,
    ItemInvalide,
    creer_item,
)
from archives_tool.config import ConfigLocale
from archives_tool.files.nakala import (
    est_extension_image_iiif as _est_extension_image_iiif,
    vers_iiif_info_json,
)
from archives_tool.importers.cible import (
    CibleImport,
    cotes_deja_prises,
    message_cotes_prises,
    resoudre_cible_profil,
)
from archives_tool.importers.lecteur_tableur import lire_tableur
from archives_tool.importers.resolveur_fichiers import (
    FichierPrepare,
    resoudre_fichiers_pour_item,
)
from archives_tool.importers.transformateur import ItemPrepare, transformer_ligne
from archives_tool.models import (
    Collection,
    EtatCatalogage,
    Fichier,
    Fonds,
    Item,
    OperationImport,
)
from archives_tool.profils.schema import (
    CollectionMiroirProfil,
    FondsProfil,
    Profil,
)


#: Marqueur partagé entre le producteur (_grouper_par_cote) et les
#: consommateurs qui veulent filtrer les warnings flat de divergence
#: (déjà résumés dans `RapportImport.divergences_aggregees` côté UI/CLI).
#: Doit apparaître dans CHAQUE message de divergence émis par
#: `_grouper_par_cote` — c'est la garantie sur laquelle reposent
#: `_autres_warnings` (route apercu) et le filtre du CLI verbose.
MARQUEUR_WARNING_DIVERGENCE = "divergence sur "


@dataclass
class DivergenceAgreg:
    """Agrégat des divergences sur un champ pendant la fusion par cote.

    Quand une colonne par-fichier est mappée en niveau item (override
    de la promotion auto V0.9.2-import #1), l'import rencontre N-1
    valeurs ignorées par cote. Sans cette agrégation, le rapport
    produit N-1 warnings par cote × M cotes — sur PF (173 cotes,
    ligne par scan) : ~44 000 lignes individuelles. Au lieu de
    quoi cette dataclass résume : « champ X : 173 cotes affectées,
    7466 valeurs ignorées, exemples : 1, 2, 3 ».
    """

    champ: str  # ex. "chiffre" (niveau item) ou "metadonnees.chiffre"
    niveau: str  # "item" (champ dédié) ou "metadonnees"
    nb_cotes_affectees: int
    nb_divergences: int  # total des lignes ignorées
    exemple_cote: str
    exemples_valeurs: list[str]  # 3 premières valeurs distinctes


@dataclass
class RapportImport:
    dry_run: bool
    batch_id: str | None = None
    fonds_cote: str | None = None
    fonds_id: int | None = None
    fonds_cree: bool = False
    miroir_id: int | None = None
    miroir_personnalisee: bool = False
    # Collection cible (ORG-1) : None si l'import ne vise que le fonds.
    collection_cote: str | None = None
    collection_id: int | None = None
    collection_creee: bool = False
    items_crees: int = 0
    # Champs réservés à la sémantique réimport (V0.9.x post-gamma.1) ;
    # actuellement 0 mais persistés dans OperationImport pour cohérence
    # de schéma à long terme.
    items_inchanges: int = 0
    items_mis_a_jour: int = 0
    fichiers_ajoutes: int = 0
    fichiers_deja_connus: int = 0
    fichiers_orphelins: list[str] = field(default_factory=list)
    lignes_ignorees: list[tuple[int, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Agrégat des divergences (V0.9.2-import T6) : remplit en parallèle
    # de `warnings` pour les rendus UI / CLI qui veulent une vue
    # résumée. Backward-compatible : vide si pas de divergence.
    divergences_aggregees: list[DivergenceAgreg] = field(default_factory=list)
    erreurs: list[str] = field(default_factory=list)
    duree_secondes: float = 0.0


def _formulaire_fonds_depuis_profil(prof: FondsProfil) -> FormulaireFonds:
    """Convertit `FondsProfil` (None pour absent) en `FormulaireFonds`
    (chaîne vide pour absent). Les deux modèles ont les mêmes champs ;
    on s'appuie sur model_dump pour rester cohérent en cas d'évolution."""
    data = {k: (v if v is not None else "") for k, v in prof.model_dump().items()}
    return FormulaireFonds.model_validate(data)


def _appliquer_overrides_miroir(
    base: FormulaireCollection, overrides: CollectionMiroirProfil
) -> FormulaireCollection:
    """Applique les champs renseignés du profil sur le formulaire de base.

    `model_validate` re-déclenche les validateurs de `FormulaireCollection`
    (notamment celui de `phase` qui rejette les valeurs hors enum) — pas
    besoin de pré-valider côté importer.
    """
    data = base.model_dump()
    for nom, val in overrides.model_dump().items():
        if val is None:
            continue
        data[nom] = val
    return FormulaireCollection.model_validate(data)


def _personnaliser_miroir(
    db: Session,
    miroir: Collection,
    overrides: CollectionMiroirProfil,
    modifie_par: str | None,
) -> None:
    base = formulaire_depuis_collection(miroir)
    nouveau = _appliquer_overrides_miroir(base, overrides)
    modifier_collection(db, miroir.id, nouveau, modifie_par=modifie_par)


def _construire_formulaire_item(
    prep: ItemPrepare,
    fonds_id: int,
    valeurs_par_defaut: dict[str, Any],
) -> FormulaireItem:
    """Convertit un `ItemPrepare` en `FormulaireItem`.

    `valeurs_par_defaut` complète les colonnes absentes (langue,
    etat_catalogage, etc.) sans écraser ce qui vient du tableur.
    Les métadonnées étendues (clé `metadonnees.X` du mapping) sont
    fusionnées avec hiérarchie/typologie issues des décompositions.
    """
    champs = dict(prep.champs_colonne)
    # Compléter avec les défauts du profil sans écraser les valeurs
    # explicitement renseignées (y compris None, qui peut être une
    # absence intentionnelle si l'utilisateur a mappé une colonne).
    for nom, val in valeurs_par_defaut.items():
        if nom not in champs:
            champs[nom] = val

    metadonnees = dict(prep.metadonnees)
    if prep.hierarchie:
        metadonnees["hierarchie"] = prep.hierarchie
    if prep.typologie:
        metadonnees["typologie"] = prep.typologie

    # Conversion auto des libellés type COAR textuels (`journal`,
    # `périodique`, …) en URI canonique. Si la valeur n'est pas dans
    # la table d'alias, on garde le texte brut — l'utilisateur peut
    # éditer via inline ou en mode avancé.
    type_coar_brut = champs.get("type_coar") or ""
    from archives_tool.api.services.vocabulaires import normaliser_type_coar

    type_coar = normaliser_type_coar(type_coar_brut) or type_coar_brut

    return FormulaireItem(
        cote=champs.get("cote") or prep.cote,
        titre=champs.get("titre") or "",
        fonds_id=fonds_id,
        description=champs.get("description") or "",
        notes_internes=champs.get("notes_internes") or "",
        type_coar=type_coar,
        langue=champs.get("langue") or "",
        date=champs.get("date") or "",
        annee=_int_ou_none(champs.get("annee")),
        numero=champs.get("numero") or "",
        numero_tri=_int_ou_none(champs.get("numero_tri")),
        etat_catalogage=champs.get("etat_catalogage") or EtatCatalogage.BROUILLON.value,
        metadonnees=metadonnees,
        doi_nakala=champs.get("doi_nakala") or "",
        doi_collection_nakala=champs.get("doi_collection_nakala") or "",
    )


def _int_ou_none(valeur: Any) -> int | None:
    """Coerce une valeur lue en str depuis un tableur en int, ou None.
    Les chaînes vides et les valeurs déjà-None deviennent None."""
    if valeur is None or valeur == "":
        return None
    if isinstance(valeur, int):
        return valeur
    try:
        return int(str(valeur).strip())
    except (ValueError, TypeError):
        return None


def _ordres_depuis_nom(
    fichiers: list[FichierPrepare],
    regex: str,
    cote: str,
    rapport: RapportImport,
) -> list[int] | None:
    """Extrait un ordre par fichier depuis `nom_fichier` via regex.

    Le groupe 1 de la regex doit capturer un entier (ex. `001` dans
    `xxx_001.tif` avec `_(\\d+)\\.[^.]+$`).

    Retourne None si au moins un fichier ne matche pas, si une valeur
    n'est pas un entier, ou si les valeurs ne sont pas uniques —
    caller retombe alors sur ordre séquentiel. Émet un warning dans
    `rapport.warnings` dans tous les cas d'échec.
    """
    pattern = re.compile(regex)
    extraits: list[int] = []
    for f in fichiers:
        m = pattern.search(f.nom_fichier)
        if m is None or not m.groups():
            rapport.warnings.append(
                f"Cote {cote}: nom {f.nom_fichier!r} ne matche pas "
                f"ordre_depuis_nom={regex!r}, ordre séquentiel utilisé."
            )
            return None
        try:
            extraits.append(int(m.group(1)))
        except (ValueError, TypeError):
            rapport.warnings.append(
                f"Cote {cote}: ordre extrait de {f.nom_fichier!r} non entier "
                f"({m.group(1)!r}), ordre séquentiel utilisé."
            )
            return None
    if len(set(extraits)) != len(extraits):
        rapport.warnings.append(
            f"Cote {cote}: ordres extraits non uniques via ordre_depuis_nom, "
            f"ordre séquentiel utilisé."
        )
        return None
    return extraits


def _reindexer_fichiers(
    fichiers: list[FichierPrepare],
    cote: str,
    profil: Profil,
    rapport: RapportImport,
) -> None:
    """Pose l'ordre final de chaque `FichierPrepare` d'un même item.

    Si `profil.ordre_depuis_nom` est posé ET que tous les noms matchent
    la regex avec des entiers uniques, sort les fichiers par ordre
    extrait. Sinon réindexe séquentiellement (1..N) dans l'ordre
    d'apparition courant.
    """
    if profil.ordre_depuis_nom:
        extraits = _ordres_depuis_nom(fichiers, profil.ordre_depuis_nom, cote, rapport)
        if extraits is not None:
            for f, o in zip(fichiers, extraits):
                f.ordre = o
            fichiers.sort(key=lambda f: f.ordre)
            return
    for i, f in enumerate(fichiers):
        f.ordre = i + 1


def _grouper_par_cote(
    items_prep: list[tuple[ItemPrepare, list[FichierPrepare]]],
    rapport: RapportImport,
    profil: Profil,
) -> list[tuple[ItemPrepare, list[FichierPrepare]]]:
    """Fusionne les lignes partageant la même cote (granularité fichier).

    Première valeur non-None retenue par champ ; divergences → warning
    individuel (rétro-compat) **et** agrégation dans
    `rapport.divergences_aggregees` (V0.9.2-import T6 : éviter qu'une
    colonne par-fichier mal mappée en niveau item produise 44k lignes
    de bruit dans le rapport).

    Fichiers concaténés dans l'ordre d'apparition.
    """
    groupes: dict[str, tuple[ItemPrepare, list[FichierPrepare]]] = {}
    # Agrégat des divergences pendant la fusion : clef (niveau, champ).
    agreg: dict[tuple[str, str], dict[str, Any]] = {}
    for item, fichiers in items_prep:
        if item.cote in groupes:
            base, fichiers_base = groupes[item.cote]
            for cle, val in item.champs_colonne.items():
                if val is None:
                    continue
                ancienne = base.champs_colonne.get(cle)
                if ancienne is None:
                    base.champs_colonne[cle] = val
                elif ancienne != val:
                    rapport.warnings.append(
                        f"Cote {item.cote}: {MARQUEUR_WARNING_DIVERGENCE}"
                        f"{cle!r} entre lignes "
                        f"(garde {ancienne!r}, ignore {val!r})."
                    )
                    _enregistrer_divergence_agreg(
                        agreg, "item", cle, item.cote, ancienne, val
                    )
            for cle, val in item.metadonnees.items():
                if val is None:
                    continue
                ancienne = base.metadonnees.get(cle)
                if ancienne is None:
                    base.metadonnees[cle] = val
                elif ancienne != val:
                    rapport.warnings.append(
                        f"Cote {item.cote}: {MARQUEUR_WARNING_DIVERGENCE}"
                        f"metadonnees.{cle} "
                        f"(garde {ancienne!r}, ignore {val!r})."
                    )
                    _enregistrer_divergence_agreg(
                        agreg, "metadonnees", cle, item.cote, ancienne, val
                    )
            fichiers_base.extend(fichiers)
        else:
            groupes[item.cote] = (item, list(fichiers))
    resultats = []
    for cote, (item, fichiers) in groupes.items():
        _reindexer_fichiers(fichiers, cote, profil, rapport)
        resultats.append((item, fichiers))

    # Convertir l'agrégat en liste de DivergenceAgreg, triée par
    # nb_divergences décroissant pour mettre les plus bruyantes en
    # tête du rendu (les colonnes vraiment problématiques).
    for (niveau, champ), data in agreg.items():
        rapport.divergences_aggregees.append(
            DivergenceAgreg(
                champ=champ,
                niveau=niveau,
                nb_cotes_affectees=len(data["cotes"]),
                nb_divergences=data["nb"],
                exemple_cote=data["exemple_cote"],
                exemples_valeurs=data["exemples"],
            )
        )
    rapport.divergences_aggregees.sort(key=lambda d: d.nb_divergences, reverse=True)
    return resultats


def _enregistrer_divergence_agreg(
    agreg: dict[tuple[str, str], dict[str, Any]],
    niveau: str,
    champ: str,
    cote: str,
    ancienne: Any,
    val: Any,
) -> None:
    """Accumule une divergence dans le dict d'agrégation par (niveau, champ).

    Garde un set des cotes touchées (pour le compte distinct), le total
    des divergences, et jusqu'à 3 valeurs distinctes vues pour
    illustrer (`ancienne` la première fois, puis chaque `val` nouvelle).
    """
    cle = (niveau, champ)
    if cle not in agreg:
        agreg[cle] = {
            "cotes": set(),
            "nb": 0,
            "exemple_cote": cote,
            "exemples": [],
        }
    d = agreg[cle]
    d["cotes"].add(cote)
    d["nb"] += 1
    for v in (ancienne, val):
        s = str(v)
        if s not in d["exemples"] and len(d["exemples"]) < 3:
            d["exemples"].append(s)


def _cle_identite_fichier(
    racine: str | None,
    chemin_relatif: str | None,
    iiif_url_nakala: str | None,
    hash_sha256: str | None,
) -> tuple:
    """Clé d'identité d'un fichier pour la déduplication.

    Un fichier disque s'identifie par (racine, chemin_relatif) ; un
    fichier Nakala-only par son URL IIIF ; à défaut par son hash.
    """
    if chemin_relatif:
        return ("disque", racine, chemin_relatif)
    if iiif_url_nakala:
        return ("nakala", iiif_url_nakala)
    return ("hash", hash_sha256)


def _ecrire_fichiers(
    item: Item,
    fichiers_prep: list[FichierPrepare],
    session: Session,
    rapport: RapportImport,
) -> None:
    """Crée les Fichier rattachés à l'item (couche ORM directe).

    Pas de service `creer_fichier` : le besoin est trop simple (pas
    de validation métier complexe) et le journalisme se fait au niveau
    OperationImport pour l'import.
    """
    if not fichiers_prep:
        return
    existants = {
        _cle_identite_fichier(
            f.racine, f.chemin_relatif, f.iiif_url_nakala, f.hash_sha256
        )
        for f in item.fichiers
    }
    ordres_utilises = {f.ordre for f in item.fichiers}
    prochain_ordre = max(ordres_utilises, default=0) + 1

    for prep in fichiers_prep:
        # Le modèle Fichier exige au moins une source (chemin local ou
        # URL Nakala). Une ligne sans l'une ni l'autre est inexploitable.
        if not prep.chemin_relatif and not prep.iiif_url_nakala:
            rapport.warnings.append(
                f"Fichier « {prep.nom_fichier} » ignoré : ni chemin "
                "disque ni URL Nakala."
            )
            continue
        cle = _cle_identite_fichier(
            prep.racine,
            prep.chemin_relatif,
            prep.iiif_url_nakala,
            prep.hash_sha256,
        )
        if cle in existants:
            rapport.fichiers_deja_connus += 1
            continue
        existants.add(cle)
        ordre = prep.ordre if prep.ordre not in ordres_utilises else prochain_ordre
        ordres_utilises.add(ordre)
        if ordre >= prochain_ordre:
            prochain_ordre = ordre + 1
        fichier = Fichier(
            item_id=item.id,
            racine=prep.racine,
            chemin_relatif=prep.chemin_relatif,
            iiif_url_nakala=prep.iiif_url_nakala,
            nom_fichier=prep.nom_fichier,
            hash_sha256=prep.hash_sha256,
            taille_octets=prep.taille_octets,
            format=prep.format,
            ordre=ordre,
            metadonnees=prep.metadonnees,
        )
        if prep.type_page:
            fichier.type_page = prep.type_page
        session.add(fichier)
        rapport.fichiers_ajoutes += 1


#: Slugs de `fichier.metadonnees.<X>` qui désignent une URL distante
#: pouvant servir de source primaire si aucune n'a été explicitement
#: mappée sur `fichier.iiif_url_nakala`. Ordre = préférence :
#: 1) vrais IIIF (info.json compatible) — chargement réussi en visionneuse ;
#: 2) `data_url` (download binaire) — universel, fallback HTML mais
#:    l'URL est utilisable pour télécharger ;
#: 3) embed (iframe HTML), preview/thumb (JPEG) — fallback HTML pour OSD,
#:    mais préserve l'info en base.
#:
#: Sert dans `_fichier_depuis_colonnes` pour qu'un Fichier issu d'un
#: tableur Nakala ne soit pas silencieusement rejeté par `_ecrire_fichiers`
#: (CHECK SQL exige au moins une source) quand le mode simple a poussé
#: toutes ces colonnes en `fichier.metadonnees.<slug>` sans en élire
#: une comme source primaire.
_SLUGS_URL_PROMUS_SOURCE: tuple[str, ...] = (
    "iiif",
    "iiif_url",
    "iiif_url_nakala",
    "info_json",
    "data_url",
    "url_data",
    "embed_url",
    "url_embed",
    "preview_url",
    "url_preview",
    "thumb",
    "thumbnail",
)


#: Alias pour les tests existants. La fonction vit maintenant dans
#: `files/nakala.py` pour pouvoir aussi servir côté affichage
#: (cf. `services/sources_image.py`).
_normaliser_url_nakala_vers_iiif = vers_iiif_info_json


def _promouvoir_url_source(meta: dict[str, Any]) -> tuple[str, str] | None:
    """Cherche une URL plausible dans `meta` pour servir de source
    primaire au Fichier. Retourne `(url_brute, slug_source)` du premier
    candidat selon l'ordre de :data:`_SLUGS_URL_PROMUS_SOURCE`, ou
    `None` si rien.

    Garde sur la forme : on n'accepte que des chaînes commençant par
    `http://` ou `https://`. Sans cette garde, un mapping bizarre
    (ex. `fichier.metadonnees.thumb` pointant sur une colonne texte
    libre) promouvrait silencieusement un commentaire en
    `iiif_url_nakala` — l'utilisateur verrait un Fichier avec une
    source absurde, sans signal d'alerte.

    L'URL retournée est BRUTE — la normalisation Nakala vers IIIF
    info.json est appliquée par le caller selon l'extension du fichier
    (cf. `_fichier_depuis_colonnes`). Sinon un PDF Nakala se
    verrait transformé en URL `info.json` qui retournerait 404.

    Le slug retourné sert au warning informatif agrégé dans
    `_warnings_promotion_url` (Trou #1 V0.9.2-import).
    """
    for slug in _SLUGS_URL_PROMUS_SOURCE:
        valeur = meta.get(slug)
        if not isinstance(valeur, str):
            continue
        candidat = valeur.strip()
        if candidat.startswith(("http://", "https://")):
            return candidat, slug
    return None


def _fichier_depuis_colonnes(prep: ItemPrepare, ordre: int) -> FichierPrepare:
    """Construit un `FichierPrepare` depuis les colonnes `fichier.*`
    d'une ligne (granularité fichier, import d'un tableur où l'info
    fichier vit dans les colonnes — typiquement un export Nakala).

    Le fichier n'a pas de source disque : il est identifié par son
    URL Nakala. `ordre` est provisoire — `_grouper_par_cote` le
    réindexe par ordre d'apparition dans le groupe.

    Les colonnes `fichier.metadonnees.X` du mapping arrivent ici
    via `prep.champs_fichier_metadonnees` et sont copiées telles
    quelles dans `FichierPrepare.metadonnees` (les `None` sont
    filtrés — inutile de polluer le JSON avec des absences).

    Si aucune source n'est mappée (`fichier.iiif_url_nakala` absent),
    on promeut automatiquement la première URL plausible trouvée dans
    `fichier.metadonnees.<X>` vers `iiif_url_nakala` — sinon le
    CHECK SQL `ck_fichier_source_au_moins_une` rejetterait la ligne
    et `_ecrire_fichiers` la jetterait silencieusement. Cas typique :
    mode simple sur un export Nakala où les URLs (embed_url, data_url,
    preview_url, thumb) ont été slug-promues en `fichier.metadonnees.*`
    sans qu'aucune ne soit élue comme source primaire.
    """
    cf = prep.champs_fichier
    nom = cf.get("nom_fichier") or f"{prep.cote}-{ordre:04d}"
    meta = {
        k: v for k, v in prep.champs_fichier_metadonnees.items() if v is not None
    } or None
    iiif_url = cf.get("iiif_url_nakala") or None
    url_promue_depuis: str | None = None
    if iiif_url is None and meta:
        promotion = _promouvoir_url_source(meta)
        if promotion is not None:
            url_brute, url_promue_depuis = promotion
            # Normalisation Nakala → IIIF info.json uniquement si
            # l'extension du nom de fichier est une image (Nakala
            # n'expose IIIF que pour les images). Pour PDF/vidéo/etc.
            # on garde l'URL data brute — l'utilisateur voit l'origine
            # exacte et le viewer OSD fait fallback HTML.
            if _est_extension_image_iiif(str(nom)):
                iiif_url = _normaliser_url_nakala_vers_iiif(url_brute)
            else:
                iiif_url = url_brute
    return FichierPrepare(
        nom_fichier=str(nom),
        ordre=ordre,
        hash_sha256=(cf.get("hash_sha256") or None),
        iiif_url_nakala=iiif_url,
        type_page=(cf.get("type_page") or None),
        metadonnees=meta,
        url_promue_depuis=url_promue_depuis,
    )


def _a_des_colonnes_fichier(prep: ItemPrepare) -> bool:
    """Vrai si la ligne porte au moins une valeur de colonne `fichier.*`
    ou `fichier.metadonnees.*`."""
    return any(v for v in prep.champs_fichier.values()) or any(
        v for v in prep.champs_fichier_metadonnees.values()
    )


def _preparer_lignes(
    profil: Profil,
    chemin_profil: Path,
    config: ConfigLocale,
    *,
    dry_run: bool,
    rapport: RapportImport,
) -> list[tuple[ItemPrepare, list[FichierPrepare]]]:
    """Lit le tableur et résout les fichiers, sans toucher la base.

    Cette étape est commune à dry-run et mode réel — c'est le point
    où l'on peut détecter les erreurs de mapping ou de motif fichiers
    avant toute écriture.
    """
    lignes = lire_tableur(profil, chemin_profil)
    items_et_fichiers: list[tuple[ItemPrepare, list[FichierPrepare]]] = []
    for idx, ligne in enumerate(lignes):
        numero_ligne = idx + profil.tableur.ligne_entete + 1  # 1-indexé
        try:
            prep = transformer_ligne(ligne, numero_ligne, profil)
        except ValueError as e:
            rapport.erreurs.append(f"Ligne {numero_ligne}: {e}")
            continue
        if prep is None:
            rapport.lignes_ignorees.append(
                (numero_ligne, "ligne vide ou sans cote (ignorée)")
            )
            continue
        if _a_des_colonnes_fichier(prep):
            # Le fichier est décrit par les colonnes `fichier.*` de la
            # ligne — pas de résolution disque.
            fichiers = [_fichier_depuis_colonnes(prep, numero_ligne)]
        else:
            try:
                fichiers = resoudre_fichiers_pour_item(
                    prep, profil, config, avec_hash=not dry_run
                )
            except Exception as e:  # noqa: BLE001 — résolveur a plusieurs erreurs typées
                rapport.erreurs.append(
                    f"Ligne {numero_ligne}: résolution fichiers : {e}"
                )
                continue
        items_et_fichiers.append((prep, fichiers))

    if profil.granularite_source == "fichier":
        items_et_fichiers = _grouper_par_cote(items_et_fichiers, rapport, profil)
    _warnings_promotion_url(items_et_fichiers, rapport)
    return items_et_fichiers


def _warnings_promotion_url(
    items_et_fichiers: list[tuple[ItemPrepare, list[FichierPrepare]]],
    rapport: RapportImport,
) -> None:
    """Émet un warning agrégé par slug si Bug A a promu des URLs depuis
    `fichier.metadonnees.*` vers `iiif_url_nakala` faute de mapping
    explicite (Trou #1 V0.9.2-import).

    Une seule ligne par slug source — sinon sur un export Nakala avec
    7k+ scans on inonderait le rapport. L'utilisateur sait à quoi
    s'attendre côté visionneuse (l'URL n'est probablement pas un
    info.json IIIF, le viewer fera fallback HTML).
    """
    par_slug: dict[str, int] = {}
    for _, fichiers in items_et_fichiers:
        for f in fichiers:
            if f.url_promue_depuis is not None:
                par_slug[f.url_promue_depuis] = par_slug.get(f.url_promue_depuis, 0) + 1
    for slug, nb in sorted(par_slug.items()):
        rapport.warnings.append(
            f"{nb} fichier(s) : URL promue depuis `fichier.metadonnees.{slug}` "
            "vers `iiif_url_nakala` (faute de mapping explicite). Si la "
            "visionneuse n'affiche pas correctement les scans, passer en "
            "mode avancé et mapper la bonne colonne sur "
            "`fichier.iiif_url_nakala`."
        )


def _executer_dry_run(
    profil: Profil,
    cible: CibleImport,
    items_et_fichiers: list[tuple[ItemPrepare, list[FichierPrepare]]],
    rapport: RapportImport,
) -> None:
    """Simule l'import sans écriture en base.

    Valide chaque FormulaireItem produit + compte les fichiers qui
    seraient liés. Ni le fonds ni la collection cible ne sont créés :
    on rapporte leur cote et s'ils seraient créés.
    """
    rapport.miroir_personnalisee = profil.collection_miroir is not None
    if cible.fonds is not None:
        rapport.fonds_id = cible.fonds.id
        miroir = cible.fonds.collection_miroir
        rapport.miroir_id = miroir.id if miroir is not None else None
    if cible.collection is not None:
        rapport.collection_id = cible.collection.id

    for prep, fichiers in items_et_fichiers:
        try:
            # fonds_id factice : la validation Pydantic ne le vérifie
            # pas plus loin (le service ferait l'existence check).
            _construire_formulaire_item(
                prep, fonds_id=1, valeurs_par_defaut=profil.valeurs_par_defaut
            )
        except ValueError as e:
            rapport.erreurs.append(f"Item {prep.cote}: {e}")
            continue
        rapport.items_crees += 1
        # Ne compter que les fichiers réellement écrits par
        # `_ecrire_fichiers` — un fichier sans source (ni chemin ni
        # URL Nakala) y est écarté, le dry-run doit l'être aussi.
        rapport.fichiers_ajoutes += sum(
            1 for f in fichiers if f.chemin_relatif or f.iiif_url_nakala
        )


def _executer_reel(
    profil: Profil,
    cible: CibleImport,
    items_et_fichiers: list[tuple[ItemPrepare, list[FichierPrepare]]],
    session: Session,
    cree_par: str | None,
    rapport: RapportImport,
) -> None:
    """Exécute l'import effectivement en base.

    Note : `creer_fonds` et `creer_item` commitent à chaque appel. Si
    une erreur survient en cours d'import, les entités déjà créées
    restent en base — l'utilisateur peut supprimer le fonds via la
    CLI `collections supprimer` (miroir gérée par le fonds).
    """
    if cible.fonds is None:
        assert profil.fonds is not None
        formulaire_fonds = _formulaire_fonds_depuis_profil(profil.fonds)
        fonds = creer_fonds(session, formulaire_fonds, cree_par=cree_par)
    else:
        fonds = cible.fonds
    rapport.fonds_id = fonds.id
    rapport.fonds_cote = fonds.cote

    miroir = fonds.collection_miroir
    if miroir is None:
        # Anomalie : `creer_fonds` doit toujours créer la miroir.
        rapport.erreurs.append(
            f"Fonds {fonds.cote} sans miroir — anomalie d'intégrité."
        )
        return
    rapport.miroir_id = miroir.id

    if profil.collection_miroir is not None:
        try:
            _personnaliser_miroir(session, miroir, profil.collection_miroir, cree_par)
            rapport.miroir_personnalisee = True
        except ValueError as e:
            rapport.erreurs.append(f"Personnalisation miroir : {e}")
            return

    collection = _collection_cible(session, cible, fonds, cree_par, rapport)
    if rapport.erreurs:
        return

    dois_collection_vus: set[str] = set()
    ids_crees: list[int] = []
    for prep, fichiers in items_et_fichiers:
        try:
            formulaire_item = _construire_formulaire_item(
                prep, fonds_id=fonds.id, valeurs_par_defaut=profil.valeurs_par_defaut
            )
        except ValueError as e:
            rapport.erreurs.append(f"Item {prep.cote}: {e}")
            continue
        try:
            item = creer_item(session, formulaire_item, cree_par=cree_par)
        except ItemInvalide as e:
            rapport.erreurs.append(f"Item {prep.cote} invalide : {e.erreurs}")
            continue
        rapport.items_crees += 1
        ids_crees.append(item.id)
        _ecrire_fichiers(item, fichiers, session, rapport)
        if item.doi_collection_nakala:
            dois_collection_vus.add(item.doi_collection_nakala)

    if collection is not None:
        ajouter_items_a_collection(
            session, collection.id, ids_crees, ajoute_par=cree_par
        )

    # Le DOI commun ne va qu'à une collection née de cet import : la
    # cible créée, sinon la miroir d'un fonds créé. Une collection
    # existante contient d'autres items que ceux-ci.
    if collection is not None and rapport.collection_creee:
        _propager_doi_collection(session, collection, dois_collection_vus, rapport)
    elif collection is None and rapport.fonds_cree:
        _propager_doi_collection(session, miroir, dois_collection_vus, rapport)


def _collection_cible(
    session: Session,
    cible: CibleImport,
    fonds: Fonds,
    cree_par: str | None,
    rapport: RapportImport,
) -> Collection | None:
    """La collection cible, créée si elle manque ; None sans cible."""
    if cible.collection_cote is None:
        return None
    if cible.collection is not None:
        rapport.collection_id = cible.collection.id
        return cible.collection
    formulaire = FormulaireCollection(
        cote=cible.collection_cote,
        titre=cible.collection_titre or "",
        description=cible.collection_description or "",
        fonds_id=fonds.id,
        parent_id=cible.parent.id if cible.parent is not None else None,
    )
    try:
        collection = creer_collection_libre(session, formulaire, cree_par=cree_par)
    except CollectionInvalide as e:
        rapport.erreurs.append(f"Collection {cible.collection_cote} : {e}")
        return None
    rapport.collection_id = collection.id
    rapport.collection_creee = True
    return collection


def _propager_doi_collection(
    session: Session,
    collection: Collection,
    dois_collection_vus: set[str],
    rapport: RapportImport,
) -> None:
    """Si tous les items créés partagent un seul `doi_collection_nakala`
    (cas typique : tous les items d'un fonds Nakala pointent sur la
    même collection Nakala), propage cette valeur sur
    `collection.doi_nakala`. Sinon (valeurs multiples ou aucune), pas
    de propagation.

    Ne touche pas si la collection a déjà un DOI (posé via le profil
    `collection_miroir.doi_nakala` ou existant) — le choix utilisateur
    prime.

    `Collection.doi_nakala` est UNIQUE en SQL : si la valeur est déjà
    prise par une autre collection, on swallow l'IntegrityError et on
    émet juste un warning (l'item garde sa valeur, juste pas
    propagée sur la collection).
    """
    from sqlalchemy.exc import IntegrityError

    if collection.doi_nakala:
        return
    if len(dois_collection_vus) != 1:
        return
    doi = dois_collection_vus.pop()
    collection.doi_nakala = doi
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        rapport.warnings.append(
            f"DOI collection {doi!r} déjà utilisé par une autre collection "
            f"— pas propagé sur la collection {collection.cote} (les items le gardent en "
            "`doi_collection_nakala`)."
        )


def _resoudre_cible(
    profil: Profil, session: Session, rapport: RapportImport
) -> CibleImport:
    """Résout la cible et remplit ce que le rapport en dit dès avant
    l'écriture (cotes, créations prévues, avertissements)."""
    cible, erreurs = resoudre_cible_profil(session, profil)
    rapport.erreurs.extend(erreurs)
    rapport.fonds_cote = cible.fonds_cote
    rapport.fonds_cree = cible.fonds_a_creer
    rapport.collection_cote = cible.collection_cote
    rapport.collection_creee = cible.collection_a_creer
    if cible.collection is not None and cible.collection.nakala_modifiable is False:
        rapport.warnings.append(
            f"La collection {cible.collection.cote} est une collection Nakala "
            "d'un autre déposant : les items y sont rangés en local, le "
            "dépôt ne pourra pas les y ranger sur Nakala."
        )
    return cible


def importer(
    profil: Profil,
    chemin_profil: Path,
    session: Session,
    config: ConfigLocale,
    dry_run: bool = True,
    cree_par: str | None = None,
) -> RapportImport:
    """Exécute l'import complet et retourne un `RapportImport`."""
    debut = time.monotonic()
    rapport = RapportImport(dry_run=dry_run)

    try:
        cible = _resoudre_cible(profil, session, rapport)
        if rapport.erreurs and not dry_run:
            rapport.duree_secondes = time.monotonic() - debut
            return rapport

        items_et_fichiers = _preparer_lignes(
            profil, chemin_profil, config, dry_run=dry_run, rapport=rapport
        )
        if cible.fonds is not None:
            prises = cotes_deja_prises(
                session, cible.fonds, (prep.cote for prep, _ in items_et_fichiers)
            )
            if prises:
                rapport.erreurs.append(message_cotes_prises(cible.fonds_cote, prises))

        # Si erreurs avant écriture en mode réel, on s'arrête.
        if rapport.erreurs and not dry_run:
            rapport.duree_secondes = time.monotonic() - debut
            return rapport

        if dry_run:
            _executer_dry_run(profil, cible, items_et_fichiers, rapport)
        else:
            _executer_reel(profil, cible, items_et_fichiers, session, cree_par, rapport)
            if not rapport.erreurs:
                rapport.batch_id = str(uuid.uuid4())
                journal = OperationImport(
                    batch_id=rapport.batch_id,
                    profil_chemin=str(chemin_profil),
                    collection_id=rapport.collection_id or rapport.miroir_id,
                    items_crees=rapport.items_crees,
                    items_mis_a_jour=rapport.items_mis_a_jour,
                    items_inchanges=rapport.items_inchanges,
                    fichiers_ajoutes=rapport.fichiers_ajoutes,
                    execute_par=cree_par,
                    rapport_json=json.dumps(asdict(rapport), ensure_ascii=False),
                )
                session.add(journal)
                session.commit()
    except FondsInvalide as e:
        rapport.erreurs.append(f"Fonds invalide : {e.erreurs}")
        session.rollback()
    except Exception as e:  # noqa: BLE001 — fail-safe pour ne pas perdre le rapport
        session.rollback()
        rapport.erreurs.append(f"Erreur fatale : {e}")

    rapport.duree_secondes = time.monotonic() - debut
    return rapport
