"""Lecture d'un tableur (CSV, xlsx, xls ou ods) selon un profil d'import.

Retourne une liste de dictionnaires `{nom_colonne: valeur}`. Les
valeurs sont déjà normalisées :
- chaînes strip + NFC ;
- sentinelles de `profil.tableur.valeurs_nulles` → `None` ;
- cellules vides, cellules d'erreur Excel et valeurs de
  :data:`_VALEURS_NA_HERITEES` → `None`.

Les types ne sont pas inférés : toutes les cellules sont lues comme
du texte pour préserver les dates archivistiques incertaines
(« s.d. », « vers 1923 ») telles quelles. Le mapping en aval se
chargera de l'interprétation.

Lecture par le module `csv`, openpyxl, xlrd (`.xls`, TRA-1) et la
bibliothèque standard (`.ods` : zip + XML) ; pandas retiré par REF-2. Le
lecteur reproduit les conventions de pandas sur lesquelles reposent
les imports existants (noms `Unnamed: N`, suffixes `.1`, valeurs NA,
rendu texte des nombres Excel) ; elles sont nommées ici pour pouvoir
être revues en connaissance de cause.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from archives_tool.profils.generateur import PATTERN_COTE
from archives_tool.profils.schema import Profil


class LectureTableurErreur(Exception):
    """Erreur de lecture du tableur (fichier absent, feuille manquante, ...)."""


# Extensions de tableur reconnues par le lecteur.
EXTENSIONS_TABLEUR: frozenset[str] = frozenset(
    {".xlsx", ".xls", ".ods", ".csv", ".tsv"}
)

#: Taille maximale du `content.xml` d'un `.ods`, décompressé (garde contre
#: une archive piégée).
_TAILLE_MAX_CONTENU_ODS = 200 * 1024 * 1024
#: Largeur maximale d'une ligne d'`.ods` : les cellules vides répétées en
#: fin de ligne (`number-columns-repeated` = 16 384) ne sont pas dépliées.
_LARGEUR_MAX_ODS = 1024

# Valeurs brutes lues comme nulles avant toute normalisation, héritées
# de la liste par défaut de pandas (`keep_default_na`) que le lecteur
# appliquait jusqu'à REF-2. Comparées à la valeur brute, avant strip :
# « NA » est nul, « NA » entouré d'espaces ne l'est pas.
_VALEURS_NA_HERITEES: frozenset[str] = frozenset(
    {
        "",
        "#N/A",
        "#N/A N/A",
        "#NA",
        "-1.#IND",
        "-1.#QNAN",
        "-NaN",
        "-nan",
        "1.#IND",
        "1.#QNAN",
        "<NA>",
        "N/A",
        "NA",
        "NULL",
        "NaN",
        "None",
        "n/a",
        "nan",
        "null",
    }
)

# Sentinelles nulles par défaut, utilisées par l'analyse de colonnes
# avant que le profil n'existe (l'assistant n'a pas encore la liste
# `valeurs_nulles` du profil cible). Mêmes valeurs que le défaut du
# schéma Profil (`TableurConfig.valeurs_nulles`), en case-insensible.
_VALEURS_NULLES_DEFAUT: frozenset[str] = frozenset({"", "none", "n/a", "s.d.", "nan"})

# Nombre max de lignes lues pour l'analyse d'échantillonnage. Au-delà,
# les stats reflètent un échantillon, pas le total — acceptable pour
# l'usage (donner un aperçu de chaque colonne à l'utilisateur).
N_LIGNES_ECHANTILLON_MAX = 5000

# Pattern nom de colonne candidate à être la cote (utilisé pour la
# classification par-item / par-fichier de V0.9.2-import #1). Importé
# de `profils.generateur` pour éviter le drift entre la détection
# structurante (proposer_mapping) et le fallback de classif —
# centralisation T3 de la passe « trous documentés » V0.9.x.
_PATTERN_COTE_CANDIDATE = PATTERN_COTE

# Patterns à exclure du fallback « première colonne 100 % unique » de
# `_identifier_colonne_cote`. Sans cette exclusion, un tableur où
# `filename` (typiquement 100 % unique) précéderait la vraie cote
# verrait `filename` pris pour cote — et la classif de toutes les
# autres colonnes basculerait en erreur (la moitié des colonnes
# par-item sortirait `par-fichier` parce que les groupes de filename
# n'ont qu'une ligne chacun).
#
# Patterns alignés sur `profils.generateur._HEURISTIQUES` (champs fichier
# dédiés) + `_HEURISTIQUES_FICHIER_META` (URLs Nakala par-page). Test
# d'usage sur PF (2026-05-23) a révélé que `data_url`/`preview_url`/etc.
# étaient pris pour cote à la place de `Nouvelle cote` (dupliquée sur
# tous les scans, donc pas 100 % unique au global) — d'où ajout de
# ces patterns ici.
_PATTERNS_COTE_EXCLUS_DU_FALLBACK: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^filename$|^file_?name$|^nom_fichier$|^fichier$|^file$|^name$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^hash$|^sha$|^sha256$|^hash_?sha256$|^checksum$|^empreinte$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^iiif$|^iiif_url$|^iiif_url_nakala$|^info\.json$|^info_json$",
        re.IGNORECASE,
    ),
    re.compile(r"^doi$|^doi_item$|^doi_collection$", re.IGNORECASE),
    # URLs Nakala par-page (data_url = URL du fichier, preview_url =
    # vignette, embed_url = lecteur intégré, thumb = miniature).
    # Toujours 100 % uniques sur un export Nakala typique.
    re.compile(
        r"^data_url$|^embed_url$|^preview_url$|^thumb$|^thumbnail$",
        re.IGNORECASE,
    ),
)

# Seuils de classification d'une colonne en par-item / par-fichier
# (V0.9.2-import #1). Pour chaque groupe (= ensemble des lignes d'une
# même cote) on compte le nb de valeurs distinctes dans la colonne.
# Au-delà du seuil par-item, on considère la colonne comme stable au
# sein d'un item (donc métadonnée d'item). Au-delà du seuil par-fichier,
# on considère qu'elle varie au sein d'une cote (donc propre au scan).
_SEUIL_PAR_ITEM = 0.90
_SEUIL_PAR_FICHIER = 0.50

# Une grille : lignes de cellules brutes. `""` = cellule vide, `None` =
# cellule d'erreur Excel (#N/A, #DIV/0!…), lue comme nulle.
Grille = list[list[str | None]]


# ---------------------------------------------------------------------------
# Lecture brute : fichier → grille
# ---------------------------------------------------------------------------


def _verifier_fichier(chemin: Path) -> str:
    """Contrôle extension et présence ; renvoie l'extension en minuscules."""
    ext = chemin.suffix.lower()
    if ext not in EXTENSIONS_TABLEUR:
        raise LectureTableurErreur(f"Extension non supportée : {ext!r}.")
    if not chemin.is_file():
        raise LectureTableurErreur(f"Fichier tableur introuvable : {chemin}")
    return ext


