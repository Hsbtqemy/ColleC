"""Import d'un index de personnes (TRA-1, lot Index ; cadrage § 6).

Trois formes, décrites par un profil (YAML en CLI, formulaire sur la page
« Index » d'un item) :

- **tableau** : un index tabulaire, une ligne par emplacement (l'image, la
  personne, le rôle) ; chaque ligne donne une pièce et ses participations ;
- **ours** : un JSON aux entrées « rôle : nom » ; chaque entrée donne une
  participation à la pièce « ours » de l'item, sans emplacement ;
- **personnes** : un tableau de personnes (forme publiée, nom, prénom, dates,
  forme retenue, liens) ; chaque ligne donne une personne et ses variantes.

Toujours un aperçu avant d'écrire (principe 3). Rapprochement exact des noms,
sinon toléré (sans espaces, sans ordre des mots : `rapprocher_tolerant`),
marqué dans l'aperçu ; à l'écriture, la forme lue d'un nom toléré devient une
variante de la personne. Un nom nouveau propose une personne, avec les
suggestions de doublons. Un rôle lu absent de la table de correspondance du profil est
montré, pas inventé. L'écriture forme un lot annulable ; relancer ne recrée
rien (une pièce garde sa ligne d'origine).
"""

from __future__ import annotations

import enum
import fnmatch
import json
import re
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Literal

import unicodedata
import yaml
from pydantic import BaseModel, ConfigDict, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services.index_personnes import (
    IndexNoms,
    Suggestion,
    ajouter_variante,
    cle_nom,
    creer_personne,
    nettoyer_nom,
    nouveau_lot,
    rapprocher_tolerant,
    suggerer_pour_formes,
    variante_lue,
)
from archives_tool.api.services.index_pieces import (
    VOCAB_ROLES,
    VOCAB_TYPES,
    valeur_index,
)
from archives_tool.api.services.texte_extraction import (
    AccesBinaires,
    BinaireIndisponible,
    ouvrir_binaire,
)
from archives_tool.importers.lecteur_tableur import (
    EXTENSIONS_TABLEUR,
    LectureTableurErreur,
    _lire_grille,
)
from archives_tool.models import (
    Certitude,
    Emplacement,
    EtatFichier,
    Fichier,
    FormeLot,
    GenreVariante,
    Item,
    LotIndex,
    Participation,
    Personne,
    Piece,
    RoleFichier,
    VariantePersonne,
)

#: Taille maximale d'un ours JSON lu.
TAILLE_MAX_JSON = 5 * 1024 * 1024
#: Motifs des annexes lues par défaut, selon la forme.
ANNEXES_PAR_DEFAUT = {
    "tableau": [f"*{e}" for e in sorted(EXTENSIONS_TABLEUR)],
    "personnes": [f"*{e}" for e in sorted(EXTENSIONS_TABLEUR)],
    "ours": ["*.json"],
}


class ProfilIndexInvalide(ValueError):
    pass


# ---------------------------------------------------------------------------
# Profil
# ---------------------------------------------------------------------------


class ProfilIndex(BaseModel):
    """Comment lire un index. Les rôles et types sont des libellés de
    vocabulaire ; `roles` traduit les intitulés lus en libellés."""

    # Une clé mal orthographiée est refusée, pas ignorée.
    model_config = ConfigDict(extra="forbid")

    forme: Literal["tableau", "ours", "personnes"]
    #: Motif du nom de l'annexe à lire dans chaque item (`*.xls`) ; défaut :
    #: tout tableur (tableau, personnes) ou tout JSON (ours).
    annexe: str | None = None
    feuille: str | None = None
    certitude: Certitude = Certitude.ATTRIBUEE
    roles: dict[str, str] = {}

    # tableau
    colonne_image: str | None = None
    #: `nom` : la cellule donne le nom de l'image (sans extension) ;
    #: `ordre` : son rang parmi les pages de l'item (1, 2, 3…).
    correspondance_image: Literal["nom", "ordre"] = "nom"
    colonne_personne: str | None = None
    separateur_personnes: str | None = None
    colonne_role: str | None = None
    role: str | None = None
    colonne_page_imprimee: str | None = None
    colonne_titre: str | None = None
    type_piece: str = "Dessin"

    # ours
    cles: list[str] = ["Créateur", "Contributeur"]
    type_piece_ours: str = "Ours"

    # personnes
    colonne_forme: str | None = None
    separateur_formes: str | None = " / "
    marqueur_pseudonyme: str | None = "*"
    colonne_nom: str | None = None
    colonne_prenom: str | None = None
    colonne_naissance: str | None = None
    colonne_mort: str | None = None
    colonne_forme_retenue: str | None = None
    colonne_liens: str | None = None

    @model_validator(mode="after")
    def _coherence(self) -> ProfilIndex:
        if self.forme == "tableau":
            if not self.colonne_personne:
                raise ValueError("un tableau demande `colonne_personne`")
            if not self.colonne_image:
                raise ValueError("un tableau demande `colonne_image`")
            if bool(self.role) == bool(self.colonne_role):
                raise ValueError(
                    "un tableau demande `role` (fixe) ou `colonne_role`, pas les deux"
                )
        if self.forme == "personnes" and not self.colonne_forme:
            raise ValueError("un tableau de personnes demande `colonne_forme`")
        if self.forme == "ours" and not self.cles:
            raise ValueError(
                "un ours demande `cles` (les clés JSON aux entrées « rôle : nom »)"
            )
        return self

    def motifs_annexe(self) -> list[str]:
        return [self.annexe] if self.annexe else ANNEXES_PAR_DEFAUT[self.forme]


