"""Mode transcription : zones de transcription d'une page (TRA-1, lot 5).

Une zone de transcription est une `AnnotationRegion` de la page (`fichier_id`,
`page`), un rectangle en pixels de référence (`xywh=pixel:…`, cadrage § 3),
de motivation W3C **`supplementing`** (celle des transcriptions dans IIIF
Presentation 3). Son texte est un corps `TextualBody` de même `purpose` ; un
texte écrit par une machine (la couche texte d'un PDF, plus tard un moteur)
garde son origine dans le `generator` du corps, qu'une retouche efface.

**Recomposition** (§ 1, confirmée avant le code). Dès qu'une page a des
zones de transcription, son texte est fait de leurs textes, dans l'ordre,
séparés par une ligne vide, source `zones`. Aucune passe ne l'écrit plus, la
saisie d'un bloc est refusée (`texte_pages.TexteEnZones`) ; la recomposition
passe par le même chemin que les autres écritures, si bien que les
commentaires sur un passage se réancrent. Sur une page déjà écrite, la
première zone n'est créée que sur confirmation (`TexteARemplacer`). La
dernière zone supprimée, le texte reste, saisi à la main.

**Ordre** (§ 1). Une nouvelle zone se range d'après sa position : avant la
première zone, dans l'ordre courant, qui commence plus bas qu'elle, ou à la
même hauteur plus à droite. L'ordre se corrige ensuite à la main (monter,
descendre).

**Pré-remplissage**. Quand le texte de la page vient de la couche texte d'un
PDF (la page d'un PDF, ou une image appariée à une page de PDF, dont
`texte_moteur` garde la provenance), une zone neuve reçoit le texte de la
couche qu'elle couvre (pypdfium2, `get_text_bounded`), et le reçoit à nouveau
quand on la retrace tant qu'elle n'est pas retouchée. Le pré-remplissage est
un confort : un PDF indisponible ne l'empêche pas de créer la zone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services._erreurs import EntiteIntrouvable, FormulaireInvalide
from archives_tool.api.services.commentaires import reancrer_passages
from archives_tool.api.services.conflits import (
    convertir_stale_data,
    verifier_et_incrementer_version,
)
from archives_tool.api.services.pages_pdf import est_pdf
from archives_tool.api.services.texte_extraction import (
    VERROU_PDFIUM,
    AccesBinaires,
    BinaireIndisponible,
    ouvrir_binaire,
    pixels_reference,
)
from archives_tool.api.services.texte_pages import lire_page, normaliser_texte
from archives_tool.models import AnnotationRegion, Fichier, PageFichier, SourceTexte

#: Motivation et `purpose` W3C d'une zone de transcription.
MOTIVATION_TRANSCRIPTION = "supplementing"
#: `generator` d'un texte tiré de la couche texte d'un PDF.
GENERATEUR_PDF = "pdf"
#: Plus petit côté d'une zone, en pixels de référence.
COTE_MIN = 4
TEXTE_ZONE_MAX = 20_000

_FRAGMENT = re.compile(
    r"^xywh=(?:pixel:)?(\d+(?:\.\d+)?),(\d+(?:\.\d+)?),(\d+(?:\.\d+)?),(\d+(?:\.\d+)?)$"
)
#: Provenance d'un texte d'image apparié : « pypdfium2 4.x · num.pdf p. 3 ».
_PROVENANCE_PDF = re.compile(r" · (?P<nom>.+) p\. (?P<page>\d+)$")

MESSAGE_ZONE_CHANGEE = (
    "Cette zone a été modifiée ailleurs depuis son ouverture : "
    "voyez la version enregistrée avant d'écrire."
)


class ZoneIntrouvable(EntiteIntrouvable):
    """Zone de transcription inexistante (ou une autre annotation)."""


class ZoneInvalide(FormulaireInvalide):
    """Cadre ou texte d'une zone refusé ; `erreurs` dit pourquoi."""


class TexteARemplacer(Exception):
    """La page a déjà un texte : la première zone le remplacera. Ne se crée
    que sur confirmation (`remplacer=True`)."""

    def __init__(self, page: PageFichier) -> None:
        self.page = page
        retouche = " (saisi ou retouché à la main)" if page.texte_touche else ""
        super().__init__(
            f"Cette page a déjà un texte{retouche}. Tracer une zone de "
            "transcription le remplacera par le texte des zones : continuer ?"
        )