def _cellule_excel(cellule: Any) -> str | None:
    """Rendu texte d'une cellule openpyxl, tel que pandas le produisait.

    Les nombres entiers stockés en flottant perdent leur `.0` (1.0 → « 1 »),
    les dates s'écrivent `AAAA-MM-JJ HH:MM:SS`, les booléens `True`/`False`.
    """
    valeur = cellule.value
    if valeur is None:
        return ""
    if cellule.data_type == "e":
        return None
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur))
    return str(valeur)


def _grille_xlsx(chemin: Path, feuille: str | None, nb_lignes: int | None) -> Grille:
    """Lit au plus `nb_lignes` lignes de la feuille (la première par défaut).

    Les cellules vides en fin de ligne et les lignes vides en fin de
    feuille sont retirées ; une ligne vide au milieu reste (elle compte
    dans la numérotation des lignes du rapport d'import).
    """
    import openpyxl
    from openpyxl.utils.exceptions import InvalidFileException

    try:
        classeur = openpyxl.load_workbook(
            chemin, read_only=True, data_only=True, keep_links=False
        )
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError) as e:
        raise LectureTableurErreur(f"Classeur xlsx illisible : {e}") from e
    try:
        if feuille:
            if feuille not in classeur.sheetnames:
                raise LectureTableurErreur(
                    f"Feuille {feuille!r} absente du classeur "
                    f"(feuilles : {', '.join(classeur.sheetnames)})."
                )
            onglet = classeur[feuille]
        else:
            onglet = classeur.worksheets[0]
        # Les dimensions déclarées dans le fichier sont parfois fausses
        # (classeurs produits par d'autres outils) : on les recalcule.
        onglet.reset_dimensions()
        grille: Grille = []
        for ligne in onglet.iter_rows():
            if nb_lignes is not None and len(grille) >= nb_lignes:
                break
            cellules = [_cellule_excel(c) for c in ligne]
            while cellules and cellules[-1] == "":
                cellules.pop()
            grille.append(cellules)
    finally:
        # read_only garde le fichier ouvert : le fermer, sinon Windows
        # refuse ensuite de le déplacer ou de le supprimer.
        classeur.close()
    while grille and not grille[-1]:
        grille.pop()
    return grille