def charger_profil_index(chemin: Path) -> ProfilIndex:
    try:
        donnees = yaml.safe_load(chemin.read_text(encoding="utf-8")) or {}
        return ProfilIndex.model_validate(donnees)
    except (OSError, yaml.YAMLError) as exc:
        raise ProfilIndexInvalide(f"Profil illisible : {exc}") from exc
    except ValidationError as exc:
        messages = "; ".join(
            f"{'.'.join(str(x) for x in e['loc']) or 'profil'} : {e['msg']}"
            for e in exc.errors()
        )
        raise ProfilIndexInvalide(f"Profil invalide : {messages}") from exc


# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------


@dataclass
class Source:
    """Un fichier à lire : une annexe d'un item, ou un fichier donné."""

    nom: str
    item: Item | None = None
    fichier: Fichier | None = None
    chemin: Path | None = None


def annexes_de(item: Item, profil: ProfilIndex) -> list[Fichier]:
    motifs = [m.casefold() for m in profil.motifs_annexe()]
    return sorted(
        (
            f
            for f in item.fichiers
            if f.etat == EtatFichier.ACTIF.value
            and f.role == RoleFichier.ANNEXE.value
            and any(fnmatch.fnmatch(f.nom_fichier.casefold(), m) for m in motifs)
        ),
        key=lambda f: f.ordre,
    )


@contextmanager
def ouvrir_source(source: Source, acces: AccesBinaires) -> Iterator[Path]:
    if source.chemin is not None:
        yield source.chemin
        return
    assert source.fichier is not None
    with ouvrir_binaire(source.fichier, acces) as chemin:
        yield chemin


def lire_grille(
    chemin: Path, nom: str, feuille: str | None
) -> tuple[list[str], list[list[str]]]:
    """En-têtes et lignes (texte NFC, sans espaces autour) d'un tableur."""
    ext = PurePosixPath(nom).suffix.lower()
    grille = _lire_grille(
        chemin,
        ext,
        feuille=feuille,
        encodages=("utf-8-sig", "cp1252"),
        separateur=";",
        nb_lignes=None,
    )
    if not grille:
        return [], []
    entetes = [unicodedata.normalize("NFC", (c or "").strip()) for c in grille[0]]
    lignes = [
        [unicodedata.normalize("NFC", (c or "").strip()) for c in ligne]
        for ligne in grille[1:]
    ]
    return entetes, lignes


def lire_entetes(chemin: Path, nom: str, feuille: str | None = None) -> list[str]:
    entetes, _ = lire_grille(chemin, nom, feuille)
    return [e for e in entetes if e]


# ---------------------------------------------------------------------------
# Plan
# ---------------------------------------------------------------------------


class Verdict(enum.StrEnum):
    NOUVELLE = "nouvelle"
    DEJA = "deja"
    NON_COMPRISE = "non_comprise"


LIBELLES_VERDICT = {
    Verdict.NOUVELLE: "à créer",
    Verdict.DEJA: "déjà importée",
    Verdict.NON_COMPRISE: "non comprise",
}


@dataclass
class NomLu:
    """Un nom lu et ce qu'il désigne."""

    forme: str
    personne: Personne | None = None
    variante: VariantePersonne | None = None
    ambigus: list[Personne] = field(default_factory=list)
    #: Rapprochement toléré (`TOLERANCE_ESPACES`, `TOLERANCE_ORDRE`).
    tolerance: str | None = None

    @property
    def nouveau(self) -> bool:
        return self.personne is None and not self.ambigus


@dataclass
class LigneIndex:
    """Une ligne d'un tableau ou une entrée d'un ours."""

    source: str
    numero: int
    item: Item | None
    verdict: Verdict
    noms: list[NomLu] = field(default_factory=list)
    role: str | None = None
    intitule: str | None = None
    image: Fichier | None = None
    page_imprimee: str | None = None
    titre: str | None = None
    raison: str | None = None

    @property
    def origine(self) -> str:
        return f"{self.source}#{self.numero}"


@dataclass
class LignePersonne:
    """Une ligne d'un tableau de personnes."""

    source: str
    numero: int
    verdict: Verdict
    forme_retenue: str = ""
    variantes: list[tuple[str, str]] = field(default_factory=list)
    naissance: str | None = None
    mort: str | None = None
    liens: list[str] = field(default_factory=list)
    existante: Personne | None = None
    #: La ligne désigne `existante` par tolérance (laquelle).
    tolerance: str | None = None
    variantes_nouvelles: list[tuple[str, str]] = field(default_factory=list)
    raison: str | None = None


