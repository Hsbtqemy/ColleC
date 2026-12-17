"""Zones de l'index en navigateur (TRA-1, lot 3) : Annotorious 2.7 sous la CSP
de ColleC, le tracé d'une zone depuis l'index et son rattachement à une pièce
dans la visionneuse, en pixels de référence.

Un item PF-1 d'une image : l'original fait 2000 × 2800 px, la visionneuse
montre son aperçu de 1200 × 1680 px ; une zone tracée sur l'aperçu se stocke
donc à l'échelle 5/3.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from PIL import Image, ImageDraw
from playwright.sync_api import Page, expect
from sqlalchemy import select

from _helpers import make_item
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.index_pieces import (
    SaisieParticipation,
    ajouter_participation,
)
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import AnnotationRegion, Base, Emplacement, Fichier

pytestmark = pytest.mark.e2e

LARGEUR, HAUTEUR = 2000, 2800


@pytest.fixture
def base_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Remplace la base de démo : un item, une image et son aperçu, une
    pièce (un dessin de Perich) sur l'image ; config sans clé."""
    scans, miniatures = tmp_path / "scans", tmp_path / "miniatures"
    scans.mkdir()
    miniatures.mkdir()
    Image.new("RGB", (LARGEUR, HAUTEUR), "white").save(scans / "PF-1_01.jpg")
    apercu = Image.new("RGB", (1200, 1680), "white")
    dessin = ImageDraw.Draw(apercu)
    for y in range(0, 1680, 120):
        dessin.line([(0, y), (1200, y)], fill="gray", width=3)
    apercu.save(miniatures / "PF-1_01.jpg")

    db = tmp_path / "zones.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-1")
        s.add(it)
        s.flush()
        s.add(
            Fichier(
                item_id=it.id,
                nom_fichier="PF-1_01.jpg",
                racine="scans",
                chemin_relatif="PF-1_01.jpg",
                apercu_chemin="PF-1_01.jpg",
                largeur_px=LARGEUR,
                hauteur_px=HAUTEUR,
                ordre=1,
            )
        )
        s.flush()
        s.refresh(it)
        ajouter_participation(
            s,
            it,
            SaisieParticipation(
                nom="Perich",
                role="Dessin",
                type_piece="Dessin",
                fichier_id=it.fichiers[0].id,
            ),
        )
        s.commit()
    engine.dispose()
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump(
            {
                "utilisateur": "e2e",
                "racines": {"scans": str(scans), "miniatures": str(miniatures)},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


def _zones(db: Path) -> list[AnnotationRegion]:
    engine = creer_engine(db)
    try:
        with creer_session_factory(engine)() as s:
            zones = list(s.scalars(select(AnnotationRegion)))
            for z in zones:
                z.emplacements  # noqa: B018 (charge le lien avant fermeture)
            return zones
    finally:
        engine.dispose()


def _emplacement(db: Path) -> Emplacement:
    engine = creer_engine(db)
    try:
        with creer_session_factory(engine)() as s:
            return s.scalar(select(Emplacement))
    finally:
        engine.dispose()


def _image_a_l_ecran(page: Page) -> dict[str, float]:
    """Le cadre de l'image dans la visionneuse (ajustée, centrée)."""
    boite = page.locator(".visionneuse-osd").bounding_box()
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
    """Un glissé entre deux points exprimés en fraction de l'image."""
    cadre = _image_a_l_ecran(page)
    x0, y0 = cadre["x"] + de[0] * cadre["w"], cadre["y"] + de[1] * cadre["h"]
    x1, y1 = cadre["x"] + a[0] * cadre["w"], cadre["y"] + a[1] * cadre["h"]
    page.mouse.move(x0, y0)
    page.mouse.down()
    page.mouse.move(x1, y1, steps=12)
    page.mouse.up()
    # Comme un vrai pointeur, quelques mouvements dans l'image avant d'en
    # sortir : Annotorious 2.7 y recalcule la forme survolée (sans eux, sa
    # sortie de l'image lit l'objet du tracé et lève `getAttribute`).
    page.mouse.move(x1 + 6, y1 + 6, steps=3)


def _rectangle(selecteur: str) -> tuple[int, ...]:
    m = re.match(r"xywh=pixel:(\d+),(\d+),(\d+),(\d+)$", selecteur)
    assert m, selecteur
    return tuple(int(v) for v in m.groups())


def _proche(
    valeurs: tuple[int, ...], attendu: tuple[int, ...], tolerance: float
) -> bool:
    return all(abs(v - a) <= tolerance for v, a in zip(valeurs, attendu, strict=True))


def test_tracer_une_zone_depuis_l_index(
    page: Page, serveur: str, base_e2e: Path, erreurs_js: list[str]
) -> None:
    e = _emplacement(base_e2e)
    page.goto(f"{serveur}/item/PF-1/index?fonds=PF")
    page.get_by_text("Compléter").click()
    page.get_by_role("link", name="Tracer la zone").click()
    expect(page.locator(".visionneuse-osd canvas").first).to_be_visible()
    page.wait_for_timeout(800)  # fin de l'animation d'ouverture d'OpenSeadragon

    _glisser(page, (0.25, 0.25), (0.5, 0.5))
    enregistrer = page.locator("[data-zone-enregistrer]")
    expect(enregistrer).to_be_enabled()
    enregistrer.click()
    expect(page).to_have_url(re.compile(r"/item/PF-1/index\?"))
    expect(page.locator("[data-zones]")).to_have_text("· zone")

    zones = _zones(base_e2e)
    assert len(zones) == 1 and zones[0].emplacements[0].id == e.id
    # Tracée sur l'aperçu (1200 px), stockée en pixels de l'original (2000 px).
    assert _proche(_rectangle(zones[0].selecteur), (500, 700, 500, 700), 40)
    assert erreurs_js == []


def test_rattacher_une_annotation_a_une_piece_dans_la_visionneuse(
    page: Page, serveur: str, base_e2e: Path, erreurs_js: list[str]
) -> None:
    page.goto(f"{serveur}/item/PF-1/visionneuse?fonds=PF")
    expect(page.locator(".visionneuse-osd canvas").first).to_be_visible()
    page.wait_for_timeout(800)
    page.locator("[data-annoter-toggle]").click()
    _glisser(page, (0.1, 0.1), (0.3, 0.2))

    choix = page.get_by_label("Pièce de l'index")
    expect(choix).to_be_visible()
    choix.select_option(label="Dessin — Perich")
    page.locator(".r6o-btn").filter(has_text=re.compile("^(OK|Ok)$")).click()

    panneau = page.locator("[data-liste] li")
    expect(panneau).to_have_count(1)
    expect(panneau.first).to_contain_text("Perich")
    zones = _zones(base_e2e)
    assert len(zones) == 1 and zones[0].emplacements, "zone non rattachée"
    assert zones[0].corps == []  # le lien est sur l'emplacement
    assert _proche(_rectangle(zones[0].selecteur), (200, 280, 400, 280), 40)
    assert erreurs_js == []