def _rogner(grille: Grille) -> Grille:
    """Retire les cellules vides en fin de ligne et les lignes vides en fin
    de feuille (comme pour le xlsx)."""
    for cellules in grille:
        while cellules and cellules[-1] == "":
            cellules.pop()
    while grille and not grille[-1]:
        grille.pop()
    return grille


def _cellule_xls(cellule: Any, datemode: int) -> str | None:
    """Rendu texte d'une cellule xlrd, aligné sur `_cellule_excel`."""
    import xlrd

    if cellule.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return ""
    if cellule.ctype == xlrd.XL_CELL_ERROR:
        return None
    if cellule.ctype == xlrd.XL_CELL_BOOLEAN:
        return str(bool(cellule.value))
    if cellule.ctype == xlrd.XL_CELL_DATE:
        try:
            return str(xlrd.xldate.xldate_as_datetime(cellule.value, datemode))
        except (ValueError, OverflowError, xlrd.xldate.XLDateError):
            return str(cellule.value)
    valeur = cellule.value
    if isinstance(valeur, float) and valeur.is_integer():
        return str(int(valeur))
    return str(valeur)


def _grille_xls(chemin: Path, feuille: str | None, nb_lignes: int | None) -> Grille:
    """Lit un classeur Excel 97-2003 (xlrd, lecture seule)."""
    import xlrd

    try:
        classeur = xlrd.open_workbook(chemin, on_demand=True)
    except (xlrd.XLRDError, OSError, ValueError, AssertionError) as e:
        raise LectureTableurErreur(f"Classeur xls illisible : {e}") from e
    try:
        noms = classeur.sheet_names()
        if feuille and feuille not in noms:
            raise LectureTableurErreur(
                f"Feuille {feuille!r} absente du classeur (feuilles : {', '.join(noms)})."
            )
        onglet = (
            classeur.sheet_by_name(feuille) if feuille else classeur.sheet_by_index(0)
        )
        fin = onglet.nrows if nb_lignes is None else min(onglet.nrows, nb_lignes)
        grille: Grille = [
            [_cellule_xls(c, classeur.datemode) for c in onglet.row(i)]
            for i in range(fin)
        ]
    finally:
        classeur.release_resources()
    return _rogner(grille)


_NS_ODS = {
    "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
    "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    "office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
}


def _attr_ods(
    element: Any, espace: str, nom: str, defaut: str | None = None
) -> str | None:
    return element.get(f"{{{_NS_ODS[espace]}}}{nom}", defaut)


def _texte_ods(paragraphe: Any) -> str:
    """Texte d'un `text:p`, espaces (`text:s`), tabulations et sauts compris."""
    morceaux = [paragraphe.text or ""]
    for enfant in paragraphe:
        balise = enfant.tag.rsplit("}", 1)[-1]
        if balise == "s":
            morceaux.append(" " * int(_attr_ods(enfant, "text", "c", "1") or 1))
        elif balise == "tab":
            morceaux.append("\t")
        elif balise == "line-break":
            morceaux.append("\n")
        else:
            morceaux.append(_texte_ods(enfant))
        morceaux.append(enfant.tail or "")
    return "".join(morceaux)