@dataclass(frozen=True)
class Cadre:
    """Rectangle d'une zone, en pixels de référence de la page."""

    x: int
    y: int
    w: int
    h: int

    @classmethod
    def lire(cls, selecteur: str) -> Cadre:
        m = _FRAGMENT.match(selecteur.strip())
        if m is None:
            raise ValueError(f"sélecteur inattendu : {selecteur!r}")
        x, y, w, h = (round(float(v)) for v in m.groups())
        return cls(x, y, w, h)

    def en_fragment(self) -> str:
        return f"xywh=pixel:{self.x},{self.y},{self.w},{self.h}"


@dataclass(frozen=True)
class Reference:
    """Taille de l'espace de référence de la page (pixels), si connue."""

    largeur: int
    hauteur: int


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


def est_zone_transcription(annotation: AnnotationRegion) -> bool:
    return annotation.motivation == MOTIVATION_TRANSCRIPTION


def zones_de_page(db: Session, fichier_id: int, numero: int) -> list[AnnotationRegion]:
    """Les zones de transcription d'une page, dans l'ordre de lecture."""
    return list(
        db.scalars(
            select(AnnotationRegion)
            .where(
                AnnotationRegion.fichier_id == fichier_id,
                AnnotationRegion.page == numero,
                AnnotationRegion.motivation == MOTIVATION_TRANSCRIPTION,
            )
            .order_by(AnnotationRegion.ordre, AnnotationRegion.id)
        )
    )


def _corps_texte(zone: AnnotationRegion) -> dict[str, Any] | None:
    for corps in zone.corps or []:
        if corps.get("purpose") == MOTIVATION_TRANSCRIPTION:
            return corps
    return None


def texte_zone(zone: AnnotationRegion) -> str:
    corps = _corps_texte(zone)
    return (corps or {}).get("value") or ""


def generateur_zone(zone: AnnotationRegion) -> str | None:
    corps = _corps_texte(zone)
    return (corps or {}).get("generator")


def corps_zone(texte: str, generateur: str | None) -> list[dict[str, Any]]:
    corps: dict[str, Any] = {
        "type": "TextualBody",
        "purpose": MOTIVATION_TRANSCRIPTION,
        "value": texte,
        "format": "text/plain",
    }
    if generateur and texte:
        corps["generator"] = generateur
    return [corps]


def lire_zone(db: Session, zone_id: int) -> AnnotationRegion:
    zone = db.get(AnnotationRegion, zone_id)
    if zone is None or not est_zone_transcription(zone):
        raise ZoneIntrouvable(f"zone de transcription id={zone_id}")
    return zone


def zone_en_dict(zone: AnnotationRegion) -> dict[str, Any]:
    cadre = Cadre.lire(zone.selecteur)
    return {
        "id": zone.id,
        "version": zone.version,
        "ordre": zone.ordre,
        "x": cadre.x,
        "y": cadre.y,
        "w": cadre.w,
        "h": cadre.h,
        "texte": texte_zone(zone),
        "generateur": generateur_zone(zone),
    }


def etat_page(db: Session, fichier: Fichier, numero: int) -> dict[str, Any]:
    """La page et ses zones, pour la page de transcription (JSON)."""
    page = lire_page(db, fichier.id, numero)
    zones = zones_de_page(db, fichier.id, numero)
    return {
        "fichier_id": fichier.id,
        "numero": numero,
        "texte": page.texte if page else None,
        "source": page.texte_source if page else None,
        "version": page.version if page else None,
        "verrouillee": bool(page and page.verrouillee),
        "zones": [zone_en_dict(z) for z in zones],
    }


# ---------------------------------------------------------------------------
# Recomposition
# ---------------------------------------------------------------------------