@dataclass
class PlanIndex:
    profil: ProfilIndex
    sources: list[str] = field(default_factory=list)
    lignes: list[LigneIndex] = field(default_factory=list)
    personnes: list[LignePersonne] = field(default_factory=list)
    roles_inconnus: Counter[str] = field(default_factory=Counter)
    erreurs: list[str] = field(default_factory=list)
    #: Personnes à créer (clé → forme), et leurs doublons probables.
    nouvelles: dict[str, str] = field(default_factory=dict)
    suggestions: dict[str, list[Suggestion]] = field(default_factory=dict)
    #: Formes des personnes sous leurs clés tolérées (calculé au besoin).
    index_noms: IndexNoms | None = field(default=None, repr=False)

    def noms_index(self, db: Session) -> IndexNoms:
        if self.index_noms is None:
            self.index_noms = IndexNoms.construire(db)
        return self.index_noms

    @property
    def tolerees(self) -> int:
        """Noms rapprochés par tolérance (lignes à créer)."""
        return sum(
            1
            for lg in self.lignes
            if lg.verdict == Verdict.NOUVELLE
            for n in lg.noms
            if n.tolerance
        ) + sum(1 for lp in self.personnes if lp.tolerance)

    def nombre(self, verdict: Verdict) -> int:
        lignes = self.personnes if self.profil.forme == "personnes" else self.lignes
        return sum(1 for lg in lignes if lg.verdict == verdict)

    @property
    def rapprochees(self) -> int:
        """Noms lus qui désignent une personne de l'index (lignes à créer)."""
        return sum(
            1
            for lg in self.lignes
            if lg.verdict == Verdict.NOUVELLE
            for n in lg.noms
            if n.personne is not None
        )

    @property
    def a_ecrire(self) -> bool:
        return self.nombre(Verdict.NOUVELLE) > 0 or any(
            lp.variantes_nouvelles for lp in self.personnes
        )


def planifier(
    db: Session,
    profil: ProfilIndex,
    sources: list[Source],
    acces: AccesBinaires,
    *,
    images_du_perimetre: dict[str, list[Fichier]] | None = None,
) -> PlanIndex:
    """Ce que l'import écrirait, sans rien écrire. `images_du_perimetre`
    (nom d'image → fichiers) sert un tableau qui n'est pas l'annexe d'un
    item (un index de tout un fonds)."""
    plan = PlanIndex(profil=profil)
    for source in sources:
        plan.sources.append(source.nom)
        try:
            with ouvrir_source(source, acces) as chemin:
                if profil.forme == "ours":
                    _planifier_ours(db, plan, source, chemin)
                elif profil.forme == "tableau":
                    _planifier_tableau(db, plan, source, chemin, images_du_perimetre)
                else:
                    _planifier_personnes(db, plan, source, chemin)
        except BinaireIndisponible as exc:
            plan.erreurs.append(f"{source.nom} : {exc}")
        except (LectureTableurErreur, ValueError) as exc:
            plan.erreurs.append(f"{source.nom} : {exc}")
    _suggerer(db, plan)
    return plan


def _nom_lu(db: Session, plan: PlanIndex, forme: str) -> NomLu:
    forme = nettoyer_nom(forme)
    r = rapprocher_tolerant(db, forme, plan.noms_index(db))
    nom = NomLu(
        forme=forme,
        personne=r.personne,
        variante=r.variante,
        ambigus=r.ambigus,
        tolerance=r.tolerance,
    )
    if nom.nouveau:
        plan.nouvelles.setdefault(cle_nom(forme), forme)
    return nom


def _role(plan: PlanIndex, intitule: str | None, fixe: str | None) -> str | None:
    if fixe:
        return fixe
    intitule = (intitule or "").strip()
    if not intitule:
        return None
    for lu, libelle in plan.profil.roles.items():
        if cle_nom(lu) == cle_nom(intitule):
            return libelle
    plan.roles_inconnus[intitule] += 1
    return None


def _origines_existantes(db: Session, item_ids: set[int]) -> set[tuple[int, str]]:
    if not item_ids:
        return set()
    return {
        (i, o)
        for i, o in db.execute(
            select(Piece.item_id, Piece.origine).where(
                Piece.item_id.in_(item_ids), Piece.origine.is_not(None)
            )
        )
    }


# --- tableau -----------------------------------------------------------------


def _index_images(item: Item) -> tuple[dict[str, Fichier], list[Fichier]]:
    pages = sorted(
        (
            f
            for f in item.fichiers
            if f.etat == EtatFichier.ACTIF.value and f.role == RoleFichier.PAGE.value
        ),
        key=lambda f: f.ordre,
    )
    par_nom = {}
    for f in pages:
        par_nom[_cle_image(f.nom_fichier)] = f
        par_nom[unicodedata.normalize("NFC", f.nom_fichier).casefold()] = f
    return par_nom, pages


def _cle_image(nom: str) -> str:
    return unicodedata.normalize("NFC", PurePosixPath(nom).stem).casefold()