def _cellule_ods(cellule: Any) -> str:
    """Valeur d'une cellule ODS : la valeur typée pour un nombre, une date ou
    un booléen (pas son affichage formaté), sinon le texte."""
    genre = _attr_ods(cellule, "office", "value-type")
    if genre in ("float", "percentage", "currency"):
        brute = _attr_ods(cellule, "office", "value") or ""
        try:
            nombre = float(brute)
        except ValueError:
            return brute
        return str(int(nombre)) if nombre.is_integer() else brute
    if genre == "date":
        return (_attr_ods(cellule, "office", "date-value") or "").replace("T", " ")
    if genre == "boolean":
        return (
            "True"
            if _attr_ods(cellule, "office", "boolean-value") == "true"
            else "False"
        )
    paragraphes = cellule.findall("text:p", _NS_ODS)
    return "\n".join(_texte_ods(p) for p in paragraphes)


def _ligne_ods(ligne: Any) -> list[str | None]:
    cellules: list[str | None] = []
    for cellule in ligne:
        if cellule.tag.rsplit("}", 1)[-1] not in ("table-cell", "covered-table-cell"):
            continue
        repetition = int(
            _attr_ods(cellule, "table", "number-columns-repeated", "1") or 1
        )
        valeur = _cellule_ods(cellule)
        place = _LARGEUR_MAX_ODS - len(cellules)
        if valeur == "" and len(cellules) + repetition >= _LARGEUR_MAX_ODS:
            break  # vides répétés jusqu'au bout de la feuille
        cellules.extend([valeur] * min(repetition, place))
        if len(cellules) >= _LARGEUR_MAX_ODS:
            break
    while cellules and cellules[-1] == "":
        cellules.pop()
    return cellules


def _grille_ods(chemin: Path, feuille: str | None, nb_lignes: int | None) -> Grille:
    """Lit une feuille OpenDocument (zip + XML, bibliothèque standard)."""
    from xml.etree import ElementTree

    try:
        with zipfile.ZipFile(chemin) as archive:
            info = archive.getinfo("content.xml")
            if info.file_size > _TAILLE_MAX_CONTENU_ODS:
                raise LectureTableurErreur("Classeur ods trop volumineux.")
            racine = ElementTree.fromstring(archive.read(info))
    except (zipfile.BadZipFile, KeyError, OSError, ElementTree.ParseError) as e:
        raise LectureTableurErreur(f"Classeur ods illisible : {e}") from e
    onglets = racine.findall(".//table:table", _NS_ODS)
    noms = [_attr_ods(o, "table", "name") or "" for o in onglets]
    if feuille and feuille not in noms:
        raise LectureTableurErreur(
            f"Feuille {feuille!r} absente du classeur (feuilles : {', '.join(noms)})."
        )
    if not onglets:
        return []
    onglet = onglets[noms.index(feuille)] if feuille else onglets[0]
    grille: Grille = []
    vides_en_attente = 0
    for ligne in onglet.iter(f"{{{_NS_ODS['table']}}}table-row"):
        if nb_lignes is not None and len(grille) >= nb_lignes:
            break
        repetition = int(_attr_ods(ligne, "table", "number-rows-repeated", "1") or 1)
        cellules = _ligne_ods(ligne)
        if not cellules:
            vides_en_attente += repetition  # dépliées seulement si une ligne suit
            continue
        grille.extend([] for _ in range(vides_en_attente))
        vides_en_attente = 0
        grille.extend(list(cellules) for _ in range(min(repetition, 1000)))
    if nb_lignes is not None:
        del grille[nb_lignes:]
    return _rogner(grille)


def _decoder(chemin: Path, encodages: tuple[str, ...]) -> str:
    """Décode le fichier avec le premier encodage qui réussit."""
    donnees = chemin.read_bytes()
    for encodage in encodages[:-1]:
        try:
            return donnees.decode(encodage)
        except UnicodeDecodeError:
            continue
    try:
        return donnees.decode(encodages[-1])
    except UnicodeDecodeError as e:
        raise LectureTableurErreur(
            f"Encodage invalide ({encodages[-1]}) pour {chemin} : {e}"
        ) from e
    except LookupError as e:
        raise LectureTableurErreur(f"Encodage inconnu : {encodages[-1]!r}.") from e


