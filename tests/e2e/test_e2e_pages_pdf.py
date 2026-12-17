"""Pages de PDF en navigateur (TRA-1, lot 3 bis) : la liseuse montre un PDF
seul page par page, rendu en image dans OpenSeadragon, avec sa navigation ; une
zone se trace sur une page de PDF depuis l'index et se stocke avec sa page, en
pixels de référence (300 dpi).

Un item PF-2 fait d'un PDF local de trois pages au format lettre (612 × 792
points, soit 2550 × 3300 px de référence) ; un dessin de Cesc en page 2.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from playwright.sync_api import Page, expect
from sqlalchemy import select

from _helpers import make_item
from _pdf_factice import ecrire_pdf
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.api.services.index_pieces import (
    SaisieParticipation,
    ajouter_participation,
)
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import AnnotationRegion, Base, Fichier

pytestmark = pytest.mark.e2e

LARGEUR, HAUTEUR = 2550, 3300


@pytest.fixture
def base_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    ecrire_pdf(scans / "num.pdf", ["Portada", None, "Final"])
    db = tmp_path / "pages.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-2")
        s.add(it)
        s.flush()
        s.add(
            Fichier(
                item_id=it.id,
                nom_fichier="num.pdf",
                racine="scans",
                chemin_relatif="num.pdf",
                ordre=1,
            )
        )
        s.flush()
        s.refresh(it)
        ajouter_participation(
            s,
            it,
            SaisieParticipation(
                nom="Cesc",
                role="Dessin",
                type_piece="Dessin",
                fichier_id=it.fichiers[0].id,
                page=2,
            ),
        )
        s.commit()
    engine.dispose()
    config = tmp_path / "config.yaml"
    config.write_text(
        yaml.safe_dump({"utilisateur": "e2e", "racines": {"scans": str(scans)}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("ARCHIVES_CONFIG", str(config))
    return db


def _zones(db: Path) -> list[AnnotationRegion]:
    engine = creer_engine(db)
    try:
        with creer_session_factory(engine)() as s:
            return list(s.scalars(select(AnnotationRegion)))
    finally:
        engine.dispose()


def _glisser(page: Page, de: tuple[float, float], a: tuple[float, float]) -> None:
    """Un glissé entre deux points en fraction de la page (ajustée, centrée)."""
    boite = page.locator(".visionneuse-osd").bounding_box()
    assert boite is not None
    ratio = LARGEUR / HAUTEUR
    if boite["width"] / boite["height"] > ratio:
        h = boite["height"]
        w = h * ratio
    else:
        w = boite["width"]
        h = w / ratio
    x, y = boite["x"] + (boite["width"] - w) / 2, boite["y"] + (boite["height"] - h) / 2
    page.mouse.move(x + de[0] * w, y + de[1] * h)
    page.mouse.down()
    page.mouse.move(x + a[0] * w, y + a[1] * h, steps=12)
    page.mouse.up()
    page.mouse.move(x + a[0] * w + 6, y + a[1] * h + 6, steps=3)


def test_la_liseuse_feuillette_un_pdf_rendu_en_image(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(f"{serveur}/lire/PF/PF-2?page=2")
    expect(page.locator(".visionneuse-osd canvas").first).to_be_visible()
    expect(page.locator("[data-page-pdf-total]")).to_have_text("/ 3")
    page.locator("[data-page-suivante]").click()
    expect(page).to_have_url(re.compile(r"page=3"))
    expect(page.locator("[data-page-pdf-total]")).to_have_text("/ 3")
    # Dernière page : plus de suivante.
    expect(page.locator("[data-page-suivante]")).to_have_count(0)
    page.get_by_role("link", name="Document entier").click()
    expect(page.locator(".visionneuse-pdf[data-pdf-url]")).to_be_visible()
    assert erreurs_js == []


def test_tracer_une_zone_sur_une_page_de_pdf(
    page: Page, serveur: str, base_e2e: Path, erreurs_js: list[str]
) -> None:
    page.goto(f"{serveur}/item/PF-2/index?fonds=PF")
    expect(page.get_by_role("link", name="num.pdf — p. 2")).to_be_visible()
    page.get_by_text("Compléter").click()
    page.get_by_role("link", name="Tracer la zone").click()
    expect(page.get_by_text("page 2 du PDF")).to_be_visible()
    expect(page.locator(".visionneuse-osd canvas").first).to_be_visible()
    page.wait_for_timeout(800)  # fin de l'animation d'ouverture d'OpenSeadragon

    _glisser(page, (0.25, 0.25), (0.5, 0.5))
    enregistrer = page.locator("[data-zone-enregistrer]")
    expect(enregistrer).to_be_enabled()
    enregistrer.click()
    expect(page).to_have_url(re.compile(r"/item/PF-2/index\?"))

    (zone,) = _zones(base_e2e)
    assert zone.page == 2
    m = re.match(r"xywh=pixel:(\d+),(\d+),(\d+),(\d+)$", zone.selecteur)
    assert m, zone.selecteur
    # Tracée sur le rendu, stockée en pixels de référence de la page.
    attendu = (LARGEUR / 4, HAUTEUR / 4, LARGEUR / 4, HAUTEUR / 4)
    assert all(abs(int(v) - a) <= 60 for v, a in zip(m.groups(), attendu, strict=True))
    assert erreurs_js == []


def test_rattacher_une_annotation_d_une_page_de_pdf_a_sa_piece(
    page: Page, serveur: str, base_e2e: Path, erreurs_js: list[str]
) -> None:
    """La visionneuse de catalogage sur la page 2 : le widget propose la pièce
    de cette page, l'annotation se crée sur la page 2."""
    page.goto(f"{serveur}/item/PF-2/visionneuse?fonds=PF&page=2")
    expect(page.locator(".visionneuse-osd canvas").first).to_be_visible()
    page.wait_for_timeout(800)
    page.locator("[data-annoter-toggle]").click()
    _glisser(page, (0.1, 0.1), (0.3, 0.2))

    choix = page.get_by_label("Pièce de l'index")
    expect(choix).to_be_visible()
    choix.select_option(label="Dessin — Cesc")
    page.locator(".r6o-btn").filter(has_text=re.compile("^(OK|Ok)$")).click()
    expect(page.locator("[data-liste] li")).to_have_count(1)

    (zone,) = _zones(base_e2e)
    assert zone.page == 2
    engine = creer_engine(base_e2e)
    try:
        with creer_session_factory(engine)() as s:
            lie = s.get(AnnotationRegion, zone.id).emplacements
            assert [e.page for e in lie] == [2]
    finally:
        engine.dispose()
    assert erreurs_js == []
