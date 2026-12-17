"""Dispositions en navigateur (TRA-1, lot 4) : le sélecteur « Image · Image et
texte · Texte » change la mise en page sans recharger, le choix survit au
rechargement et au changement de page (échange HTMX) ; la barre « Annoter »
reste sur l'image ; en « Texte », la notice, les fichiers et l'image sont
repliés, et se rouvrent sur demande (l'image à droite du texte) ; OpenSeadragon reprend sa taille en revenant à « Image ».

Un item PF-1 de deux images : la première a du texte, la seconde non.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from PIL import Image
from playwright.sync_api import Page, expect

from _helpers import make_item
from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
from archives_tool.db import assurer_tables_fts, creer_engine, creer_session_factory
from archives_tool.models import Base, Fichier, PageFichier

pytestmark = pytest.mark.e2e


@pytest.fixture
def base_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    scans.mkdir()
    for n in (1, 2):
        Image.new("RGB", (1200, 1680), "white").save(scans / f"PF-1_0{n}.jpg")
    db = tmp_path / "dispositions.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-1")
        s.add(it)
        s.flush()
        for n in (1, 2):
            s.add(
                Fichier(
                    item_id=it.id,
                    nom_fichier=f"PF-1_0{n}.jpg",
                    racine="scans",
                    chemin_relatif=f"PF-1_0{n}.jpg",
                    apercu_chemin=f"PF-1_0{n}.jpg",
                    largeur_px=1200,
                    hauteur_px=1680,
                    ordre=n,
                )
            )
        s.flush()
        s.refresh(it)
        s.add(
            PageFichier(
                fichier_id=it.fichiers[0].id,
                numero=1,
                texte="Primera página, Cesc",
                texte_source="manuel",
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


def _boite(page: Page, selecteur: str) -> dict[str, float]:
    boite = page.locator(selecteur).first.bounding_box()
    assert boite is not None, selecteur
    return boite


def _choisir(page: Page, ecran: str, valeur: str) -> None:
    page.locator(f'[data-disposition-choix="{valeur}"][data-ecran="{ecran}"]').click()


def test_la_liseuse_change_de_disposition_et_s_en_souvient(
    serveur: str, page: Page
) -> None:
    erreurs: list[str] = []
    page.on("console", lambda m: erreurs.append(m.text) if m.type == "error" else None)
    page.goto(f"{serveur}/lire/PF/PF-1?fichier=1")
    zone = page.locator("#zone-visionneuse")
    expect(zone).to_have_attribute("data-disposition", "image")
    expect(page.locator(".visionneuse-osd .openseadragon-canvas")).to_be_visible()

    # Image et texte : le texte en colonne, à droite de l'image.
    _choisir(page, "liseuse", "cote")
    expect(zone).to_have_attribute("data-disposition", "cote")
    texte = page.locator("details[data-texte-pages]")
    expect(texte).to_contain_text("Primera página, Cesc")
    osd = _boite(page, ".visionneuse-osd")
    assert _boite(page, "details[data-texte-pages]")["x"] >= osd["x"] + osd["width"]
    cookies = {c["name"]: c["value"] for c in page.context.cookies()}
    assert cookies["collec_disposition_liseuse"] == "cote"

    # Page suivante (échange HTMX) : la disposition et le sélecteur restent.
    page.locator('#bandeau-liseuse a[title="Page suivante"]').click()
    expect(page).to_have_url(re.compile(r"fichier=2"))
    expect(zone).to_have_attribute("data-disposition", "cote")
    expect(page.locator("details[data-texte-pages]")).to_contain_text(
        "Pas de texte pour cette page."
    )
    expect(page.locator("[data-dispositions]")).to_be_visible()

    # Le rechargement garde le choix (rendu serveur, sans clignotement).
    page.reload()
    expect(zone).to_have_attribute("data-disposition", "cote")

    # Texte : la notice, les fichiers et l'image sont repliés ; le texte prend
    # toute la largeur de la page.
    panneaux = page.locator("[data-bascule-panneaux]")
    expect(panneaux).to_be_hidden()
    _choisir(page, "liseuse", "texte")
    expect(zone).to_have_attribute("data-disposition", "texte")
    expect(page.locator(".visionneuse-osd")).to_be_hidden()
    expect(page.locator(".zone-meta-liseuse")).to_be_hidden()
    expect(page.locator(".zone-vignettes-liseuse")).to_be_hidden()
    largeur_zone = _boite(page, "#zone-visionneuse")["width"]
    assert largeur_zone > _boite(page, ".layout-liseuse")["width"] * 0.95
    assert _boite(page, "details[data-texte-pages]")["width"] > largeur_zone * 0.95

    # « Notice et fichiers » les rouvre, et les replie.
    expect(panneaux).to_be_visible()
    panneaux.click()
    expect(panneaux).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".zone-meta-liseuse")).to_be_visible()
    expect(page.locator(".zone-vignettes-liseuse")).to_be_visible()
    panneaux.click()
    expect(page.locator(".zone-meta-liseuse")).to_be_hidden()

    # « Montrer l'image » : elle s'ouvre à droite du texte, et s'en souvient.
    bascule = page.locator("[data-bascule-image]")
    expect(bascule).to_have_text("Montrer l'image")
    bascule.click()
    expect(zone).to_have_attribute("data-image-montree", "")
    expect(bascule).to_have_text("Cacher l'image")
    texte = _boite(page, "details[data-texte-pages]")
    osd = _boite(page, ".visionneuse-osd")
    assert osd["x"] >= texte["x"] + texte["width"]
    assert osd["width"] < texte["width"]
    page.wait_for_function(
        "() => document.querySelector('.openseadragon-canvas').clientWidth > 100"
    )
    cookies = {c["name"]: c["value"] for c in page.context.cookies()}
    assert cookies["collec_image_liseuse"] == "1"
    page.reload()
    expect(zone).to_have_attribute("data-image-montree", "")
    expect(page.locator("[data-bascule-image]")).to_have_text("Cacher l'image")
    page.locator("[data-bascule-image]").click()
    expect(page.locator(".visionneuse-osd")).to_be_hidden()

    # Hors de « Texte », le bouton des panneaux disparaît, les panneaux
    # reviennent.
    _choisir(page, "liseuse", "cote")
    expect(panneaux).to_be_hidden()
    expect(page.locator(".zone-meta-liseuse")).to_be_visible()

    # Retour à Image : OpenSeadragon reprend toute la place ; la page sans
    # texte n'a plus de panneau.
    _choisir(page, "liseuse", "image")
    expect(page.locator("details[data-texte-pages]")).to_be_hidden()
    largeur_zone = _boite(page, "#zone-visionneuse")["width"]
    page.wait_for_function(
        "w => document.querySelector('.openseadragon-canvas').clientWidth > w * 0.9",
        arg=largeur_zone,
    )
    assert erreurs == []


def test_le_catalogage_s_ouvre_en_image_et_texte_annoter_reste_sur_l_image(
    serveur: str, page: Page
) -> None:
    page.goto(f"{serveur}/item/PF-1/visionneuse?fonds=PF&fichier_courant=1")
    zone = page.locator(".zone-visionneuse")
    expect(zone).to_have_attribute("data-disposition", "cote")
    # Le texte lu (lot 4 bis) ; « Modifier le texte » ouvre la saisie.
    expect(page.locator(".zone-visionneuse [data-texte-lu]")).to_be_visible()
    expect(page.locator(".zone-visionneuse textarea[name=texte]")).to_be_hidden()
    page.locator(".texte-edition > summary").click()
    expect(page.locator(".zone-visionneuse textarea[name=texte]")).to_be_visible()
    expect(page.locator(".zone-visionneuse [data-texte-lu]")).to_be_hidden()
    expect(page.locator("[data-annoter-toggle]")).to_be_visible()
    osd = _boite(page, ".visionneuse-osd")
    barre = _boite(page, ".annoter-barre")
    assert barre["x"] + barre["width"] <= osd["x"] + osd["width"] + 1

    # Texte : la saisie en grand, l'image cachée puis montrée à droite, sans
    # barre « Annoter ».
    _choisir(page, "catalogage", "texte")
    expect(zone).to_have_attribute("data-disposition", "texte")
    expect(page.locator(".visionneuse-osd")).to_be_hidden()
    expect(page.locator(".zone-cartouche")).to_be_hidden()
    expect(page.locator(".zone-visionneuse textarea[name=texte]")).to_be_visible()
    page.locator('[data-bascule-panneaux][data-ecran="catalogage"]').click()
    expect(page.locator(".zone-cartouche")).to_be_visible()
    page.locator("[data-bascule-image]").click()
    expect(page.locator(".visionneuse-osd")).to_be_visible()
    expect(page.locator(".annoter-barre")).to_be_hidden()
    saisie = _boite(page, "details.transcription-flottante")
    assert _boite(page, ".visionneuse-osd")["x"] >= saisie["x"] + saisie["width"]

    # Image : le panneau redevient flottant, sur l'image.
    _choisir(page, "catalogage", "image")
    expect(zone).to_have_attribute("data-disposition", "image")
    texte = _boite(page, "details.transcription-flottante")
    osd = _boite(page, ".visionneuse-osd")
    assert texte["x"] < osd["x"] + osd["width"] / 2
