"""Moteur de reconnaissance de texte (OCR) du mode transcription (TRA-1, lot 5 bis).

**RapidOCR** (Apache-2.0) sur **onnxruntime** (MIT), modèle multilingue
PP-OCRv6 *small* livré dans le paquet : aucun téléchargement, une
cinquantaine de langues à écriture latine sans rien choisir. Retenu sur
mesure face à EasyOCR (sonde du lot 5 ter, cadrage TRA-1 § 12) : moins
d'erreurs, trois fois plus rapide, cinq fois moins de mémoire.

Le moteur est **optionnel** (extra `ocr`) : sans lui, `moteur_disponible()`
est faux et les routes répondent 503. Il se charge à la première passe et
reste en mémoire ; il **se décharge** après `TTL_MOTEUR` secondes sans passe
(une minuterie, le patron de BéDéditeur, `pipeline/modeles.py`). Une seule
inférence à la fois (`VERROU_INFERENCE`) : deux passes simultanées
s'attendent au lieu de doubler la mémoire.

Réglages, d'après la sonde : sans le classifieur d'orientation (il
retournait à tort une ligne de bulle : 16 % d'erreurs au lieu de 6), la
détection plafonnée à 1536 pixels de côté (30 % de temps et 200 Mo de pic en
moins, sans perte mesurée).
"""

from __future__ import annotations

import gc
import importlib.util
import threading
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Protocol

from archives_tool.api.services.texte_pages import normaliser_texte

if TYPE_CHECKING:
    from PIL.Image import Image

#: Secondes sans passe après lesquelles le moteur quitte la mémoire ;
#: `<= 0` : jamais (jusqu'à `liberer()`).
TTL_MOTEUR = 600.0

MESSAGE_INDISPONIBLE = (
    "La reconnaissance de texte n'est pas installée sur ce poste : "
    "`uv sync --extra ocr` (ou `pip install archives-tool[ocr]`), puis "
    "relancer le serveur."
)


class MoteurIndisponible(Exception):
    """Le moteur n'est pas installé, ou n'a pas pu se charger."""


class Moteur(Protocol):
    """Ce qu'on attend d'un moteur : un nom (pour le `generator` des zones)
    et la lecture d'une image."""

    nom: str

    def lire(self, image: Image) -> str: ...


class MoteurRapidOCR:
    """RapidOCR, modèle PP-OCRv6 small inclus. Lignes dans l'ordre de
    lecture, une par ligne de l'image (les césures restent)."""

    nom = "rapidocr"

    def __init__(self) -> None:
        from rapidocr import RapidOCR  # import paresseux : extra optionnel.

        self._ocr = RapidOCR(
            params={
                "Global.log_level": "warning",
                "Global.use_cls": False,
                "Det.limit_type": "max",
                "Det.limit_side_len": 1536,
            }
        )

    def lire(self, image: Image) -> str:
        import numpy as np

        resultat = self._ocr(np.asarray(image.convert("RGB")))
        return "\n".join(resultat.txts or ())


def moteur_disponible() -> bool:
    """L'extra `ocr` est-il installé ? (Sans l'importer : il est lourd.)"""
    return all(
        importlib.util.find_spec(nom) is not None for nom in ("rapidocr", "onnxruntime")
    )


#: Fabrique du moteur ; les tests la remplacent par un moteur factice.
fabrique: Callable[[], Moteur] = MoteurRapidOCR

VERROU_INFERENCE = threading.Lock()
_moteur: Moteur | None = None


def est_charge() -> bool:
    return _moteur is not None


def _obtenir() -> Moteur:
    """Le moteur, chargé au besoin. **Sous `VERROU_INFERENCE`.**"""
    global _moteur
    if _moteur is None:
        if not moteur_disponible():
            raise MoteurIndisponible(MESSAGE_INDISPONIBLE)
        try:
            _moteur = fabrique()
        except ImportError as exc:
            raise MoteurIndisponible(MESSAGE_INDISPONIBLE) from exc
        except Exception as exc:  # noqa: BLE001 — modèle illisible, runtime absent…
            raise MoteurIndisponible(
                f"Le moteur de reconnaissance n'a pas pu se charger : {exc}"
            ) from exc
    return _moteur


def lire_images(images: Sequence[Image]) -> tuple[str, list[str]]:
    """Lit chaque image ; renvoie le nom du moteur et les textes, dans
    l'ordre. Une passe à la fois. Lève `MoteurIndisponible`."""
    with VERROU_INFERENCE:
        moteur = _obtenir()
        try:
            textes = [normaliser_texte(moteur.lire(image)) or "" for image in images]
        finally:
            signaler_usage()
    return moteur.nom, textes


def liberer() -> bool:
    """Décharge le moteur et rend la mémoire ; vrai s'il était chargé. Hors
    inférence (sous `VERROU_INFERENCE`, ou personne ne lit)."""
    global _moteur
    if _moteur is None:
        return False
    _moteur = None
    gc.collect()
    rendre_au_systeme()
    return True


def rendre_au_systeme() -> bool:
    """Demande à glibc de rendre au système la mémoire libre qu'il garde
    (`malloc_trim(0)`) : sans lui, un moteur déchargé ne rendait rien
    (mesuré dans BéDéditeur). Sans effet sous Windows, macOS ou musl."""
    try:
        import ctypes

        return bool(ctypes.CDLL("libc.so.6").malloc_trim(0))
    except (OSError, AttributeError):
        return False


# ---------------------------------------------------------------------------
# L'échéance d'inactivité
# ---------------------------------------------------------------------------
# Une minuterie, pas un fil de fond : armée par une passe, elle meurt avec le
# moteur qu'elle décharge. ORDRE DES VERROUS : `VERROU_INFERENCE` puis
# `_verrou`, jamais l'inverse (une passe signale son usage sous le premier ;
# l'échéance le prend sans attendre, et `_verrou` ensuite).

_verrou = threading.Lock()
_dernier_usage = 0.0
_minuterie: threading.Timer | None = None


def _armer(delai: float) -> None:
    """(Ré)arme la minuterie. **Sous `_verrou`.**"""
    global _minuterie
    if _minuterie is not None:
        _minuterie.cancel()
        _minuterie = None
    if TTL_MOTEUR <= 0:
        return
    _minuterie = threading.Timer(delai, _echoir)
    _minuterie.daemon = True  # ne retient jamais l'arrêt du serveur
    _minuterie.start()


def signaler_usage() -> None:
    """Une passe vient de servir : l'échéance repart de maintenant."""
    global _dernier_usage
    with _verrou:
        _dernier_usage = time.monotonic()
        _armer(TTL_MOTEUR)


def _echoir() -> None:
    """Décharge le moteur si aucune passe n'a servi depuis `TTL_MOTEUR`. Une
    passe en cours la repousse : jamais de déchargement pendant une
    inférence, et jamais d'attente."""
    if not VERROU_INFERENCE.acquire(blocking=False):
        with _verrou:
            _armer(TTL_MOTEUR)
        return
    try:
        with _verrou:
            reste = TTL_MOTEUR - (time.monotonic() - _dernier_usage)
            if reste > 0:
                _armer(reste)
                return
        liberer()
    finally:
        VERROU_INFERENCE.release()


def annuler_echeance() -> None:
    """Désarme la minuterie (tests, arrêt)."""
    global _minuterie
    with _verrou:
        if _minuterie is not None:
            _minuterie.cancel()
            _minuterie = None