def recomposer(
    db: Session, fichier_id: int, numero: int, utilisateur: str | None
) -> PageFichier | None:
    """Réécrit le texte de la page depuis ses zones (ou sort du mode zones
    quand il n'en reste aucune) ; réancre les commentaires si le texte
    change. Ne committe pas."""
    zones = zones_de_page(db, fichier_id, numero)
    page = lire_page(db, fichier_id, numero)
    if not zones:
        return _quitter_zones(page, utilisateur)
    textes = [normaliser_texte(texte_zone(z)) for z in zones]
    texte = normaliser_texte("\n\n".join(t for t in textes if t))
    touche = any(texte_zone(z) and generateur_zone(z) is None for z in zones)
    if page is None:
        page = PageFichier(fichier_id=fichier_id, numero=numero, cree_par=utilisateur)
        db.add(page)
    elif (page.texte, page.texte_source, page.texte_touche) == (
        texte,
        SourceTexte.ZONES.value,
        touche,
    ):
        return page
    else:
        _marquer(page, utilisateur)
    change = page.texte != texte
    page.texte = texte
    page.texte_source = SourceTexte.ZONES.value
    page.texte_touche = touche
    # `texte_moteur` reste : il garde la provenance d'un texte venu d'un PDF,
    # qui sert à pré-remplir les zones suivantes.
    if change:
        reancrer_passages(db, fichier_id, numero, texte)
    db.flush()
    return page


def _quitter_zones(
    page: PageFichier | None, utilisateur: str | None
) -> PageFichier | None:
    """Plus de zone : le texte reste, comme saisi à la main (aucune passe ne
    l'écrasera)."""
    if page is None or page.texte_source != SourceTexte.ZONES.value:
        return page
    _marquer(page, utilisateur)
    page.texte_source = SourceTexte.MANUEL.value if page.texte else None
    page.texte_touche = bool(page.texte)
    return page


def _marquer(page: PageFichier, utilisateur: str | None) -> None:
    page.version = (page.version or 1) + 1
    page.modifie_le = datetime.now()
    page.modifie_par = utilisateur


# ---------------------------------------------------------------------------
# Écritures
# ---------------------------------------------------------------------------


def _valider_cadre(cadre: Cadre, reference: Reference | None) -> Cadre:
    erreurs: dict[str, str] = {}
    if cadre.x < 0 or cadre.y < 0:
        erreurs["cadre"] = "La zone sort de la page."
    elif cadre.w < COTE_MIN or cadre.h < COTE_MIN:
        erreurs["cadre"] = "La zone est trop petite."
    elif reference is not None and (
        cadre.x >= reference.largeur or cadre.y >= reference.hauteur
    ):
        erreurs["cadre"] = "La zone sort de la page."
    if erreurs:
        raise ZoneInvalide(erreurs)
    if reference is None:
        return cadre
    # Rognée au bord de la page : Annotorious laisse déborder un tracé.
    return Cadre(
        cadre.x,
        cadre.y,
        min(cadre.w, reference.largeur - cadre.x),
        min(cadre.h, reference.hauteur - cadre.y),
    )


def _valider_page(fichier: Fichier, numero: int) -> None:
    if numero < 1 or (numero != 1 and not est_pdf(fichier.nom_fichier)):
        raise ZoneInvalide({"page": "Une image n'a qu'une page."})


def _rang(zones: list[AnnotationRegion], cadre: Cadre) -> int:
    """Où se range une zone neuve : avant la première, dans l'ordre courant,
    qui commence plus bas, ou à la même hauteur plus à droite."""
    for i, zone in enumerate(zones):
        autre = Cadre.lire(zone.selecteur)
        if (autre.y, autre.x) > (cadre.y, cadre.x):
            return i
    return len(zones)


def _numeroter(zones: list[AnnotationRegion]) -> None:
    for i, zone in enumerate(zones, start=1):
        zone.ordre = i


def creer_zone(
    db: Session,
    fichier: Fichier,
    numero: int,
    cadre: Cadre,
    *,
    reference: Reference | None = None,
    remplacer: bool = False,
    acces: AccesBinaires | None = None,
    utilisateur: str | None = None,
) -> AnnotationRegion:
    """Trace une zone de transcription, pré-remplie depuis la couche texte
    d'un PDF s'il y a lieu, et recompose le texte de la page. Lève
    `TexteARemplacer` pour la première zone d'une page déjà écrite, sans
    `remplacer`. Committe."""
    _valider_page(fichier, numero)
    cadre = _valider_cadre(cadre, reference)
    zones = zones_de_page(db, fichier.id, numero)
    page = lire_page(db, fichier.id, numero)
    if not zones and page is not None and page.texte and not remplacer:
        raise TexteARemplacer(page)
    texte = _texte_pdf_sous(db, fichier, numero, page, cadre, reference, acces)
    zone = AnnotationRegion(
        fichier_id=fichier.id,
        page=numero,
        selecteur=cadre.en_fragment(),
        selecteur_type="fragment",
        motivation=MOTIVATION_TRANSCRIPTION,
        corps=corps_zone(texte or "", GENERATEUR_PDF if texte else None),
        cree_par=utilisateur,
    )
    db.add(zone)
    zones.insert(_rang(zones, cadre), zone)
    _numeroter(zones)
    _poser_reference(page, reference)
    db.flush()
    recomposer(db, fichier.id, numero, utilisateur)
    db.commit()
    db.refresh(zone)
    return zone


