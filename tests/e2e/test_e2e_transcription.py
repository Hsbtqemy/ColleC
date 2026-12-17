"""Mode transcription en navigateur (TRA-1, lot 5) : depuis la visionneuse,
« Transcrire par zones » ouvre la page de transcription ; la première zone
tracée sur une page écrite demande confirmation et se pré-remplit de la
couche texte du PDF ; la saisie s'enregistre seule ; `Maj+Tab` revient à la
zone précédente ; l'ordre se corrige ; `Échap` revient à la visionneuse, qui
montre le texte recomposé, sa saisie d'un bloc fermée. Un conflit ouvre le
bandeau.

Un item PF-1 : une image de 1275 × 1650 px (un rendu à 150 dpi) appariée à la
page 1 d'un PDF local à couche texte.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from PIL import Image
from playwright.sync_api import Page, expect
from sqlalchemy import select

from _helpers import make_item
from _pdf_factice import ecrire_pdf
from archives_tool.api.services import moteur_ocr
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.transcription import (
    Cadre,
    creer_zone,
    modifier_texte_zone,
)
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import AnnotationRegion, Base, Fichier, PageFichier

pytestmark = pytest.mark.e2e

LARGEUR, HAUTEUR = 1275, 1650
PAGE = "LAS COMISIONES OBRERAS\nCuando el señor De la Mata"
CATALOGAGE = "/item/PF-1/visionneuse?fonds=PF&fichier_courant=2"


@pytest.fixture
def base_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    ecrire_pdf(scans / "PF-1.pdf", [PAGE])
    Image.new("RGB", (LARGEUR, HAUTEUR), "white").save(scans / "PF-1_01.jpg")
    db = tmp_path / "transcription.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-1")
        s.add(it)
        s.flush()
        pdf = Fichier(
            item_id=it.id,
            nom_fichier="PF-1.pdf",
            racine="scans",
            chemin_relatif="PF-1.pdf",
            ordre=1,
            role="document",
        )
        image = Fichier(
            item_id=it.id,
            nom_fichier="PF-1_01.jpg",
            racine="scans",
            chemin_relatif="PF-1_01.jpg",
            apercu_chemin="PF-1_01.jpg",
            largeur_px=LARGEUR,
            hauteur_px=HAUTEUR,
            ordre=2,
        )
        s.add_all([pdf, image])
        s.flush()
        s.add(
            PageFichier(
                fichier_id=image.id,
                numero=1,
                texte=PAGE,
                texte_source="pdf",
                texte_moteur="pypdfium2 4.30 · PF-1.pdf p. 1",
            )
        )
        s.commit()
    engine.dispose()
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "utilisateur": "e2e",
                "racines": {"scans": str(scans), "miniatures": str(scans)},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


def _image_a_l_ecran(page: Page) -> dict[str, float]:
    """Le cadre de l'image dans la vue de la page (ajustée, centrée)."""
    boite = page.locator(".transcription-vue .visionneuse-osd").bounding_box()
    assert boite is not None
    ratio = LARGEUR / HAUTEUR
    if boite["width"] / boite["height"] > ratio:
        h = boite["height"]
        w = h * ratio
    else:
        w = boite["width"]
        h = w / ratio
    return {
        "x": boite["x"] + (boite["width"] - w) / 2,
        "y": boite["y"] + (boite["height"] - h) / 2,
        "w": w,
        "h": h,
    }


def _glisser(page: Page, de: tuple[float, float], a: tuple[float, float]) -> None:
    """Un glissé entre deux points exprimés en fraction de l'image, suivi de
    quelques mouvements dans l'image, comme un vrai pointeur (voir
    test_e2e_zones)."""
    cadre = _image_a_l_ecran(page)
    x0, y0 = cadre["x"] + de[0] * cadre["w"], cadre["y"] + de[1] * cadre["h"]
    x1, y1 = cadre["x"] + a[0] * cadre["w"], cadre["y"] + a[1] * cadre["h"]
    # Le pointeur entre d'abord dans l'image : Annotorious ne trace qu'une
    # fois qu'il l'a vu passer.
    page.mouse.move(x0 + 30, y0 + 30, steps=4)
    page.mouse.move(x0, y0, steps=4)
    page.mouse.down()
    page.mouse.move(x1, y1, steps=12)
    page.mouse.up()
    page.mouse.move(x1 + 6, y1 + 6, steps=3)


def _zones(db: Path) -> list[AnnotationRegion]:
    engine = creer_engine(db)
    try:
        with creer_session_factory(engine)() as s:
            return list(
                s.scalars(select(AnnotationRegion).order_by(AnnotationRegion.ordre))
            )
    finally:
        engine.dispose()


