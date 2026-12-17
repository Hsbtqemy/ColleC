"""Pages de PDF rendues en image, et cache de l'instance (TRA-1, lot 3 bis).

Une page de PDF sans image s'affiche dans la visionneuse comme une image :
OpenSeadragon (zoom, zones) au lieu de PDF.js (décidé le 2026-12-17, note de
cadrage § 10). Le serveur rend chaque page **une fois**, avec pypdfium2 (déjà
une dépendance), et garde deux niveaux en JPEG (qualité 85) :

- `pleine` : à 300 dpi, sans dépasser la résolution du scan embarqué (une
  page scannée à 200 dpi se rend à 200, plancher 150) ;
- `moitie` : la même, deux fois plus petite ; c'est elle qu'OpenSeadragon
  charge d'abord, la pleine ne vient qu'au zoom.

Les zones restent en pixels de référence de la page (300 dpi, cadrage § 3) ;
`zones_echelle.js` passe du rendu à la référence.

Le cache vit à côté de la base (`<base>.cache/`) ou là où le dit la clé
`cache` de la configuration : `binaires/` (les PDF téléchargés de Nakala,
cf. `texte_extraction.binaire_en_cache`) et `pages/<fichier>-<identité>/`
(les rendus). L'identité du binaire (SHA-1 Nakala, ou taille et date d'un
fichier local) entre dans le nom : un binaire changé se rend à neuf.
`archives-tool cache etat` et `cache vider` le mesurent et le vident.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from archives_tool.api.services.texte_extraction import (
    DPI_REFERENCE,
    VERROU_PDFIUM,
    AccesBinaires,
    BinaireIndisponible,
    chemin_local,
    cle_nakala,
    ecrire_atomique,
    ouvrir_binaire,
    pixels_reference,
    verrou,
)
from archives_tool.config import ConfigLocale
from archives_tool.files.nakala import vers_data
from archives_tool.models import Fichier

NIVEAUX: tuple[str, ...] = ("moitie", "pleine")
QUALITE_JPEG = 85
#: Plancher de résolution d'une page scannée en basse définition.
DPI_MIN = 150
#: Une image qui couvre au moins cette part de la page est son scan.
COUVERTURE_SCAN = 0.5
#: Plafond d'un rendu (une affiche A0 à 300 dpi ferait 140 mégapixels).
PIXELS_MAX = 40_000_000
SOUS_DOSSIERS: tuple[str, ...] = ("binaires", "pages")
#: Noms que le cache écrit lui-même (`<fichier>-<identité>[.ext]`, et les
#: `.part` d'une écriture interrompue) : seuls ceux-là se mesurent et
#: s'effacent, la clé `cache` pouvant viser un dossier qui contient autre chose.
_RE_ENTREE = re.compile(r"^(\d+-[0-9a-z-]+(\.[a-z0-9]{1,8})?|\..+\.part)$")


class PageHorsDocument(Exception):
    """La page demandée n'existe pas dans le PDF."""

    def __init__(self, nb_pages: int) -> None:
        super().__init__(f"le PDF a {nb_pages} page(s)")
        self.nb_pages = nb_pages


def dossier_cache(config: ConfigLocale, base: Path) -> Path:
    """Le cache de l'instance : la clé `cache` de la config, sinon un
    dossier `<base>.cache` à côté du fichier SQLite."""
    return config.cache if config.cache else base.with_name(base.name + ".cache")


def est_pdf(nom_fichier: str) -> bool:
    return nom_fichier.lower().endswith(".pdf")


# ---------------------------------------------------------------------------
# Infos d'une page
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InfosPage:
    """Une page de PDF : ses pixels de référence (300 dpi) et ceux de son
    rendu, à `dpi`."""

    numero: int
    nb_pages: int
    largeur_px: int
    hauteur_px: int
    dpi: int
    largeur_rendu: int
    hauteur_rendu: int

    def taille(self, niveau: str) -> tuple[int, int]:
        if niveau == "pleine":
            return self.largeur_rendu, self.hauteur_rendu
        return max(1, round(self.largeur_rendu / 2)), max(
            1, round(self.hauteur_rendu / 2)
        )