def _grille_csv(texte: str, separateur: str, nb_lignes: int | None) -> Grille:
    """Découpe un texte CSV ; les lignes entièrement vides sont sautées."""
    # Le module csv refuse par défaut une cellule de plus de 131 072
    # caractères ; un texte intégral (OCR, description de 40 pages) la
    # dépasse. Réglage global, mais qui ne fait qu'élargir. 2**31 - 1 :
    # sys.maxsize déborde le `long` C sous Windows.
    csv.field_size_limit(2**31 - 1)
    texte = texte.removeprefix("﻿")
    grille: Grille = []
    try:
        for ligne in csv.reader(io.StringIO(texte, newline=""), delimiter=separateur):
            if nb_lignes is not None and len(grille) >= nb_lignes:
                break
            if ligne:
                grille.append(list(ligne))
    except csv.Error as e:
        raise LectureTableurErreur(f"CSV mal formé : {e}") from e
    return grille


def _lire_grille(
    chemin: Path,
    ext: str,
    *,
    feuille: str | None,
    encodages: tuple[str, ...],
    separateur: str,
    nb_lignes: int | None,
) -> Grille:
    if ext == ".xlsx":
        return _grille_xlsx(chemin, feuille, nb_lignes)
    if ext == ".xls":
        return _grille_xls(chemin, feuille, nb_lignes)
    if ext == ".ods":
        return _grille_ods(chemin, feuille, nb_lignes)
    sep = "\t" if ext == ".tsv" else separateur
    return _grille_csv(_decoder(chemin, encodages), sep, nb_lignes)


# ---------------------------------------------------------------------------
# Grille → colonnes et lignes
# ---------------------------------------------------------------------------


def _nommer_colonnes(entete: list[str | None], largeur: int) -> list[str]:
    """En-tête → noms de colonnes uniques.

    Une cellule d'en-tête vide devient `Unnamed: <index>` ; un nom
    répété reçoit le premier suffixe `.N` libre, sans prendre un nom
    qui existe déjà ailleurs dans l'en-tête (`A;A;A.1` → `A`, `A.2`,
    `A.1`). Les colonnes nommées passent avant les colonnes vides : si
    l'en-tête contient déjà, écrit en toutes lettres, le nom
    `Unnamed: 15` (tableur réexporté par pandas), c'est la colonne vide
    15 qui devient `Unnamed: 15.1`. Conventions de pandas, gardées pour
    que les profils existants retrouvent leurs colonnes.
    """
    noms: list[str] = []
    sans_nom: list[int] = []
    for i in range(largeur):
        cellule = entete[i] if i < len(entete) else None
        if cellule:
            noms.append(cellule)
        else:
            noms.append(f"Unnamed: {i}")
            sans_nom.append(i)
    vides = set(sans_nom)
    ordre = [i for i in range(largeur) if i not in vides] + sans_nom
    pris: set[str] = set()
    for i in ordre:
        nom = noms[i]
        if nom in pris:
            suffixe = 1
            while f"{nom}.{suffixe}" in pris or f"{nom}.{suffixe}" in noms:
                suffixe += 1
            nom = noms[i] = f"{nom}.{suffixe}"
        pris.add(nom)
    return noms


def _valeur_brute(cellule: str | None) -> str | None:
    if cellule is None or cellule in _VALEURS_NA_HERITEES:
        return None
    return cellule


