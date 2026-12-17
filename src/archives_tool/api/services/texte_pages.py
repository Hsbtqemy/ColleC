"""Texte des pages (TRA-1, lot Texte) : normalisation, règle de remplissage,
saisie à la main et verrou.

Le texte d'une page vit dans `page_fichier` (couche ColleC). Une passe
automatique (couche texte d'un PDF, description Nakala d'une image, plus tard
un moteur de reconnaissance) n'écrit que sur une page **non verrouillée**
dont le texte est **vide** ; sur demande explicite, elle peut aussi remplacer
un texte machine **non retouché**. Elle n'écrit jamais sur un texte retouché
par une personne (note de cadrage § 4). La description Nakala d'un fichier
(`Fichier.description_externe`) n'est jamais écrite ici.

Tout changement du texte d'une page réancre les commentaires de ses passages
(lot 4 bis, `commentaires.reancrer_passages`) : les chemins d'écriture, passe
automatique, saisie et recomposition depuis les zones, passent par ici.

Une page qui a des zones de transcription (lot 5, source `zones`) tient son
texte de leur recomposition (`services/transcription.py`) : aucune passe ne
l'écrit, et la saisie d'un bloc est refusée (`TexteEnZones`).
"""

from __future__ import annotations

import enum
import re
import unicodedata
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services.commentaires import reancrer_passages
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.models import Fichier, PageFichier, SourceTexte


MESSAGE_TEXTE_EN_ZONES = (
    "Le texte de cette page se compose de ses zones de transcription : "
    "il se corrige zone par zone, dans la transcription."
)


class TexteEnZones(Exception):
    """Saisie d'un bloc refusée : le texte de la page se recompose depuis
    ses zones de transcription (lot 5)."""


class Ecriture(enum.StrEnum):
    """Ce qu'une passe automatique fait, ou ferait, d'une page."""

    ECRIT = "ecrit"
    INCHANGE = "inchange"
    VIDE = "vide"
    VERROUILLEE = "verrouillee"
    RETOUCHEE = "retouchee"
    DEJA_REMPLIE = "deja_remplie"
    ZONES = "zones"


#: Libellés pour les aperçus et les rapports.
LIBELLES_ECRITURE: dict[Ecriture, str] = {
    Ecriture.ECRIT: "écrite",
    Ecriture.INCHANGE: "inchangée",
    Ecriture.VIDE: "sans texte",
    Ecriture.VERROUILLEE: "verrouillée, écartée",
    Ecriture.RETOUCHEE: "retouchée à la main, gardée",
    Ecriture.DEJA_REMPLIE: "déjà remplie, gardée",
    Ecriture.ZONES: "composée de zones de transcription, gardée",
}

#: Les mêmes, pour un aperçu ou une simulation : rien n'est encore écrit.
LIBELLES_PREVISION: dict[Ecriture, str] = {
    **LIBELLES_ECRITURE,
    Ecriture.ECRIT: "à écrire",
}

#: Césure conditionnelle : U+FFFE (pypdfium2, qui a déjà recollé la ligne) ou
#: U+00AD (trait d'union conditionnel), suivie ou non d'un saut de ligne.
_CESURE = re.compile("[￾­]\n?")
#: Caractères de contrôle hors tabulation et saut de ligne.
_CONTROLES = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_LIGNES_VIDES = re.compile(r"\n{3,}")


def normaliser_texte(brut: str | None) -> str | None:
    """Texte d'une page prêt à stocker : sauts de ligne unifiés, césures
    recollées, caractères de contrôle retirés, NFC, espaces de fin de ligne
    et lignes vides en série retirés. Vide → `None`."""
    if brut is None:
        return None
    texte = brut.replace("\r\n", "\n").replace("\r", "\n")
    texte = _CESURE.sub("", texte)
    texte = _CONTROLES.sub("", texte)
    texte = unicodedata.normalize("NFC", texte)
    texte = "\n".join(ligne.rstrip() for ligne in texte.split("\n"))
    texte = _LIGNES_VIDES.sub("\n\n", texte).strip()
    return texte or None


def lire_page(db: Session, fichier_id: int, numero: int) -> PageFichier | None:
    return db.scalar(
        select(PageFichier).where(
            PageFichier.fichier_id == fichier_id, PageFichier.numero == numero
        )
    )


def evaluer_ecriture(
    page: PageFichier | None,
    texte: str | None,
    *,
    source: str,
    remplacer_machine: bool = False,
) -> Ecriture:
    """Ce que ferait une passe automatique (règle de remplissage), sans rien
    écrire. `texte` doit être déjà normalisé."""
    if page is not None and page.texte_source == SourceTexte.ZONES.value:
        return Ecriture.ZONES
    if page is not None and page.verrouillee:
        return Ecriture.VERROUILLEE
    if page is not None and page.texte_touche:
        return Ecriture.RETOUCHEE
    if page is not None and page.texte:
        if page.texte == texte and page.texte_source == source:
            return Ecriture.INCHANGE
        if not remplacer_machine:
            return Ecriture.DEJA_REMPLIE
    if texte is None:
        return Ecriture.VIDE
    return Ecriture.ECRIT