def _cle(fichier: Fichier, acces: AccesBinaires) -> str:
    """Identité du binaire, sans le lire ni le télécharger."""
    local = chemin_local(fichier, acces.racines)
    if local is not None:
        stat = local.stat()
        return f"l{stat.st_size:x}-{stat.st_mtime_ns:x}"
    url = vers_data(fichier.iiif_url_nakala or "")
    if url is None:
        raise BinaireIndisponible("ni fichier local ni source Nakala")
    return cle_nakala(fichier, url)


def _dossier_pages(fichier: Fichier, acces: AccesBinaires) -> Path:
    if acces.cache is None:
        raise BinaireIndisponible("pas de dossier de cache")
    return acces.cache / "pages" / f"{fichier.id}-{_cle(fichier, acces)}"


def infos_page(fichier: Fichier, numero: int, acces: AccesBinaires) -> InfosPage:
    """Les infos de la page `numero` (lues une fois, puis gardées)."""
    dossier = _dossier_pages(fichier, acces)
    cible = dossier / f"{numero}.json"
    if cible.is_file():
        return InfosPage(**json.loads(cible.read_text(encoding="utf-8")))
    with ouvrir_binaire(fichier, acces) as chemin:
        infos = lire_infos(chemin, numero)
    contenu = json.dumps(infos.__dict__)
    ecrire_atomique(cible, lambda c: c.write_text(contenu, encoding="utf-8"))
    return infos


def lire_infos(chemin: Path, numero: int) -> InfosPage:
    import pypdfium2 as pdfium  # import paresseux : bibliothèque native.

    with VERROU_PDFIUM:
        pdf = pdfium.PdfDocument(chemin)
        try:
            nb_pages = len(pdf)
            if not 1 <= numero <= nb_pages:
                raise PageHorsDocument(nb_pages)
            page = pdf[numero - 1]
            try:
                largeur_pt, hauteur_pt = page.get_size()
                dpi = dpi_de_rendu(page, largeur_pt, hauteur_pt)
            finally:
                page.close()
        finally:
            pdf.close()
    return InfosPage(
        numero=numero,
        nb_pages=nb_pages,
        largeur_px=pixels_reference(largeur_pt),
        hauteur_px=pixels_reference(hauteur_pt),
        dpi=dpi,
        largeur_rendu=max(1, round(largeur_pt * dpi / 72)),
        hauteur_rendu=max(1, round(hauteur_pt * dpi / 72)),
    )


def dpi_de_rendu(page, largeur_pt: float, hauteur_pt: float) -> int:  # noqa: ANN001 — PdfPage
    """300 dpi, sauf une page scannée plus bas (plancher 150) ; jamais au-delà
    du plafond de pixels."""
    import pypdfium2 as pdfium

    scans: list[float] = []
    aire_page = max(largeur_pt * hauteur_pt, 1.0)
    for objet in page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE]):
        try:
            gauche, bas, droite, haut = objet.get_bounds()
            l_pt, h_pt = droite - gauche, haut - bas
            if l_pt <= 0 or h_pt <= 0 or l_pt * h_pt < COUVERTURE_SCAN * aire_page:
                continue
            px_l, px_h = objet.get_px_size()
        except Exception:  # noqa: BLE001 — image illisible : pas un indice de dpi
            continue
        if px_l > 0 and px_h > 0:
            scans.append(max(px_l, px_h) / (max(l_pt, h_pt) / 72))
    dpi = (
        DPI_REFERENCE
        if not scans
        else round(max(DPI_MIN, min(max(scans), DPI_REFERENCE)))
    )
    plafond = (PIXELS_MAX / aire_page) ** 0.5 * 72
    return max(1, min(dpi, int(plafond)))


# ---------------------------------------------------------------------------
# Rendu
# ---------------------------------------------------------------------------