def _decouper(
    grille: Grille,
    *,
    index_entete: int,
    ignorer: int = 0,
    largeur_de_l_entete: bool,
) -> tuple[list[str], list[list[str | None]]]:
    """Sépare l'en-tête des données et aligne chaque ligne sur les colonnes.

    CSV (`largeur_de_l_entete`) : l'en-tête fixe le nombre de colonnes ;
    une ligne plus courte est complétée par des nulls, une ligne plus
    longue n'est admise que si ses champs en trop sont vides (séparateur
    final). xlsx : la largeur est celle de la ligne la plus longue.
    """
    if index_entete >= len(grille):
        raise LectureTableurErreur(
            f"Le tableur n'a pas de ligne d'en-tête en ligne {index_entete + 1}."
        )
    entete = grille[index_entete]
    donnees = grille[index_entete + 1 + ignorer :]
    if largeur_de_l_entete:
        largeur = len(entete)
    else:
        largeur = max((len(r) for r in [entete, *donnees]), default=0)
    lignes: list[list[str | None]] = []
    for position, ligne in enumerate(donnees, start=1):
        if len(ligne) > largeur:
            if any(c not in ("", None) for c in ligne[largeur:]):
                raise LectureTableurErreur(
                    f"La ligne {index_entete + 1 + ignorer + position} a "
                    f"{len(ligne)} champs pour {largeur} colonnes."
                )
            ligne = ligne[:largeur]
        cellules = [_valeur_brute(c) for c in ligne]
        cellules += [None] * (largeur - len(cellules))
        lignes.append(cellules)
    return _nommer_colonnes(entete, largeur), lignes


def _lire_pour_analyse(
    chemin: Path, feuille: str | None, nb_lignes_donnees: int
) -> tuple[list[str], list[list[str | None]]]:
    """Lecture commune de l'assistant : en-tête en 1re ligne, CSV en `;`
    (UTF-8 puis CP1252 pour les tableurs anciens sous Windows)."""
    chemin = Path(chemin)
    ext = _verifier_fichier(chemin)
    grille = _lire_grille(
        chemin,
        ext,
        feuille=feuille,
        encodages=("utf-8", "cp1252"),
        separateur=";",
        nb_lignes=nb_lignes_donnees + 1,
    )
    return _decouper(grille, index_entete=0, largeur_de_l_entete=ext != ".xlsx")


# ---------------------------------------------------------------------------
# API publique
# ---------------------------------------------------------------------------


def lire_entetes_tableur(chemin: Path, feuille: str | None = None) -> list[str]:
    """Lit la seule ligne d'en-tête d'un tableur et renvoie ses colonnes.

    Lecture minimale — utilisée par l'assistant d'import web et par
    `profils.generateur.analyser_tableur`. Pour les CSV, tente UTF-8
    puis CP1252 (tableurs anciens sous Windows). Lève
    `LectureTableurErreur` si l'extension est inconnue ou le fichier
    illisible.
    """
    colonnes, _ = _lire_pour_analyse(chemin, feuille, nb_lignes_donnees=1)
    colonnes = [c.strip() for c in colonnes]
    if not colonnes:
        raise LectureTableurErreur("Le tableur ne contient aucune colonne.")
    return colonnes


def _normaliser_pour_analyse(valeur: str | None) -> str | None:
    """Cellule → ``str`` normalisée NFC, ou ``None`` si nulle/sentinelle.

    Utilisé pour l'analyse d'échantillonnage avant que le profil
    n'existe — diffère de :func:`_normaliser_cellule` qui prend la
    liste `valeurs_nulles` du profil en paramètre.
    """
    if valeur is None:
        return None
    brut = unicodedata.normalize("NFC", valeur.strip())
    if brut.lower() in _VALEURS_NULLES_DEFAUT:
        return None
    return brut


def _identifier_colonne_cote(
    colonnes: dict[str, list[str | None]], cote_col_force: str | None = None
) -> str | None:
    """Devine quelle colonne identifie chaque item.

    Si `cote_col_force` est fourni (et existe parmi les colonnes), il
    est retourné tel quel. Utilisé par l'assistant d'import quand
    l'utilisateur a explicitement choisi sa cote en mode simple —
    on contourne l'auto-détection pour recalculer la classif des
    autres colonnes par rapport à la cote choisie (cf. bug PF
    2026-05-23 : la cote "Nouvelle cote" répétée sur tous les scans
    n'était pas 100 % unique, donc invisible au fallback).

    Sinon stratégie en deux temps :
    1. Pattern nominatif (cote, cote_item, ...).
    2. Fallback : première colonne dont toutes les valeurs non-nulles
       sont distinctes (et au moins 2 lignes peuplées). Ce critère
       est strict — une colonne avec une seule valeur dupliquée
       casserait l'unicité. Les colonnes typiquement par-page
       (filename, hash, iiif, doi, URLs Nakala) sont exclues du
       fallback : sinon un tableur où elles précèdent la vraie cote
       verrait l'une d'elles faussement prise pour cote et casserait
       toutes les classifs en aval.

    Renvoie ``None`` si rien ne convient — la classif des autres
    colonnes basculera alors en ``indetermine``.
    """
    if cote_col_force is not None:
        return cote_col_force if cote_col_force in colonnes else None
    for col in colonnes:
        if _PATTERN_COTE_CANDIDATE.match(col):
            return col
    for col, valeurs in colonnes.items():
        if any(p.match(col) for p in _PATTERNS_COTE_EXCLUS_DU_FALLBACK):
            continue
        remplies = [v for v in valeurs if v is not None]
        if len(remplies) >= 2 and len(set(remplies)) == len(remplies):
            return col
    return None


