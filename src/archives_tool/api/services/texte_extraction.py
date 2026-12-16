"""Extraction du texte des pages d'un item (TRA-1, lot Texte).

Deux sources dans ce lot, dans cet ordre (note de cadrage § 4) :

1. **La couche texte d'un PDF** déjà océrisé, lue par pypdfium2 (déjà une
   dépendance ; pdfplumber écarté après essai sur Por Favor). Si l'item porte
   aussi les images des mêmes pages, PDF et images s'**apparient** (page *n* =
   image *n*) et le texte va sur l'image, avec sa provenance ; sinon il va sur
   les pages du PDF.
2. **La description Nakala d'une image**, qui sert souvent de transcription.
   Jamais celle d'un PDF (une description pour N pages).

Le binaire d'un PDF se lit sur disque s'il est local, sinon il se télécharge
de Nakala dans un **fichier temporaire**, effacé après lecture (décidé le
2026-12-16 ; le cache persistant viendra avec le rendu des pages, lot 3).

`planifier_texte_item` calcule tout sans écrire (l'aperçu) ;
`appliquer_plan` écrit selon la règle de remplissage de `texte_pages`.
"""

from __future__ import annotations

import importlib.metadata
import re
import tempfile
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from archives_tool.api.services.texte_pages import (
    Ecriture,
    ecrire_texte_automatique,
    evaluer_ecriture,
    lire_page,
    normaliser_texte,
)
from archives_tool.config import NakalaConfig
from archives_tool.files.nakala import est_extension_image_iiif, vers_data
from archives_tool.files.paths import resoudre_chemin
from archives_tool.models import EtatFichier, Fichier, Item, RoleFichier, SourceTexte

#: Résolution de l'espace de référence d'une page de PDF (cadrage § 3).
DPI_REFERENCE = 300
#: Plafond d'un binaire téléchargé : au-delà, on s'arrête (disque, mémoire).
TAILLE_MAX_TELECHARGEMENT = 1024 * 1024 * 1024
TIMEOUT_TELECHARGEMENT = 120.0


def moteur_pdf() -> str:
    """Extracteur et sa version, rangés dans `texte_moteur`."""
    return f"pypdfium2 {importlib.metadata.version('pypdfium2')}"


class BinaireIndisponible(Exception):
    """Le binaire d'un fichier n'a pu être ni trouvé sur disque ni
    téléchargé ; le message dit pourquoi."""


@dataclass(frozen=True)
class AccesBinaires:
    """Où chercher les binaires : les racines locales, puis Nakala.

    La clé Nakala n'est envoyée qu'à l'hôte de la config (une donnée
    publique se télécharge sans clé). `transport` : pour les tests."""

    racines: dict[str, Path] = field(default_factory=dict)
    nakala: NakalaConfig | None = None
    transport: httpx.BaseTransport | None = None


@dataclass(frozen=True)
class PageExtraite:
    numero: int
    texte: str | None
    largeur_pt: float
    hauteur_pt: float


@dataclass(frozen=True)
class Appariement:
    """Appariement d'un PDF avec les images des mêmes pages. `refus` dit
    pourquoi il n'a pas lieu ; `note` signale une bizarrerie sans bloquer."""

    pdf: Fichier
    nb_pages: int
    images: tuple[Fichier, ...]
    refus: str | None = None
    note: str | None = None

    @property
    def accepte(self) -> bool:
        return self.refus is None


@dataclass
class PagePrevue:
    """Une écriture prévue : le texte d'une page, sa source, sa cible."""

    fichier: Fichier
    numero: int
    texte: str | None
    source: str
    moteur: str | None
    verdict: Ecriture
    provenance: str
    largeur_px: int | None = None
    hauteur_px: int | None = None


@dataclass
class PlanTexteItem:
    item: Item
    pages: list[PagePrevue] = field(default_factory=list)
    appariements: list[Appariement] = field(default_factory=list)
    erreurs: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def nombre(self, verdict: Ecriture) -> int:
        return sum(1 for p in self.pages if p.verdict is verdict)

    @property
    def a_ecrire(self) -> list[PagePrevue]:
        return [p for p in self.pages if p.verdict is Ecriture.ECRIT]


# ---------------------------------------------------------------------------
# Binaire : local, ou téléchargé de Nakala en temporaire
# ---------------------------------------------------------------------------