def images_par_nom(items: list[Item]) -> dict[str, list[Fichier]]:
    """Nom d'image (sans extension, casse ignorée) → fichiers, pour un tableau
    qui couvre plusieurs items."""
    index: dict[str, list[Fichier]] = {}
    for item in items:
        par_nom, _ = _index_images(item)
        for cle, f in par_nom.items():
            if f not in index.setdefault(cle, []):
                index[cle].append(f)
    return index


def _colonne(entetes: list[str], nom: str | None) -> int | None:
    if not nom:
        return None
    cle = cle_nom(nom)
    for i, e in enumerate(entetes):
        if cle_nom(e) == cle:
            return i
    raise ValueError(
        f"colonne « {nom} » absente (colonnes : {', '.join(e for e in entetes if e)})"
    )


def _cellule(ligne: list[str], i: int | None) -> str:
    return ligne[i] if i is not None and i < len(ligne) else ""


def _planifier_tableau(
    db: Session,
    plan: PlanIndex,
    source: Source,
    chemin: Path,
    images_du_perimetre: dict[str, list[Fichier]] | None,
) -> None:
    p = plan.profil
    entetes, lignes = lire_grille(chemin, source.nom, p.feuille)
    col = {
        nom: _colonne(entetes, getattr(p, nom))
        for nom in (
            "colonne_image",
            "colonne_personne",
            "colonne_role",
            "colonne_page_imprimee",
            "colonne_titre",
        )
    }
    if source.item is None and p.correspondance_image == "ordre":
        raise ValueError("la correspondance par ordre demande l'annexe d'un item")
    par_nom, pages = _index_images(source.item) if source.item else ({}, [])
    items_vus = {source.item.id} if source.item else set()
    lues: list[LigneIndex] = []
    for numero, ligne in enumerate(lignes, 2):
        if not any(ligne):
            continue
        lg = _ligne_tableau(
            db, plan, source, numero, ligne, col, par_nom, pages, images_du_perimetre
        )
        if lg.item is not None:
            items_vus.add(lg.item.id)
        lues.append(lg)
    existantes = _origines_existantes(db, items_vus)
    for lg in lues:
        if (
            lg.verdict == Verdict.NOUVELLE
            and lg.item
            and (lg.item.id, lg.origine) in existantes
        ):
            lg.verdict = Verdict.DEJA
    plan.lignes.extend(lues)


def _ligne_tableau(
    db: Session,
    plan: PlanIndex,
    source: Source,
    numero: int,
    ligne: list[str],
    col: dict[str, int | None],
    par_nom: dict[str, Fichier],
    pages: list[Fichier],
    images_du_perimetre: dict[str, list[Fichier]] | None,
) -> LigneIndex:
    p = plan.profil
    lg = LigneIndex(
        source=source.nom,
        numero=numero,
        item=source.item,
        verdict=Verdict.NOUVELLE,
        page_imprimee=_cellule(ligne, col["colonne_page_imprimee"]) or None,
        titre=_cellule(ligne, col["colonne_titre"]) or None,
    )
    valeur_image = _cellule(ligne, col["colonne_image"])
    lg.image, raison = _trouver_image(
        valeur_image, p, par_nom, pages, images_du_perimetre
    )
    if lg.image is not None and lg.item is None:
        lg.item = lg.image.item
    brut = _cellule(ligne, col["colonne_personne"])
    morceaux = brut.split(p.separateur_personnes) if p.separateur_personnes else [brut]
    noms = [m.strip() for m in morceaux if m.strip()]
    intitule = (
        _cellule(ligne, col["colonne_role"])
        if col["colonne_role"] is not None
        else None
    )
    lg.intitule = intitule
    lg.role = _role(plan, intitule, p.role)
    if raison:
        lg.verdict, lg.raison = Verdict.NON_COMPRISE, raison
    elif not noms:
        lg.verdict, lg.raison = Verdict.NON_COMPRISE, "nom vide"
    elif lg.role is None:
        lg.verdict = Verdict.NON_COMPRISE
        lg.raison = f"rôle inconnu : « {intitule} »" if intitule else "rôle vide"
    if noms:
        lg.noms = [_nom_lu(db, plan, n) for n in noms]
        ambigus = [n for n in lg.noms if n.ambigus]
        if ambigus and lg.verdict == Verdict.NOUVELLE:
            lg.verdict = Verdict.NON_COMPRISE
            lg.raison = f"nom ambigu : « {ambigus[0].forme} »"
    return lg


