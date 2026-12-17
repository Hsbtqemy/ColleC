"""Reconnaissance des zones de transcription (TRA-1, lot 5 bis).

Deux passes, lancées de la page de transcription, synchrones :

- **une zone** (« Reconnaître ») : la zone en cours, vide ou d'un texte
  machine (couche PDF, passe précédente) ; une zone **retouchée** à la main
  est refusée (`ZoneRetouchee`) : il faut la vider pour la relancer ;
- **les zones vides d'une page** (« Reconnaître les zones vides ») : jamais
  une zone qui a un texte, quelle qu'en soit l'origine.

Une page **verrouillée** est écartée des deux (`PageVerrouillee`), comme de
toute passe automatique (cadrage § 4) ; ses zones se saisissent toujours à
la main.

Le texte lu garde son origine dans le `generator` du corps, `ocr:<moteur>`,
qu'une retouche efface comme celui de la couche PDF ; la page se recompose.
L'image vient du binaire de la page (fichier local, sinon copie de Nakala
gardée en cache) : une page de PDF se rend à 300 dpi, l'espace de ses
pixels de référence ; une image se découpe à l'échelle de son espace de
référence. La lecture (`moteur_ocr`) se fait hors transaction : ce qui a
changé pendant ce temps se relit avant d'écrire.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from archives_tool.api.services import moteur_ocr
from archives_tool.api.services.conflits import (
    ConflitVersion,
    verifier_et_incrementer_version,
)
from archives_tool.api.services.pages_pdf import PIXELS_MAX, est_pdf
from archives_tool.api.services.texte_extraction import (
    DPI_REFERENCE,
    VERROU_PDFIUM,
    AccesBinaires,
    BinaireIndisponible,
    ouvrir_binaire,
)
from archives_tool.api.services.texte_pages import lire_page
from archives_tool.api.services.transcription import (
    Cadre,
    Reference,
    corps_zone,
    generateur_zone,
    lire_zone,
    marquer_modifiee,
    recomposer,
    texte_zone,
    zones_de_page,
)
from archives_tool.models import AnnotationRegion, Fichier, PageFichier

if TYPE_CHECKING:
    from PIL.Image import Image

#: Préfixe du `generator` d'un texte lu par un moteur : `ocr:rapidocr`.
PREFIXE_OCR = "ocr:"

MESSAGE_ZONE_RETOUCHEE = (
    "Cette zone a été retouchée à la main : la reconnaissance ne remplace "
    "pas un texte saisi. Videz-la pour la relancer."
)
MESSAGE_PAGE_VERROUILLEE = (
    "Cette page est verrouillée : la reconnaissance ne l'écrit pas. "
    "Déverrouillez-la d'abord (texte de la page, dans la visionneuse)."
)


class ZoneRetouchee(Exception):
    """La zone a un texte retouché à la main : aucune passe ne l'écrase."""

    def __init__(self) -> None:
        super().__init__(MESSAGE_ZONE_RETOUCHEE)


class PageVerrouillee(Exception):
    """La page est verrouillée : aucune passe ne l'écrit."""

    def __init__(self) -> None:
        super().__init__(MESSAGE_PAGE_VERROUILLEE)


class ImageIndisponible(Exception):
    """L'image de la page n'a pu être lue (ni fichier local ni Nakala,
    binaire illisible)."""


@dataclass(frozen=True)
class Bilan:
    """Une passe sur les zones vides : combien l'étaient, combien ont reçu
    un texte."""

    vides: int
    lues: int


def est_retouchee(zone: AnnotationRegion) -> bool:
    return bool(texte_zone(zone)) and generateur_zone(zone) is None


def _page_ouverte(db: Session, fichier_id: int, numero: int) -> PageFichier | None:
    """La page, si aucun verrou ne l'écarte des passes."""
    page = lire_page(db, fichier_id, numero)
    if page is not None and page.verrouillee:
        raise PageVerrouillee()
    return page


# ---------------------------------------------------------------------------
# Passes
# ---------------------------------------------------------------------------


def reconnaitre_zone(
    db: Session,
    zone_id: int,
    *,
    version: int | None,
    reference: Reference | None = None,
    acces: AccesBinaires | None = None,
    utilisateur: str | None = None,
) -> AnnotationRegion:
    """Lit le texte d'une zone et l'y écrit (`ocr:<moteur>`), puis recompose
    la page. Lève `ZoneRetouchee`, `PageVerrouillee`, `ConflitVersion` (la
    zone a changé, avant ou pendant la lecture), `ImageIndisponible`,
    `MoteurIndisponible`. Committe."""
    zone = lire_zone(db, zone_id)
    attendue = zone.version if version is None else version
    if attendue != zone.version:
        raise ConflitVersion(version_attendue=attendue, version_actuelle=zone.version)
    if est_retouchee(zone):
        raise ZoneRetouchee()
    fichier = db.get(Fichier, zone.fichier_id)
    page = _page_ouverte(db, zone.fichier_id, zone.page)
    images = images_des_cadres(
        fichier, zone.page, page, [Cadre.lire(zone.selecteur)], reference, acces
    )
    nom, (texte,) = moteur_ocr.lire_images(images)

    db.rollback()  # relire ce qui a changé pendant la lecture
    zone = lire_zone(db, zone_id)
    verifier_et_incrementer_version(zone, SimpleNamespace(version=attendue))
    _page_ouverte(db, zone.fichier_id, zone.page)
    zone.corps = corps_zone(texte, PREFIXE_OCR + nom)
    marquer_modifiee(zone, utilisateur)
    db.flush()
    recomposer(db, zone.fichier_id, zone.page, utilisateur)
    db.commit()
    db.refresh(zone)
    return zone