def modifier_texte_zone(
    db: Session,
    zone_id: int,
    texte: str,
    *,
    version: int | None,
    utilisateur: str | None = None,
) -> AnnotationRegion:
    """Écrit le texte d'une zone (retouché : son `generator` part) et
    recompose la page. Lève `ConflitVersion`. Committe."""
    zone = lire_zone(db, zone_id)
    if len(texte) > TEXTE_ZONE_MAX:
        raise ZoneInvalide(
            {"texte": f"Le texte d'une zone tient en {TEXTE_ZONE_MAX} caractères."}
        )
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    verifier_et_incrementer_version(zone, SimpleNamespace(version=version))
    if texte != texte_zone(zone):
        zone.corps = corps_zone(texte, None)
    marquer_modifiee(zone, utilisateur)
    db.flush()
    recomposer(db, zone.fichier_id, zone.page, utilisateur)
    with convertir_stale_data(version):
        db.commit()
    db.refresh(zone)
    return zone


def modifier_cadre_zone(
    db: Session,
    zone_id: int,
    cadre: Cadre,
    *,
    version: int | None,
    reference: Reference | None = None,
    acces: AccesBinaires | None = None,
    utilisateur: str | None = None,
) -> AnnotationRegion:
    """Retrace une zone ; une zone pré-remplie et non retouchée reprend le
    texte de la couche qu'elle couvre. L'ordre ne bouge pas (il se corrige
    à la main). Lève `ConflitVersion`. Committe."""
    zone = lire_zone(db, zone_id)
    fichier = db.get(Fichier, zone.fichier_id)
    cadre = _valider_cadre(cadre, reference)
    verifier_et_incrementer_version(zone, SimpleNamespace(version=version))
    zone.selecteur = cadre.en_fragment()
    page = lire_page(db, zone.fichier_id, zone.page)
    if generateur_zone(zone) == GENERATEUR_PDF or not texte_zone(zone):
        texte = _texte_pdf_sous(db, fichier, zone.page, page, cadre, reference, acces)
        if texte is not None or generateur_zone(zone) == GENERATEUR_PDF:
            zone.corps = corps_zone(texte or "", GENERATEUR_PDF if texte else None)
    _poser_reference(page, reference)
    marquer_modifiee(zone, utilisateur)
    db.flush()
    recomposer(db, zone.fichier_id, zone.page, utilisateur)
    with convertir_stale_data(version):
        db.commit()
    db.refresh(zone)
    return zone


def deplacer_zone(
    db: Session, zone_id: int, sens: int, *, utilisateur: str | None = None
) -> AnnotationRegion:
    """Monte (`sens=-1`) ou descend (`+1`) une zone dans l'ordre de lecture
    et recompose la page. Sans effet au bout de la liste. Committe."""
    if sens not in (-1, 1):
        raise ZoneInvalide({"sens": "Monter ou descendre d'un rang."})
    zone = lire_zone(db, zone_id)
    zones = zones_de_page(db, zone.fichier_id, zone.page)
    i = next(k for k, z in enumerate(zones) if z.id == zone.id)
    j = i + sens
    if 0 <= j < len(zones):
        zones[i], zones[j] = zones[j], zones[i]
        _numeroter(zones)
        db.flush()
        recomposer(db, zone.fichier_id, zone.page, utilisateur)
    db.commit()
    db.refresh(zone)
    return zone