def _classer_par_item_ou_fichier(
    cotes: list[str | None], valeurs: list[str | None]
) -> str:
    """Pour une colonne, dit si sa valeur est stable au sein d'une cote.

    Retourne :
    - ``"par-item"`` : ≥90 % des cotes ont 1 seule valeur dans la
      colonne → métadonnée d'item ;
    - ``"par-fichier"`` : >50 % des cotes ont 2 valeurs ou plus
      → métadonnée propre au scan ;
    - ``"melange"`` : entre les deux ;
    - ``"indetermine"`` : pas assez de cotes peuplées pour conclure.
    """
    par_cote: dict[str, set[str]] = defaultdict(set)
    for cote, valeur in zip(cotes, valeurs, strict=True):
        if cote is not None and valeur is not None:
            par_cote[cote].add(valeur)
    total_groupes = len(par_cote)
    if total_groupes < 2:
        return "indetermine"
    nb_un = sum(1 for v in par_cote.values() if len(v) == 1)
    nb_plus = total_groupes - nb_un
    if nb_un / total_groupes >= _SEUIL_PAR_ITEM:
        return "par-item"
    if nb_plus / total_groupes > _SEUIL_PAR_FICHIER:
        return "par-fichier"
    return "melange"


def analyser_colonnes_tableur(
    chemin: Path,
    feuille: str | None = None,
    n_lignes_max: int = N_LIGNES_ECHANTILLON_MAX,
    cote_col_force: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Calcule des statistiques d'échantillonnage et de classification
    par colonne.

    `cote_col_force` (V0.9.x polish 2026-05-23) : si fourni, contourne
    l'auto-détection de la colonne cote. Utile quand l'utilisateur a
    choisi sa cote en mode simple — recalculer les classifs des autres
    colonnes par rapport à la cote choisie permet la promotion auto
    en `fichier.metadonnees.<slug>` même quand la cote n'est pas
    100 % unique au global (cas tableur Nakala typique).

    Pour chaque colonne du tableur, retourne :
    - ``exemples`` : 3 premières valeurs non-nulles distinctes (ordre
      stable d'apparition) ;
    - ``valeur_frequente`` : valeur la plus fréquente (None si colonne
      vide) ;
    - ``uniques`` : nombre de valeurs distinctes non-nulles ;
    - ``remplies`` : nombre de cellules non-nulles ;
    - ``total`` : nombre de lignes lues (peut être tronqué à
      ``n_lignes_max``) ;
    - ``classif`` (V0.9.2-import #1) : ``"cote"`` pour la colonne
      identifiée comme cote, sinon ``"par-item"`` / ``"par-fichier"``
      / ``"melange"`` / ``"indetermine"`` selon la dispersion des
      valeurs au sein des cotes. ``"indetermine"`` aussi quand aucune
      cote n'a pu être devinée.

    Les sentinelles de :data:`_VALEURS_NULLES_DEFAUT` sont traitées
    comme nulles (l'assistant n'a pas encore la liste du profil cible).

    Pour les CSV, tente UTF-8 puis CP1252 (tableurs anciens sous
    Windows). Lève :class:`LectureTableurErreur` si fichier inconnu /
    illisible — même contrat que :func:`lire_entetes_tableur`.
    """
    noms, lignes = _lire_pour_analyse(chemin, feuille, nb_lignes_donnees=n_lignes_max)
    # Valeurs normalisées colonne par colonne : sentinelles → None, pour
    # qu'une sentinelle ne compte pas comme valeur distincte.
    colonnes: dict[str, list[str | None]] = {}
    for i, nom in enumerate(noms):
        cle = unicodedata.normalize("NFC", nom.strip())
        colonnes[cle] = [_normaliser_pour_analyse(ligne[i]) for ligne in lignes]

    total = len(lignes)
    cote_col = _identifier_colonne_cote(colonnes, cote_col_force=cote_col_force)
    stats: dict[str, dict[str, Any]] = {}
    for col, valeurs in colonnes.items():
        non_nuls = [v for v in valeurs if v is not None]

        exemples: list[str] = []
        vu: set[str] = set()
        for v in non_nuls:
            if v not in vu:
                vu.add(v)
                exemples.append(v)
                if len(exemples) >= 3:
                    break

        if non_nuls:
            valeur_frequente = Counter(non_nuls).most_common(1)[0][0]
        else:
            valeur_frequente = None

        if col == cote_col:
            classif = "cote"
        elif cote_col is None:
            classif = "indetermine"
        else:
            classif = _classer_par_item_ou_fichier(colonnes[cote_col], valeurs)

        stats[col] = {
            "exemples": exemples,
            "valeur_frequente": valeur_frequente,
            "uniques": len(set(non_nuls)),
            "remplies": len(non_nuls),
            "total": total,
            "classif": classif,
        }
    # Filtre les colonnes 100 % vides (typiquement `Unnamed: 15`,
    # `description_page`… — en-têtes sans nom ou colonnes sans
    # données). Sans ce filtre, mode simple les promeut en
    # `metadonnees.<slug>` libres et la page item affiche
    # `Unnamed 15: non renseigne` — bruit visuel pour 0 valeur utile.
    # La colonne cote, même 100 % vide théoriquement (cas absurde),
    # serait quand même filtrée — l'utilisateur verra « colonne cote
    # inconnue » à la soumission mode simple.
    return {col: s for col, s in stats.items() if s["remplies"] > 0}


def _normaliser_cellule(valeur: str | None, valeurs_nulles: set[str]) -> str | None:
    if valeur is None:
        return None
    brut = unicodedata.normalize("NFC", valeur.strip())
    if brut in valeurs_nulles:
        return None
    return brut


def _chemin_tableur(profil: Profil, chemin_profil: Path) -> Path:
    brut = Path(profil.tableur.chemin)
    if brut.is_absolute():
        return brut
    return (chemin_profil.parent / brut).resolve()


def lire_tableur(profil: Profil, chemin_profil: Path) -> list[dict[str, Any]]:
    """Lit le tableur décrit par `profil.tableur` et renvoie les lignes.

    Args:
        profil: profil d'import déjà validé.
        chemin_profil: chemin du YAML du profil — sert à résoudre le
            chemin relatif du tableur.

    Raises:
        LectureTableurErreur: fichier introuvable, feuille inexistante,
            encodage invalide, extension non gérée.
    """
    chemin = _chemin_tableur(profil, chemin_profil)
    tab = profil.tableur
    ext = _verifier_fichier(chemin)
    grille = _lire_grille(
        chemin,
        ext,
        feuille=tab.feuille,
        encodages=(tab.encodage,),
        separateur=tab.separateur_csv,
        nb_lignes=None,
    )
    noms, lignes = _decouper(
        grille,
        index_entete=tab.ligne_entete - 1,
        ignorer=tab.lignes_ignorer_apres_entete,
        largeur_de_l_entete=ext != ".xlsx",
    )
    # Noms de colonnes normalisés NFC (les valeurs le seront cellule par cellule).
    noms = [unicodedata.normalize("NFC", n) for n in noms]
    valeurs_nulles = set(tab.valeurs_nulles)
    return [
        {
            nom: _normaliser_cellule(ligne[i], valeurs_nulles)
            for i, nom in enumerate(noms)
        }
        for ligne in lignes
    ]
