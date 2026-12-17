"""Commentaires sur un passage en navigateur (TRA-1, lot 4 bis) : sélectionner
un passage montre la bulle « Commenter ce passage » ; le commentaire
enregistré surligne son passage ; corriger le texte réancre ce qui se
retrouve et laisse « à revoir » ce qui ne se retrouve pas ; « Réancrer »
puis une nouvelle sélection le remet en place ; détacher, supprimer ; la
liseuse lit, sans formulaire.

Un item PF-1 d'une image dont la page a du texte.
"""

from __future__ import annotations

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

TEXTE = (
    "LAS COMISIONES OBRERAS\n"
    "LOS OJOS PARDOS\n"
    "Cuando el señor De la Mata\n"
    "Gorostizaga se dispuso a ir al encuentro."
)
CATALOGAGE = "/item/PF-1/visionneuse?fonds=PF&fichier_courant=1"


@pytest.fixture
def base_e2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scans = tmp_path / "scans"
    scans.mkdir()
    Image.new("RGB", (1200, 1680), "white").save(scans / "PF-1_01.jpg")
    db = tmp_path / "commentaires.db"
    engine = creer_engine(db)
    Base.metadata.create_all(engine)
    assurer_tables_fts(engine)
    with creer_session_factory(engine)() as s:
        fonds = creer_fonds(s, FormulaireFonds(cote="PF", titre="Por Favor"))
        it = make_item(fonds, "PF-1")
        s.add(it)
        s.flush()
        f = Fichier(
            item_id=it.id,
            nom_fichier="PF-1_01.jpg",
            racine="scans",
            chemin_relatif="PF-1_01.jpg",
            apercu_chemin="PF-1_01.jpg",
            largeur_px=1200,
            hauteur_px=1680,
            ordre=1,
        )
        s.add(f)
        s.flush()
        s.add(PageFichier(fichier_id=f.id, numero=1, texte=TEXTE, texte_source="pdf"))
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


SELECTIONNER = """(citation) => {
  const bloc = document.querySelector('[data-texte-lu]');
  const i = bloc.textContent.indexOf(citation);
  if (i < 0) return false;
  function point(n) {
    const w = document.createTreeWalker(bloc, NodeFilter.SHOW_TEXT);
    let acc = 0, nd;
    while ((nd = w.nextNode())) {
      if (acc + nd.length >= n) return [nd, n - acc];
      acc += nd.length;
    }
  }
  const [a, ao] = point(i), [b, bo] = point(i + citation.length);
  const r = document.createRange();
  r.setStart(a, ao);
  r.setEnd(b, bo);
  const s = getSelection();
  s.removeAllRanges();
  s.addRange(r);
  document.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
  return true;
}"""


def _selectionner(page: Page, citation: str) -> None:
    assert page.evaluate(SELECTIONNER, citation), citation


def test_commenter_reancrer_detacher_supprimer(serveur: str, page: Page) -> None:
    erreurs: list[str] = []
    page.on("console", lambda m: erreurs.append(m.text) if m.type == "error" else None)
    page.on("dialog", lambda d: d.accept())
    page.goto(f"{serveur}{CATALOGAGE}")

    # Sélectionner, la bulle, le formulaire.
    _selectionner(page, "LOS OJOS PARDOS")
    bulle = page.locator(".bulle-commentaire")
    expect(bulle).to_have_text("Commenter ce passage")
    bulle.click()
    formulaire = page.locator("[data-commentaire-creer]")
    expect(formulaire).to_be_visible()
    expect(formulaire.locator("[data-citation]")).to_have_text("« LOS OJOS PARDOS »")
    formulaire.locator("[name=note]").fill("Le titre de l'article")
    formulaire.locator("[name=a_verifier]").check()
    formulaire.locator("button[type=submit]").click()
    marque = page.locator("mark.passage")
    expect(marque).to_have_text("LOS OJOS PARDOS")
    expect(marque).to_have_class("passage passage-a-verifier")
    commentaire = page.locator("li.commentaire")
    expect(commentaire).to_contain_text("Le titre de l'article")

    # Cliquer le passage désigne son commentaire.
    marque.click()
    expect(commentaire).to_have_class(
        "commentaire commentaire-ancre commentaire-designe"
    )

    # Corriger le texte dans le passage : « à revoir ».
    page.locator(".texte-edition > summary").click()
    page.locator(".zone-visionneuse textarea[name=texte]").fill(
        TEXTE.replace("OJOS PARDOS", "OJOS VERDES")
    )
    page.locator(".texte-edition button[type=submit]").click()
    commentaire = page.locator("li.commentaire")
    expect(commentaire).to_have_class("commentaire commentaire-a_revoir")
    expect(commentaire).to_contain_text("À revoir")
    expect(page.locator("mark.passage")).to_have_count(0)
    # Replier la saisie pour retrouver le texte lu.
    page.locator(".texte-edition > summary").click()

    # Réancrer : le bouton, puis une sélection, puis « Réancrer ici ».
    page.locator("[data-reancrer]").click()
    _selectionner(page, "LOS OJOS VERDES")
    expect(bulle).to_have_text("Réancrer ici")
    bulle.click()
    expect(page.locator("mark.passage")).to_have_text("LOS OJOS VERDES")
    expect(page.locator("li.commentaire")).to_have_class(
        "commentaire commentaire-ancre"
    )

    # La liseuse lit, sans formulaire, dans les trois dispositions.
    page.goto(f"{serveur}/lire/PF/PF-1?fichier=1")
    expect(page.locator("[data-commentaire-creer]")).to_have_count(0)
    for disposition in ("image", "cote", "texte"):
        page.locator(
            f'[data-disposition-choix="{disposition}"][data-ecran="liseuse"]'
        ).click()
        expect(page.locator("mark.passage")).to_have_text("LOS OJOS VERDES")
        expect(page.locator("mark.passage")).to_be_visible()
        expect(page.locator("li.commentaire")).to_contain_text("Le titre de l'article")

    # Supprimer, au catalogage.
    page.goto(f"{serveur}{CATALOGAGE}")
    page.locator("li.commentaire button.bouton-danger").click()
    expect(page.locator("li.commentaire")).to_have_count(0)
    expect(page.locator("mark.passage")).to_have_count(0)
    assert erreurs == []


def test_detacher_un_commentaire_a_revoir(serveur: str, page: Page) -> None:
    page.goto(f"{serveur}{CATALOGAGE}")
    _selectionner(page, "De la Mata")
    page.locator(".bulle-commentaire").click()
    page.locator("[data-commentaire-creer] [name=note]").fill("Gorostizaga")
    page.locator("[data-commentaire-creer] button[type=submit]").click()
    expect(page.locator("mark.passage")).to_have_text("De la Mata")

    page.locator(".texte-edition > summary").click()
    page.locator(".zone-visionneuse textarea[name=texte]").fill(
        TEXTE.replace("De la Mata", "Delamata")
    )
    page.locator(".texte-edition button[type=submit]").click()
    expect(page.locator("li.commentaire")).to_contain_text("À revoir")
    page.locator("li.commentaire button", has_text="Détacher").click()
    commentaire = page.locator("li.commentaire")
    expect(commentaire).to_have_class("commentaire commentaire-detache")
    expect(commentaire).to_contain_text("Sur la page, sans passage")
    expect(commentaire).to_contain_text("« De la Mata »")