def reconnaitre_zones_vides(
    db: Session,
    fichier: Fichier,
    numero: int,
    *,
    reference: Reference | None = None,
    acces: AccesBinaires | None = None,
    utilisateur: str | None = None,
) -> Bilan:
    """Lit les zones sans texte de la page et écrit ce qui a été lu ; une
    zone écrite pendant la lecture est laissée. Lève `PageVerrouillee`.
    Committe."""
    page = _page_ouverte(db, fichier.id, numero)
    vides = [z for z in zones_de_page(db, fichier.id, numero) if not texte_zone(z)]
    if not vides:
        return Bilan(vides=0, lues=0)
    ids = [z.id for z in vides]
    cadres = [Cadre.lire(z.selecteur) for z in vides]
    images = images_des_cadres(fichier, numero, page, cadres, reference, acces)
    nom, textes = moteur_ocr.lire_images(images)

    db.rollback()
    _page_ouverte(db, fichier.id, numero)
    lues = 0
    for zone_id, texte in zip(ids, textes, strict=True):
        zone = db.get(AnnotationRegion, zone_id)
        if zone is None or not texte or texte_zone(zone):
            continue
        zone.corps = corps_zone(texte, PREFIXE_OCR + nom)
        zone.version = (zone.version or 1) + 1
        marquer_modifiee(zone, utilisateur)
        lues += 1
    if lues:
        db.flush()
        recomposer(db, fichier.id, numero, utilisateur)
        db.commit()
    return Bilan(vides=len(ids), lues=lues)


# ---------------------------------------------------------------------------
# Images des zones
# ---------------------------------------------------------------------------


def images_des_cadres(
    fichier: Fichier,
    numero: int,
    page: PageFichier | None,
    cadres: Sequence[Cadre],
    reference: Reference | None,
    acces: AccesBinaires | None,
) -> list[Image]:
    """L'image de chaque cadre (pixels de référence) dans le binaire de la
    page. Lève `ImageIndisponible`."""
    if acces is None:
        raise ImageIndisponible("Aucun accès aux fichiers de cette instance.")
    try:
        with ouvrir_binaire(fichier, acces) as chemin:
            if est_pdf(fichier.nom_fichier):
                return decouper_page_pdf(chemin, numero, cadres)
            largeur_ref = (
                (reference.largeur if reference else None)
                or fichier.largeur_px
                or (page.largeur_px if page else None)
            )
            return decouper_image(chemin, cadres, largeur_ref)
    except ImageIndisponible:
        raise
    except BinaireIndisponible as exc:
        raise ImageIndisponible(f"L'image de la page est introuvable ({exc}).") from exc
    except Exception as exc:  # noqa: BLE001 — binaire illisible (Pillow, PDFium)
        raise ImageIndisponible(f"L'image de la page est illisible ({exc}).") from exc


def decouper_page_pdf(
    chemin: Path, numero: int, cadres: Sequence[Cadre]
) -> list[Image]:
    """Rend chaque cadre d'une page de PDF à 300 dpi (moins si la zone
    dépasserait `PIXELS_MAX`)."""
    import pypdfium2 as pdfium  # import paresseux : bibliothèque native.

    echelle = DPI_REFERENCE / 72
    images = []
    with VERROU_PDFIUM:
        pdf = pdfium.PdfDocument(chemin)
        try:
            if not 1 <= numero <= len(pdf):
                raise ImageIndisponible(f"Le PDF n'a pas de page {numero}.")
            page = pdf[numero - 1]
            try:
                largeur_pt, hauteur_pt = page.get_size()
                for c in cadres:
                    gauche = min(c.x / echelle, largeur_pt)
                    haut = min(c.y / echelle, hauteur_pt)
                    droite = min((c.x + c.w) / echelle, largeur_pt)
                    bas = min((c.y + c.h) / echelle, hauteur_pt)
                    aire = (droite - gauche) * (bas - haut) * echelle**2
                    rendu = echelle * min(1.0, math.sqrt(PIXELS_MAX / max(aire, 1)))
                    # `crop` : ce qu'on retire de chaque bord, en points
                    # (gauche, bas, droite, haut).
                    bitmap = page.render(
                        scale=rendu,
                        crop=(gauche, hauteur_pt - bas, largeur_pt - droite, haut),
                    )
                    try:
                        images.append(bitmap.to_pil().convert("RGB"))
                    finally:
                        bitmap.close()
            finally:
                page.close()
        finally:
            pdf.close()
    return images


def decouper_image(
    chemin: Path, cadres: Sequence[Cadre], largeur_ref: int | None
) -> list[Image]:
    """Découpe chaque cadre dans l'image ; `largeur_ref` : la largeur de
    l'espace de référence (celle de l'image si inconnue)."""
    from PIL import Image as Pil

    with Pil.open(chemin) as image:
        image.load()
        echelle = image.width / largeur_ref if largeur_ref else 1.0
        images = []
        for c in cadres:
            boite = (
                max(0, round(c.x * echelle)),
                max(0, round(c.y * echelle)),
                min(image.width, round((c.x + c.w) * echelle)),
                min(image.height, round((c.y + c.h) * echelle)),
            )
            if boite[2] <= boite[0] or boite[3] <= boite[1]:
                raise ImageIndisponible("La zone sort de l'image.")
            images.append(image.crop(boite).convert("RGB"))
    return images