@contextmanager
def ouvrir_binaire(fichier: Fichier, acces: AccesBinaires) -> Iterator[Path]:
    """Chemin lisible du binaire de `fichier` le temps du bloc : le fichier
    local s'il existe, sinon une copie temporaire téléchargée de Nakala,
    effacée à la sortie."""
    local = _chemin_local(fichier, acces.racines)
    if local is not None:
        yield local
        return
    url = vers_data(fichier.iiif_url_nakala or "")
    if url is None:
        raise BinaireIndisponible("ni fichier local ni source Nakala")
    with tempfile.TemporaryDirectory(prefix="collec-texte-") as dossier:
        cible = Path(dossier) / "binaire"
        _telecharger(url, cible, acces)
        yield cible


def _chemin_local(fichier: Fichier, racines: dict[str, Path]) -> Path | None:
    if not (fichier.racine and fichier.chemin_relatif):
        return None
    try:
        chemin = resoudre_chemin(racines, fichier.racine, fichier.chemin_relatif)
    except (KeyError, ValueError):
        return None
    return chemin if chemin.is_file() else None


def _telecharger(url: str, cible: Path, acces: AccesBinaires) -> None:
    """GET du binaire, sans suivre de redirection (anti-SSRF, comme le client
    Nakala) ; la clé n'est jointe que pour l'hôte de la config."""
    entetes: dict[str, str] = {}
    n = acces.nakala
    if n is not None and n.api_key and _meme_hote(url, n.base_url):
        entetes["X-API-KEY"] = n.api_key
    try:
        with httpx.Client(
            follow_redirects=False,
            timeout=TIMEOUT_TELECHARGEMENT,
            verify=n.verify_ssl if n is not None else True,
            transport=acces.transport,
        ) as client:
            with client.stream("GET", url, headers=entetes) as reponse:
                if reponse.status_code != 200:
                    raise BinaireIndisponible(
                        f"Nakala répond {reponse.status_code} au téléchargement"
                    )
                _ecrire_flux(reponse, cible)
    except httpx.HTTPError as exc:
        raise BinaireIndisponible(f"téléchargement impossible ({exc})") from exc


def _ecrire_flux(reponse: httpx.Response, cible: Path) -> None:
    total = 0
    with cible.open("wb") as sortie:
        for morceau in reponse.iter_bytes():
            total += len(morceau)
            if total > TAILLE_MAX_TELECHARGEMENT:
                raise BinaireIndisponible("binaire trop lourd (plus de 1 Go)")
            sortie.write(morceau)


def _meme_hote(url: str, base_url: str) -> bool:
    return (urlsplit(url).hostname or "").lower() == (
        urlsplit(base_url).hostname or ""
    ).lower()


# ---------------------------------------------------------------------------
# Couche texte d'un PDF
# ---------------------------------------------------------------------------


def extraire_couche_pdf(chemin: Path) -> list[PageExtraite]:
    """Texte de chaque page d'un PDF, normalisé, avec sa taille en points.
    Une page sans couche texte donne `texte=None`."""
    import pypdfium2 as pdfium  # import paresseux : bibliothèque native.

    pdf = pdfium.PdfDocument(chemin)
    try:
        pages: list[PageExtraite] = []
        for indice in range(len(pdf)):
            page = pdf[indice]
            textpage = page.get_textpage()
            try:
                brut = textpage.get_text_range()
                largeur, hauteur = page.get_size()
            finally:
                textpage.close()
                page.close()
            pages.append(
                PageExtraite(indice + 1, normaliser_texte(brut), largeur, hauteur)
            )
        return pages
    finally:
        pdf.close()


def pixels_reference(points: float) -> int:
    """Points d'une page de PDF → pixels à 300 dpi."""
    return round(points * DPI_REFERENCE / 72)


# ---------------------------------------------------------------------------
# Appariement PDF ↔ images
# ---------------------------------------------------------------------------

_NUMERO_FINAL = re.compile(r"^(?P<prefixe>.*?)[\s._-]*(?P<numero>\d+)$")