def ecrire_texte_automatique(
    db: Session,
    fichier: Fichier,
    numero: int,
    texte: str | None,
    *,
    source: str,
    moteur: str | None,
    remplacer_machine: bool = False,
    utilisateur: str | None = None,
) -> Ecriture:
    """Écrit le texte d'une passe automatique selon la règle de remplissage ;
    crée la page au besoin. Ne committe pas."""
    texte = normaliser_texte(texte)
    page = lire_page(db, fichier.id, numero)
    verdict = evaluer_ecriture(
        page, texte, source=source, remplacer_machine=remplacer_machine
    )
    if verdict is not Ecriture.ECRIT:
        return verdict
    if page is None:
        page = PageFichier(fichier_id=fichier.id, numero=numero, cree_par=utilisateur)
        db.add(page)
    else:
        page.version = (page.version or 1) + 1
        page.modifie_le = datetime.now()
        page.modifie_par = utilisateur
    page.texte = texte
    page.texte_source = source
    page.texte_moteur = moteur
    page.texte_touche = False
    reancrer_passages(db, fichier.id, numero, texte)
    db.flush()
    return verdict


def saisir_texte(
    db: Session,
    fichier: Fichier,
    numero: int,
    texte: str | None,
    *,
    version_attendue: int | None,
    utilisateur: str | None,
) -> PageFichier | None:
    """Saisie à la main du texte d'une page : source `manuel`, marquée
    retouchée (aucune passe ne l'écrasera plus). Permise sur une page
    verrouillée. Lève `ConflitVersion` si la page a changé depuis la
    lecture du formulaire. Lève `TexteEnZones` si le texte se compose de
    zones de transcription. Ne committe pas."""
    texte = normaliser_texte(texte)
    page = lire_page(db, fichier.id, numero)
    _verifier_version(page, version_attendue)
    if page is not None and page.texte_source == SourceTexte.ZONES.value:
        raise TexteEnZones(MESSAGE_TEXTE_EN_ZONES)
    if page is None:
        if texte is None:
            return None
        page = PageFichier(fichier_id=fichier.id, numero=numero, cree_par=utilisateur)
        db.add(page)
    elif page.texte == texte:
        return page
    else:
        _marquer_modifiee(page, utilisateur)
    page.texte = texte
    page.texte_source = SourceTexte.MANUEL.value
    page.texte_moteur = None
    page.texte_touche = True
    reancrer_passages(db, fichier.id, numero, texte)
    db.flush()
    return page


def poser_verrou(
    db: Session,
    fichier: Fichier,
    numero: int,
    verrouillee: bool,
    *,
    version_attendue: int | None,
    utilisateur: str | None,
) -> PageFichier | None:
    """Verrouille ou déverrouille une page contre les passes automatiques ;
    crée la page au besoin (verrouiller une page encore vide la protège
    d'avance). Ne committe pas."""
    page = lire_page(db, fichier.id, numero)
    _verifier_version(page, version_attendue)
    if page is None:
        if not verrouillee:
            return None
        page = PageFichier(fichier_id=fichier.id, numero=numero, cree_par=utilisateur)
        db.add(page)
    elif page.verrouillee == verrouillee:
        return page
    else:
        _marquer_modifiee(page, utilisateur)
    page.verrouillee_le = datetime.now() if verrouillee else None
    page.verrouillee_par = utilisateur if verrouillee else None
    db.flush()
    return page


def _verifier_version(page: PageFichier | None, version_attendue: int | None) -> None:
    if page is None or version_attendue is None:
        return
    if page.version != version_attendue:
        raise ConflitVersion(
            version_attendue=version_attendue, version_actuelle=page.version
        )


def _marquer_modifiee(page: PageFichier, utilisateur: str | None) -> None:
    page.version = (page.version or 1) + 1
    page.modifie_le = datetime.now()
    page.modifie_par = utilisateur


def libelle_source(page: PageFichier) -> str:
    """D'où vient le texte, pour l'interface."""
    source = page.texte_source or ""
    if source == SourceTexte.MANUEL.value:
        return "saisi à la main"
    if source == SourceTexte.PDF.value:
        return "couche texte du PDF"
    if source == SourceTexte.NAKALA.value:
        return "description du fichier sur Nakala"
    if source == SourceTexte.FICHIER.value:
        return "fichier de texte joint"
    if source == SourceTexte.ZONES.value:
        return "zones de transcription"
    if source.startswith("ocr:"):
        return f"reconnaissance ({source[4:]})"
    return source or "—"