def _trouver_image(
    valeur: str,
    p: ProfilIndex,
    par_nom: dict[str, Fichier],
    pages: list[Fichier],
    images_du_perimetre: dict[str, list[Fichier]] | None,
) -> tuple[Fichier | None, str | None]:
    if not valeur:
        return None, "image vide"
    if p.correspondance_image == "ordre":
        try:
            rang = int(float(valeur))
        except ValueError:
            return None, f"rang d'image illisible : « {valeur} »"
        if not 1 <= rang <= len(pages):
            return None, f"pas d'image au rang {rang}"
        return pages[rang - 1], None
    cle = unicodedata.normalize("NFC", valeur).casefold()
    if cle in par_nom:
        return par_nom[cle], None
    cle_sans = _cle_image(valeur)
    if cle_sans in par_nom:
        return par_nom[cle_sans], None
    if images_du_perimetre is not None:
        trouvees = (
            images_du_perimetre.get(cle) or images_du_perimetre.get(cle_sans) or []
        )
        if len(trouvees) == 1:
            return trouvees[0], None
        if len(trouvees) > 1:
            return None, f"image « {valeur} » dans plusieurs items"
    return None, f"image introuvable : « {valeur} »"


# --- ours --------------------------------------------------------------------

_ENTREE_OURS = re.compile(r"^\s*(?P<role>[^:]+?)\s*:\s*(?P<nom>.+?)\s*$")


def _planifier_ours(db: Session, plan: PlanIndex, source: Source, chemin: Path) -> None:
    if source.item is None:
        raise ValueError("un ours se lit dans l'annexe d'un item")
    if chemin.stat().st_size > TAILLE_MAX_JSON:
        raise ValueError("JSON trop volumineux")
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"JSON illisible ({exc})") from exc
    if isinstance(donnees, list) and len(donnees) == 1 and isinstance(donnees[0], dict):
        donnees = donnees[0]
    if not isinstance(donnees, dict):
        raise ValueError("JSON inattendu : un objet est attendu")
    deja = (source.item.id, source.nom) in _origines_existantes(db, {source.item.id})
    numero = 0
    for cle in plan.profil.cles:
        valeurs = donnees.get(cle) or []
        for entree in valeurs if isinstance(valeurs, list) else [valeurs]:
            numero += 1
            plan.lignes.append(_ligne_ours(db, plan, source, numero, cle, entree, deja))


def _ligne_ours(
    db: Session,
    plan: PlanIndex,
    source: Source,
    numero: int,
    cle: str,
    entree: Any,
    deja: bool,
) -> LigneIndex:
    lg = LigneIndex(
        source=source.nom, numero=numero, item=source.item, verdict=Verdict.NOUVELLE
    )
    m = _ENTREE_OURS.match(str(entree)) if isinstance(entree, str) else None
    if m is None:
        lg.verdict, lg.raison = (
            Verdict.NON_COMPRISE,
            f"entrée « {entree} » sans « rôle : nom »",
        )
        return lg
    lg.intitule = m["role"]
    lg.role = _role(plan, m["role"], None)
    lg.noms = [_nom_lu(db, plan, m["nom"])]
    if lg.role is None:
        lg.verdict, lg.raison = Verdict.NON_COMPRISE, f"rôle inconnu : « {m['role']} »"
    elif lg.noms[0].ambigus:
        lg.verdict, lg.raison = (
            Verdict.NON_COMPRISE,
            f"nom ambigu : « {lg.noms[0].forme} »",
        )
    elif deja:
        lg.verdict = Verdict.DEJA
    return lg


# --- personnes ---------------------------------------------------------------


def _planifier_personnes(
    db: Session, plan: PlanIndex, source: Source, chemin: Path
) -> None:
    p = plan.profil
    entetes, lignes = lire_grille(chemin, source.nom, p.feuille)
    noms_col = (
        "colonne_forme",
        "colonne_nom",
        "colonne_prenom",
        "colonne_naissance",
        "colonne_mort",
        "colonne_forme_retenue",
        "colonne_liens",
    )
    col = {nom: _colonne(entetes, getattr(p, nom)) for nom in noms_col}
    vues: dict[str, LignePersonne] = {}
    for numero, ligne in enumerate(lignes, 2):
        if not any(ligne):
            continue
        lp = _ligne_personne(db, plan, p, source, numero, ligne, col)
        cle = cle_nom(lp.forme_retenue)
        if lp.verdict == Verdict.NOUVELLE and cle in vues:
            lp.verdict, lp.raison = (
                Verdict.NON_COMPRISE,
                f"même personne que la ligne {vues[cle].numero}",
            )
        elif lp.verdict == Verdict.NOUVELLE:
            vues[cle] = lp
            if lp.existante is None:
                plan.nouvelles.setdefault(cle, lp.forme_retenue)
        plan.personnes.append(lp)


def _formes_publiees(brut: str, p: ProfilIndex) -> list[tuple[str, bool]]:
    morceaux = brut.split(p.separateur_formes) if p.separateur_formes else [brut]
    formes = []
    for m in morceaux:
        m = nettoyer_nom(m)
        pseudo = bool(p.marqueur_pseudonyme) and m.endswith(p.marqueur_pseudonyme or "")
        if pseudo:
            m = nettoyer_nom(m[: -len(p.marqueur_pseudonyme or "")])
        if m:
            formes.append((m, pseudo))
    return formes