def supprimer_zone(
    db: Session,
    zone_id: int,
    *,
    version: int | None,
    utilisateur: str | None = None,
) -> tuple[int, int]:
    """Supprime une zone et recompose la page (la dernière partie, le texte
    reste). Renvoie `(fichier_id, page)`. Lève `ConflitVersion`. Committe."""
    zone = lire_zone(db, zone_id)
    verifier_et_incrementer_version(zone, SimpleNamespace(version=version))
    fichier_id, numero = zone.fichier_id, zone.page
    db.delete(zone)
    db.flush()
    _numeroter(zones_de_page(db, fichier_id, numero))
    recomposer(db, fichier_id, numero, utilisateur)
    db.commit()
    return fichier_id, numero


def marquer_modifiee(zone: AnnotationRegion, utilisateur: str | None) -> None:
    zone.modifie_le = datetime.now()
    zone.modifie_par = utilisateur


def _poser_reference(page: PageFichier | None, reference: Reference | None) -> None:
    """Les dimensions d'une image rapatriée ne sont pas en base : la page de
    transcription, qui les lit dans l'image affichée, les donne (cadrage
    § 3, « au premier affichage »)."""
    if page is not None and reference is not None and page.largeur_px is None:
        page.largeur_px = reference.largeur
        page.hauteur_px = reference.hauteur


# ---------------------------------------------------------------------------
# Pré-remplissage depuis la couche texte d'un PDF
# ---------------------------------------------------------------------------


def source_pdf(
    db: Session, fichier: Fichier, numero: int, page: PageFichier | None
) -> tuple[Fichier, int] | None:
    """Le PDF et la page dont vient le texte de cette page, s'il y en a un :
    la page elle-même pour un PDF, la page appariée pour une image."""
    if est_pdf(fichier.nom_fichier):
        return fichier, numero
    if page is None or not page.texte_moteur:
        return None
    m = _PROVENANCE_PDF.search(page.texte_moteur)
    if m is None:
        return None
    pdf = db.scalar(
        select(Fichier).where(
            Fichier.item_id == fichier.item_id,
            Fichier.nom_fichier == m.group("nom"),
        )
    )
    if pdf is None or not est_pdf(pdf.nom_fichier):
        return None
    return pdf, int(m.group("page"))


def _texte_pdf_sous(
    db: Session,
    fichier: Fichier,
    numero: int,
    page: PageFichier | None,
    cadre: Cadre,
    reference: Reference | None,
    acces: AccesBinaires | None,
) -> str | None:
    if acces is None:
        return None
    source = source_pdf(db, fichier, numero, page)
    if source is None:
        return None
    pdf, page_pdf = source
    largeur_ref = None
    if not est_pdf(fichier.nom_fichier):
        largeur_ref = (
            (reference.largeur if reference else None)
            or fichier.largeur_px
            or (page.largeur_px if page else None)
        )
        if not largeur_ref:
            return None
    try:
        with ouvrir_binaire(pdf, acces) as chemin:
            return texte_sous_cadre(chemin, page_pdf, cadre, largeur_ref)
    except BinaireIndisponible:
        return None
    except Exception:  # noqa: BLE001 — PDF illisible (PdfiumError…) : pas de pré-remplissage
        return None


def texte_sous_cadre(
    chemin: Any, page_pdf: int, cadre: Cadre, largeur_ref: int | None
) -> str | None:
    """Texte de la couche d'une page de PDF sous un cadre en pixels de
    référence. `largeur_ref` : largeur de l'espace de référence (l'image
    appariée) ; `None` pour la page elle-même, rendue à 300 dpi."""
    import pypdfium2 as pdfium  # import paresseux : bibliothèque native.

    with VERROU_PDFIUM:
        pdf = pdfium.PdfDocument(chemin)
        try:
            if not 1 <= page_pdf <= len(pdf):
                return None
            page = pdf[page_pdf - 1]
            textpage = page.get_textpage()
            try:
                largeur_pt, hauteur_pt = page.get_size()
                echelle = largeur_pt / (largeur_ref or pixels_reference(largeur_pt))
                gauche = cadre.x * echelle
                droite = (cadre.x + cadre.w) * echelle
                haut = hauteur_pt - cadre.y * echelle
                bas = hauteur_pt - (cadre.y + cadre.h) * echelle
                brut = textpage.get_text_bounded(
                    left=gauche, bottom=bas, right=droite, top=haut
                )
            finally:
                textpage.close()
                page.close()
        finally:
            pdf.close()
    return normaliser_texte(brut)