def apparier(pdf: Fichier, nb_pages: int, images: list[Fichier]) -> Appariement:
    """Apparie la page *n* du PDF à l'image *n*, seulement si le PDF a autant
    de pages que l'item d'images et, quand les noms des images finissent par
    un numéro, si ces numéros suivent les pages (1, 2, 3…)."""
    if nb_pages != len(images):
        return Appariement(
            pdf,
            nb_pages,
            (),
            refus=f"le PDF a {nb_pages} page(s), l'item {len(images)} image(s)",
        )
    decoupes = [_NUMERO_FINAL.match(_radical(f.nom_fichier)) for f in images]
    if all(decoupes):
        numeros = [int(m["numero"]) for m in decoupes]  # type: ignore[index]
        if numeros != list(range(1, nb_pages + 1)):
            return Appariement(
                pdf,
                nb_pages,
                (),
                refus="les numéros des noms d'images ne suivent pas les pages",
            )
        note = _note_prefixe(pdf, {m["prefixe"] for m in decoupes})  # type: ignore[index]
        return Appariement(pdf, nb_pages, tuple(images), note=note)
    return Appariement(pdf, nb_pages, tuple(images))


def _radical(nom: str) -> str:
    return unicodedata.normalize("NFC", PurePosixPath(nom).stem).casefold()


def _note_prefixe(pdf: Fichier, prefixes: set[str]) -> str | None:
    if len(prefixes) == 1 and prefixes != {_radical(pdf.nom_fichier)}:
        return "les noms des images ne reprennent pas celui du PDF"
    return None


# ---------------------------------------------------------------------------
# Plan d'un item et application
# ---------------------------------------------------------------------------


def _est_pdf(f: Fichier) -> bool:
    return f.nom_fichier.lower().endswith(".pdf")


def _est_image_page(f: Fichier) -> bool:
    return (
        f.role == RoleFichier.PAGE.value
        and not _est_pdf(f)
        and est_extension_image_iiif(f.nom_fichier)
    )


def planifier_texte_item(
    db: Session,
    item: Item,
    acces: AccesBinaires,
    *,
    remplacer_machine: bool = False,
) -> PlanTexteItem:
    """Ce que l'extraction écrirait pour `item`, sans rien écrire (l'aperçu).
    Télécharge les PDF qui ne sont pas sur disque."""
    plan = PlanTexteItem(item=item)
    actifs = sorted(
        (f for f in item.fichiers if f.etat == EtatFichier.ACTIF.value),
        key=lambda f: f.ordre,
    )
    images = [f for f in actifs if _est_image_page(f)]
    pdfs = [f for f in actifs if _est_pdf(f) and f.role != RoleFichier.ANNEXE.value]
    if len(pdfs) > 1 and images:
        plan.notes.append(
            f"{len(pdfs)} PDF dans l'item : pas d'appariement avec les images, "
            "le texte va sur les pages de chaque PDF"
        )
    for pdf in pdfs:
        _planifier_pdf(plan, pdf, images if len(pdfs) == 1 else [], acces)
    _planifier_descriptions(plan, images)
    for prevue in plan.pages:
        prevue.verdict = evaluer_ecriture(
            lire_page(db, prevue.fichier.id, prevue.numero),
            prevue.texte,
            source=prevue.source,
            remplacer_machine=remplacer_machine,
        )
    return plan


def _planifier_pdf(
    plan: PlanTexteItem, pdf: Fichier, images: list[Fichier], acces: AccesBinaires
) -> None:
    try:
        with ouvrir_binaire(pdf, acces) as chemin:
            extraites = extraire_couche_pdf(chemin)
    except BinaireIndisponible as exc:
        plan.erreurs.append(f"{pdf.nom_fichier} : {exc}")
        return
    except Exception as exc:  # noqa: BLE001 — PDF illisible (PdfiumError…)
        plan.erreurs.append(f"{pdf.nom_fichier} : PDF illisible ({exc})")
        return
    appariement = apparier(pdf, len(extraites), images) if images else None
    if appariement is not None:
        plan.appariements.append(appariement)
    moteur = moteur_pdf()
    for page in extraites:
        if appariement is not None and appariement.accepte:
            image = appariement.images[page.numero - 1]
            plan.pages.append(
                PagePrevue(
                    fichier=image,
                    numero=1,
                    texte=page.texte,
                    source=SourceTexte.PDF.value,
                    moteur=f"{moteur} · {pdf.nom_fichier} p. {page.numero}",
                    verdict=Ecriture.VIDE,
                    provenance=f"{pdf.nom_fichier} p. {page.numero}",
                )
            )
        else:
            plan.pages.append(
                PagePrevue(
                    fichier=pdf,
                    numero=page.numero,
                    texte=page.texte,
                    source=SourceTexte.PDF.value,
                    moteur=moteur,
                    verdict=Ecriture.VIDE,
                    provenance=f"p. {page.numero}",
                    largeur_px=pixels_reference(page.largeur_pt),
                    hauteur_px=pixels_reference(page.hauteur_pt),
                )
            )