def _ligne_personne(
    db: Session,
    plan: PlanIndex,
    p: ProfilIndex,
    source: Source,
    numero: int,
    ligne: list[str],
    col: dict[str, int | None],
) -> LignePersonne:
    lp = LignePersonne(source=source.nom, numero=numero, verdict=Verdict.NOUVELLE)
    publiees = _formes_publiees(_cellule(ligne, col["colonne_forme"]), p)
    nom = nettoyer_nom(_cellule(ligne, col["colonne_nom"]))
    prenom = nettoyer_nom(_cellule(ligne, col["colonne_prenom"]))
    civil = f"{nom}, {prenom}" if nom and prenom else nom
    retenue = nettoyer_nom(_cellule(ligne, col["colonne_forme_retenue"]))
    pseudos = [f for f, est in publiees if est]
    lp.forme_retenue = retenue or (
        pseudos[0] if pseudos else civil or (publiees[0][0] if publiees else "")
    )
    if not lp.forme_retenue:
        lp.verdict, lp.raison = Verdict.NON_COMPRISE, "aucune forme"
        return lp
    candidates = [
        (f, GenreVariante.PSEUDONYME.value if est else GenreVariante.GRAPHIE.value)
        for f, est in publiees
    ]
    if civil:
        candidates.append((civil, GenreVariante.NOM_CIVIL.value))
    cles = {cle_nom(lp.forme_retenue)}
    for forme, genre in candidates:
        if cle_nom(forme) not in cles:
            cles.add(cle_nom(forme))
            lp.variantes.append((forme, genre))
    lp.naissance = _cellule(ligne, col["colonne_naissance"]) or None
    lp.mort = _cellule(ligne, col["colonne_mort"]) or None
    lp.liens = [
        x
        for x in re.split(r"\s+", _cellule(ligne, col["colonne_liens"]))
        if re.match(r"^https?://", x)
    ]
    _rapprocher_personne(db, plan, lp)
    return lp


def _rapprocher_personne(db: Session, plan: PlanIndex, lp: LignePersonne) -> None:
    """Une forme de la ligne qui désigne déjà une personne (exactement, ou par
    tolérance) : la ligne la complète (variantes manquantes) au lieu d'en
    créer une."""
    trouvees: dict[int, Personne] = {}
    tolerances: list[str] = []
    for forme in [lp.forme_retenue] + [f for f, _ in lp.variantes]:
        r = rapprocher_tolerant(db, forme, plan.noms_index(db))
        if r.tolerance:
            tolerances.append(r.tolerance)
        elif r.personne is not None:
            tolerances.append("")
        for personne in ([r.personne] if r.personne else []) + r.ambigus:
            trouvees[personne.id] = personne
    if len(trouvees) > 1:
        noms = ", ".join(sorted(p.forme_retenue for p in trouvees.values()))
        lp.verdict, lp.raison = (
            Verdict.NON_COMPRISE,
            f"formes de plusieurs personnes ({noms})",
        )
        return
    if not trouvees:
        return
    (existante,) = trouvees.values()
    lp.existante = existante
    # Tolérée seulement si aucune forme ne la désigne exactement.
    lp.tolerance = None if "" in tolerances else (tolerances or [None])[0]
    connues = {existante.cle} | {v.cle for v in existante.variantes}
    lp.variantes_nouvelles = [
        (f, g)
        for f, g in [(lp.forme_retenue, GenreVariante.GRAPHIE.value)] + lp.variantes
        if cle_nom(f) not in connues
    ]
    lp.verdict = Verdict.NOUVELLE if lp.variantes_nouvelles else Verdict.DEJA


def _suggerer(db: Session, plan: PlanIndex) -> None:
    for cle, forme in plan.nouvelles.items():
        trouvees = suggerer_pour_formes(db, [forme], limite=3)
        if trouvees:
            plan.suggestions[cle] = trouvees


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------


@dataclass
class BilanImport:
    lot: LotIndex | None
    pieces: int = 0
    participations: int = 0
    personnes: int = 0
    variantes: int = 0


def appliquer(
    db: Session, plan: PlanIndex, *, source: str, utilisateur: str | None = None
) -> BilanImport:
    """Écrit les lignes « à créer » du plan dans un lot. Ne committe pas.
    Rien n'est écrit (pas de lot) si le plan n'a rien à créer."""
    if not plan.a_ecrire:
        return BilanImport(lot=None)
    forme = {
        "tableau": FormeLot.TABLEAU,
        "ours": FormeLot.OURS,
        "personnes": FormeLot.PERSONNES,
    }
    lot = nouveau_lot(db, forme[plan.profil.forme], source, utilisateur)
    bilan = BilanImport(lot=lot)
    if plan.profil.forme == "personnes":
        _ecrire_personnes(db, plan, bilan, utilisateur)
    else:
        _ecrire_pieces(db, plan, bilan, utilisateur)
    lot.bilan = {
        "pièces": bilan.pieces,
        "participations": bilan.participations,
        "personnes": bilan.personnes,
        "variantes": bilan.variantes,
    }
    db.flush()
    return bilan