def image_page(
    fichier: Fichier, numero: int, niveau: str, acces: AccesBinaires
) -> Path:
    """Le JPEG de la page à ce niveau, rendu la première fois seulement."""
    if niveau not in NIVEAUX:
        raise ValueError(f"niveau inconnu : {niveau!r}")
    dossier = _dossier_pages(fichier, acces)
    cible = dossier / f"{numero}-{niveau}.jpg"
    if cible.is_file():
        return cible
    infos = infos_page(fichier, numero, acces)
    with verrou(str(dossier / str(numero))):
        if not cible.is_file():
            with ouvrir_binaire(fichier, acces) as chemin:
                rendre_page(chemin, infos, dossier)
    return cible


def rendre_page(chemin: Path, infos: InfosPage, dossier: Path) -> None:
    """Rend la page une fois et en écrit les deux niveaux."""
    import pypdfium2 as pdfium
    from PIL import Image

    with VERROU_PDFIUM:
        pdf = pdfium.PdfDocument(chemin)
        try:
            page = pdf[infos.numero - 1]
            try:
                bitmap = page.render(scale=infos.dpi / 72)
                image = bitmap.to_pil().convert("RGB")
                bitmap.close()
            finally:
                page.close()
        finally:
            pdf.close()
    pleine = infos.taille("pleine")
    if image.size != pleine:
        image = image.resize(pleine, Image.Resampling.LANCZOS)
    moitie = image.resize(infos.taille("moitie"), Image.Resampling.LANCZOS)
    for niveau, rendu in (("pleine", image), ("moitie", moitie)):
        ecrire_atomique(
            dossier / f"{infos.numero}-{niveau}.jpg",
            lambda c, r=rendu: r.save(c, "JPEG", quality=QUALITE_JPEG),
        )


# ---------------------------------------------------------------------------
# État et purge du cache
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Mesure:
    fichiers: int = 0
    octets: int = 0


@dataclass(frozen=True)
class EtatCache:
    dossier: Path
    parties: dict[str, Mesure]

    @property
    def total(self) -> Mesure:
        return Mesure(
            sum(m.fichiers for m in self.parties.values()),
            sum(m.octets for m in self.parties.values()),
        )


def _entrees(dossier: Path) -> list[Path]:
    """Ce que le cache a écrit dans ce sous-dossier, et rien d'autre."""
    if not dossier.is_dir():
        return []
    return sorted(e for e in dossier.iterdir() if _RE_ENTREE.match(e.name))


def _mesurer(dossier: Path) -> Mesure:
    tailles: list[int] = []
    for entree in _entrees(dossier):
        fichiers = entree.rglob("*") if entree.is_dir() else [entree]
        tailles += [f.stat().st_size for f in fichiers if f.is_file()]
    return Mesure(len(tailles), sum(tailles))


def etat_cache(dossier: Path) -> EtatCache:
    """Ce que tient le cache : binaires téléchargés et pages rendues."""
    return EtatCache(dossier, {nom: _mesurer(dossier / nom) for nom in SOUS_DOSSIERS})


def vider_cache(dossier: Path, *, appliquer: bool = False) -> EtatCache:
    """Vide `binaires/` et `pages/` de ce que le cache y a écrit (les noms
    `<fichier>-<identité>` : la clé `cache` peut viser un dossier qui
    contient autre chose, qui reste). Sans `appliquer`, ne fait que mesurer
    ce qui partirait. Tout se reconstruit à la demande."""
    etat = etat_cache(dossier)
    if appliquer:
        for nom in SOUS_DOSSIERS:
            for entree in _entrees(dossier / nom):
                if entree.is_dir():
                    shutil.rmtree(entree, ignore_errors=True)
                else:
                    entree.unlink(missing_ok=True)
            sous_dossier = dossier / nom
            if sous_dossier.is_dir() and not any(sous_dossier.iterdir()):
                sous_dossier.rmdir()
    return etat


__all__ = [
    "NIVEAUX",
    "EtatCache",
    "InfosPage",
    "Mesure",
    "PageHorsDocument",
    "dossier_cache",
    "est_pdf",
    "etat_cache",
    "image_page",
    "infos_page",
    "vider_cache",
]