def _planifier_descriptions(plan: PlanTexteItem, images: list[Fichier]) -> None:
    """La description Nakala d'une image, pour les images que la couche d'un
    PDF ne remplit pas déjà dans ce plan (le PDF passe d'abord)."""
    deja = {id(p.fichier) for p in plan.pages if p.texte}
    for image in images:
        if id(image) in deja or not image.description_externe:
            continue
        plan.pages.append(
            PagePrevue(
                fichier=image,
                numero=1,
                texte=normaliser_texte(image.description_externe),
                source=SourceTexte.NAKALA.value,
                moteur=None,
                verdict=Ecriture.VIDE,
                provenance="description sur Nakala",
            )
        )


@dataclass
class BilanTexte:
    """Pages écrites et écartées par une application."""

    ecrites: int = 0
    ecartees: dict[Ecriture, int] = field(default_factory=dict)


def appliquer_plan(
    db: Session,
    plan: PlanTexteItem,
    *,
    remplacer_machine: bool = False,
    utilisateur: str | None = None,
) -> BilanTexte:
    """Écrit les pages du plan selon la règle de remplissage (réévaluée page
    par page au moment d'écrire). Ne committe pas."""
    bilan = BilanTexte()
    for prevue in plan.pages:
        verdict = ecrire_texte_automatique(
            db,
            prevue.fichier,
            prevue.numero,
            prevue.texte,
            source=prevue.source,
            moteur=prevue.moteur,
            remplacer_machine=remplacer_machine,
            utilisateur=utilisateur,
        )
        if verdict is Ecriture.ECRIT:
            bilan.ecrites += 1
            _poser_dimensions(db, prevue)
        else:
            bilan.ecartees[verdict] = bilan.ecartees.get(verdict, 0) + 1
    return bilan


def _poser_dimensions(db: Session, prevue: PagePrevue) -> None:
    if prevue.largeur_px is None:
        return
    page = lire_page(db, prevue.fichier.id, prevue.numero)
    if page is not None and page.largeur_px is None:
        page.largeur_px = prevue.largeur_px
        page.hauteur_px = prevue.hauteur_px


def items_a_traiter(
    db: Session,
    *,
    fonds_cote: str | None = None,
    collection_cote: str | None = None,
    item_cote: str | None = None,
) -> list[Item]:
    """Items d'un périmètre : un fonds entier (`fonds_cote` seul), une
    collection et ses sous-collections, ou un item ; `fonds_cote` avec une
    collection ou un item désambiguïse une cote partagée. Lève `ValueError`
    sur une combinaison invalide, `*Introuvable` sur une cote inconnue."""
    from sqlalchemy import select

    from archives_tool.api.services.arbre_collections import filtre_perimetre
    from archives_tool.api.services.collections import lire_collection_par_cote
    from archives_tool.api.services.fonds import lire_fonds_par_cote
    from archives_tool.api.services.items import lire_item_par_cote

    if collection_cote is not None and item_cote is not None:
        raise ValueError("--collection et --item s'excluent.")
    fonds = lire_fonds_par_cote(db, fonds_cote) if fonds_cote else None
    fonds_id = fonds.id if fonds is not None else None
    if item_cote is not None:
        if fonds_id is None:
            raise ValueError(
                "--item demande --fonds (la cote d'un item est unique par fonds)."
            )
        return [lire_item_par_cote(db, item_cote, fonds_id=fonds_id)]
    if collection_cote is not None:
        collection = lire_collection_par_cote(db, collection_cote, fonds_id=fonds_id)
        condition = filtre_perimetre(collection.id)
    elif fonds is not None:
        condition = Item.fonds_id == fonds.id
    else:
        raise ValueError("Donner --fonds, --collection ou --item.")
    return list(db.scalars(select(Item).where(condition).order_by(Item.cote)).all())