def _personne_pour(
    db: Session,
    nom: NomLu,
    creees: dict[str, Personne],
    bilan: BilanImport,
    utilisateur: str | None,
) -> tuple[Personne, VariantePersonne | None]:
    if nom.personne is not None and nom.tolerance:
        variante, ajoutee = variante_lue(
            db,
            nom.personne,
            nom.forme,
            lot_id=bilan.lot.id,  # type: ignore[union-attr]
        )
        bilan.variantes += ajoutee
        return nom.personne, variante
    if nom.personne is not None:
        return nom.personne, nom.variante
    cle = cle_nom(nom.forme)
    if cle not in creees:
        creees[cle] = creer_personne(
            db, nom.forme, lot_id=bilan.lot.id, utilisateur=utilisateur
        )  # type: ignore[union-attr]
        bilan.personnes += 1
    return creees[cle], None


def _ecrire_pieces(
    db: Session, plan: PlanIndex, bilan: BilanImport, utilisateur: str | None
) -> None:
    assert bilan.lot is not None
    p = plan.profil
    certitude = Certitude(p.certitude).value
    creees: dict[str, Personne] = {}
    pieces_ours: dict[tuple[int, str], Piece] = {}
    for lg in plan.lignes:
        if lg.verdict != Verdict.NOUVELLE or lg.item is None or lg.role is None:
            continue
        role = valeur_index(db, VOCAB_ROLES, lg.role).code
        if p.forme == "ours":
            piece = pieces_ours.get((lg.item.id, lg.source))
            if piece is None:
                piece = _creer_piece(
                    db, lg.item, p.type_piece_ours, lg.source, bilan, utilisateur
                )
                pieces_ours[(lg.item.id, lg.source)] = piece
        else:
            piece = _creer_piece(
                db,
                lg.item,
                p.type_piece,
                lg.origine,
                bilan,
                utilisateur,
                titre=lg.titre,
            )
            if lg.image is not None:
                db.add(
                    Emplacement(
                        piece_id=piece.id,
                        fichier_id=lg.image.id,
                        page=1,
                        page_imprimee=lg.page_imprimee,
                    )
                )
        for nom in lg.noms:
            personne, variante = _personne_pour(db, nom, creees, bilan, utilisateur)
            existe = db.scalar(
                select(Participation.id).where(
                    Participation.piece_id == piece.id,
                    Participation.personne_id == personne.id,
                    Participation.role == role,
                )
            )
            if existe is not None:
                continue
            db.add(
                Participation(
                    piece_id=piece.id,
                    personne_id=personne.id,
                    variante_id=variante.id if variante else None,
                    role=role,
                    certitude=certitude,
                    lot_id=bilan.lot.id,
                    cree_par=utilisateur,
                )
            )
            db.flush()
            bilan.participations += 1


def _creer_piece(
    db: Session,
    item: Item,
    type_libelle: str,
    origine: str,
    bilan: BilanImport,
    utilisateur: str | None,
    *,
    titre: str | None = None,
) -> Piece:
    assert bilan.lot is not None
    piece = Piece(
        item_id=item.id,
        type=valeur_index(db, VOCAB_TYPES, type_libelle).code,
        titre=titre,
        origine=origine,
        lot_id=bilan.lot.id,
        cree_par=utilisateur,
    )
    db.add(piece)
    db.flush()
    bilan.pieces += 1
    return piece


def _ecrire_personnes(
    db: Session, plan: PlanIndex, bilan: BilanImport, utilisateur: str | None
) -> None:
    assert bilan.lot is not None
    for lp in plan.personnes:
        if lp.verdict != Verdict.NOUVELLE:
            continue
        if lp.existante is not None:
            for forme, genre in lp.variantes_nouvelles:
                if ajouter_variante(
                    db, lp.existante, forme, genre=genre, lot_id=bilan.lot.id
                ):
                    bilan.variantes += 1
            continue
        personne = creer_personne(
            db,
            lp.forme_retenue,
            naissance=lp.naissance,
            mort=lp.mort,
            liens=lp.liens,
            lot_id=bilan.lot.id,
            utilisateur=utilisateur,
        )
        bilan.personnes += 1
        for forme, genre in lp.variantes:
            if ajouter_variante(db, personne, forme, genre=genre, lot_id=bilan.lot.id):
                bilan.variantes += 1


# ---------------------------------------------------------------------------
# Périmètre (CLI)
# ---------------------------------------------------------------------------


def sources_des_items(
    items: list[Item], profil: ProfilIndex
) -> tuple[list[Source], list[str]]:
    """Les annexes à lire dans chaque item, et les items qui n'en ont pas."""
    sources: list[Source] = []
    sans: list[str] = []
    for item in items:
        annexes = annexes_de(item, profil)
        if not annexes:
            sans.append(item.cote)
        sources.extend(Source(nom=f.nom_fichier, item=item, fichier=f) for f in annexes)
    return sources, sans


# ---------------------------------------------------------------------------
# Formulaire web
# ---------------------------------------------------------------------------