def test_transcrire_une_page_zone_par_zone(
    page: Page, serveur: str, base_e2e: Path, erreurs_js: list[str]
) -> None:
    page.goto(serveur + CATALOGAGE)
    page.get_by_role("link", name="Transcrire par zones").click()
    expect(page.locator("[data-transcription]")).to_be_visible()
    expect(page.locator(".transcription-vue .openseadragon-canvas")).to_be_visible()
    page.wait_for_function(
        "document.querySelectorAll('.a9s-annotationlayer').length > 0"
    )

    dialogues: list[str] = []
    page.on("dialog", lambda d: (dialogues.append(d.message), d.accept()))
    # Première ligne du PDF (à 150 dpi : y ≈ 128 à 152 px), tracée depuis la
    # droite : en haut à gauche, les boutons d'OpenSeadragon couvrent l'image.
    _glisser(page, (0.90, 0.096), (0.08, 0.070))
    expect(page.locator("[data-progression]")).to_have_text("Zone 1 / 1")
    expect(page.locator("[data-texte-zone]")).to_have_value("LAS COMISIONES OBRERAS")
    assert dialogues and "déjà un texte" in dialogues[0]

    # Seconde ligne, tracée hors de la première.
    _glisser(page, (0.90, 0.120), (0.05, 0.099))
    expect(page.locator("[data-progression]")).to_have_text("Zone 2 / 2")
    champ = page.locator("[data-texte-zone]")
    expect(champ).to_have_value("Cuando el señor De la Mata")
    expect(page.locator(".transcription-zone")).to_have_count(2)

    champ.press("End")
    champ.type(" (retouché)")
    expect(page.locator("[data-enregistrement]")).to_have_text("Enregistré")
    champ.press("Shift+Tab")
    expect(page.locator("[data-progression]")).to_have_text("Zone 1 / 2")
    expect(champ).to_have_value("LAS COMISIONES OBRERAS")

    page.locator("[data-descendre]").click()
    expect(page.locator(".transcription-zone-lien").first).to_have_text(
        re.compile("^Cuando")
    )
    expect(page.locator("[data-progression]")).to_have_text("Zone 2 / 2")

    champ.press("Escape")
    expect(page).to_have_url(re.compile(r"/visionneuse\?"))
    expect(page.locator("[data-texte-en-zones]")).to_be_visible()
    expect(page.locator("[data-texte-lu]")).to_contain_text(
        "Cuando el señor De la Mata (retouché)"
    )
    zones = _zones(base_e2e)
    assert [z.ordre for z in zones] == [1, 2]
    assert erreurs_js == []


def test_un_conflit_ouvre_le_bandeau(
    page: Page, serveur: str, base_e2e: Path, erreurs_js: list[str]
) -> None:
    engine = creer_engine(base_e2e)
    with creer_session_factory(engine)() as s:
        image = s.scalar(select(Fichier).where(Fichier.nom_fichier == "PF-1_01.jpg"))
        zone = creer_zone(s, image, 1, Cadre(100, 120, 1000, 40), remplacer=True)
        zid, fid = zone.id, image.id
    page.goto(f"{serveur}/item/PF-1/transcription?fonds=PF&fichier={fid}")
    champ = page.locator("[data-texte-zone]")
    expect(champ).to_be_enabled()

    # Quelqu'un d'autre écrit la zone pendant ce temps.
    with creer_session_factory(engine)() as s:
        modifier_texte_zone(s, zid, "écrit ailleurs", version=None)
    engine.dispose()

    avant = len(erreurs_js)
    champ.type("ma version")
    expect(page.locator("[data-conflit]")).to_be_visible()
    expect(page.locator("[data-enregistrement]")).to_have_text(
        "En attente de votre choix"
    )
    page.locator("[data-conflit-reprendre]").click()
    expect(page.locator("[data-conflit]")).to_be_hidden()
    expect(champ).to_have_value("écrit ailleurs")
    # Seule erreur de la page : le 409 de l'enregistrement refusé.
    assert all("409" in e for e in erreurs_js[avant:])


@pytest.mark.skipif(
    not moteur_ocr.moteur_disponible(), reason="extra `ocr` non installé"
)
def test_reconnaitre_les_zones_vides_puis_une_zone(
    page: Page, serveur: str, base_e2e: Path, erreurs_js: list[str]
) -> None:
    """Lot 5 bis, avec le vrai moteur : « Reconnaître les zones vides » lit
    les deux lignes de la page du PDF ; une zone retouchée n'est pas relue."""
    engine = creer_engine(base_e2e)
    with creer_session_factory(engine)() as s:
        pdf = s.scalar(select(Fichier).where(Fichier.nom_fichier == "PF-1.pdf"))
        # Sans accès aux binaires : pas de pré-remplissage, deux zones vides.
        creer_zone(s, pdf, 1, Cadre(250, 240, 2000, 70))
        creer_zone(s, pdf, 1, Cadre(250, 318, 2000, 55))
        fid = pdf.id
    engine.dispose()
    page.goto(f"{serveur}/item/PF-1/transcription?fonds=PF&fichier={fid}&page=1")
    champ = page.locator("[data-texte-zone]")
    expect(champ).to_be_enabled()
    expect(champ).to_have_value("")

    page.locator("[data-reconnaitre-page]").click()
    etat = page.locator("[data-reconnaissance]")
    expect(etat).to_have_text("2 zones lues", timeout=60_000)
    expect(champ).to_have_value("LAS COMISIONES OBRERAS")
    expect(page.locator(".transcription-origine")).to_have_text(["reconnu", "reconnu"])
    expect(page.locator(".transcription-zone-lien").nth(1)).to_have_text(
        "Cuando el señor De la Mata"
    )

    # Retouchée, la zone n'est plus relue : refus sans requête.
    champ.fill("Las Comisiones Obreras")
    expect(page.locator("[data-enregistrement]")).to_have_text("Enregistré")
    page.locator("[data-reconnaitre]").click()
    expect(page.locator("[data-erreur]")).to_contain_text("retouchée à la main")
    expect(champ).to_have_value("Las Comisiones Obreras")
    assert erreurs_js == []