#: Champs texte d'un profil saisis tels quels depuis un formulaire.
CHAMPS_FORMULAIRE = (
    "forme",
    "feuille",
    "certitude",
    "colonne_image",
    "correspondance_image",
    "colonne_personne",
    "separateur_personnes",
    "colonne_role",
    "role",
    "colonne_page_imprimee",
    "colonne_titre",
    "type_piece",
    "type_piece_ours",
    "colonne_forme",
    "separateur_formes",
    "marqueur_pseudonyme",
    "colonne_nom",
    "colonne_prenom",
    "colonne_naissance",
    "colonne_mort",
    "colonne_forme_retenue",
    "colonne_liens",
)


def lire_table_roles(texte: str) -> dict[str, str]:
    """« intitulé = libellé », une correspondance par ligne ; une ligne sans
    libellé est ignorée (l'intitulé restera inconnu, donc montré)."""
    roles = {}
    for ligne in texte.splitlines():
        intitule, _, libelle = ligne.partition("=")
        if intitule.strip() and libelle.strip():
            roles[intitule.strip()] = libelle.strip()
    return roles


def ecrire_table_roles(
    roles: dict[str, str], intitules: list[str] | None = None
) -> str:
    """La table pour le formulaire, avec une ligne vide par intitulé lu qui
    n'y figure pas encore (à compléter)."""
    lignes = [f"{k} = {v}" for k, v in roles.items()]
    connus = {cle_nom(k) for k in roles}
    lignes += [f"{i} = " for i in intitules or [] if cle_nom(i) not in connus]
    return "\n".join(lignes)


def profil_depuis_formulaire(valeurs: dict[str, str]) -> ProfilIndex:
    donnees: dict[str, Any] = {
        nom: valeurs[nom].strip() or None
        for nom in CHAMPS_FORMULAIRE
        if nom in valeurs and valeurs[nom] is not None
    }
    # Un séparateur peut être une espace significative (« / ») : pas de strip.
    for nom in ("separateur_personnes", "separateur_formes"):
        if valeurs.get(nom):
            donnees[nom] = valeurs[nom]
    for nom in ("type_piece", "type_piece_ours", "certitude", "correspondance_image"):
        if donnees.get(nom) is None:
            donnees.pop(nom, None)
    if valeurs.get("roles"):
        donnees["roles"] = lire_table_roles(valeurs["roles"])
    if valeurs.get("cles"):
        donnees["cles"] = [c.strip() for c in valeurs["cles"].split(",") if c.strip()]
    try:
        return ProfilIndex.model_validate(donnees)
    except ValidationError as exc:
        messages = "; ".join(
            e["msg"].removeprefix("Value error, ") for e in exc.errors()
        )
        raise ProfilIndexInvalide(messages) from exc


_INDICES_COLONNES = {
    "colonne_image": ("image", "fichier", "codigo", "code", "vue", "scan"),
    "colonne_personne": (
        "graficos",
        "auteur",
        "dessinateur",
        "personne",
        "nom",
        "artiste",
    ),
    "colonne_page_imprimee": ("pagina", "page", "folio"),
    "colonne_role": ("role", "fonction"),
    "colonne_forme": ("pseudo", "publie", "forme", "signature"),
    "colonne_nom": ("nom",),
    "colonne_prenom": ("prenom",),
    "colonne_naissance": ("naissance", "ne"),
    "colonne_mort": ("mort", "deces"),
    "colonne_forme_retenue": ("afnor", "retenue", "normalise"),
    "colonne_liens": ("lien", "url", "web"),
}


def proposer_colonnes(entetes: list[str], forme: str) -> dict[str, str]:
    """Colonnes proposées d'après leur nom (à vérifier dans le formulaire)."""
    champs = {
        "tableau": (
            "colonne_image",
            "colonne_personne",
            "colonne_page_imprimee",
            "colonne_role",
        ),
        "personnes": (
            "colonne_forme",
            "colonne_nom",
            "colonne_prenom",
            "colonne_naissance",
            "colonne_mort",
            "colonne_forme_retenue",
            "colonne_liens",
        ),
    }.get(forme, ())
    pris: set[str] = set()
    proposes = {}
    for champ in champs:
        for entete in entetes:
            cle = cle_nom(entete)
            if entete in pris:
                continue
            if any(indice in cle for indice in _INDICES_COLONNES[champ]):
                proposes[champ] = entete
                pris.add(entete)
                break
    return proposes


def intitules_ours(chemin: Path, cles: list[str]) -> list[str]:
    """Les intitulés de rôle lus dans un ours (« rôle : nom »), dans l'ordre."""
    if chemin.stat().st_size > TAILLE_MAX_JSON:
        return []
    try:
        donnees = json.loads(chemin.read_text(encoding="utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return []
    if isinstance(donnees, list) and len(donnees) == 1:
        donnees = donnees[0]
    if not isinstance(donnees, dict):
        return []
    vus: dict[str, None] = {}
    for cle in cles:
        valeurs = donnees.get(cle) or []
        for entree in valeurs if isinstance(valeurs, list) else [valeurs]:
            m = _ENTREE_OURS.match(str(entree))
            if m:
                vus.setdefault(m["role"], None)
    return list(vus)


def forme_par_defaut(nom_fichier: str) -> str:
    return "ours" if nom_fichier.lower().endswith(".json") else "tableau"
