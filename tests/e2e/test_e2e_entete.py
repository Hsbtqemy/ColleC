"""En-tête en écran étroit (IHM-1, UI-04), rejoué dans Chromium.

Sous 1 280 px, l'en-tête ne garde que le logo, la recherche et le bouton
« Menu », qui déplie le reste (menu_entete.js). Au-dessus, il est complet.
Dans les deux cas, il ne déborde pas de la fenêtre. Cadrage :
`docs/developpeurs/interface-cadrage.md` § 3.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

FICHE = "/item/HK-001?fonds=HK"

# Pages qui portent l'en-tête, dont les deux variantes du bouton de
# consultation (« Mode consultation » sur la fiche, « actif » sur la liseuse).
PAGES = [
    "/",
    FICHE,
    "/collection/HK?fonds=HK",
    "/lire/HK/HK-001",
    "/item/HK-001/visionneuse?fonds=HK",
    "/journal",
    "/import",
]

MESURE = """() => {
  const h = document.querySelector('[data-entete]');
  const r = h.getBoundingClientRect();
  return {
    fenetre: document.documentElement.clientWidth,
    droite: Math.ceil(r.right),
    defilement: h.scrollWidth - h.clientWidth,
    recherche: document.querySelector('#recherche-globale-input')
      .getBoundingClientRect().width,
  };
}"""


@pytest.mark.parametrize("largeur", [320, 400, 1279, 1280])
def test_l_en_tete_tient_dans_la_fenetre(
    page: Page, serveur: str, largeur: int
) -> None:
    page.set_viewport_size({"width": largeur, "height": 800})
    for chemin in PAGES:
        page.goto(serveur + chemin)
        m = page.evaluate(MESURE)
        assert m["droite"] <= m["fenetre"], (chemin, m)
        assert m["defilement"] == 0, (chemin, m)
        # La recherche reste utilisable, même à côté de l'en-tête complet.
        assert m["recherche"] >= 120, (chemin, m)


def test_au_dessus_de_1280_l_en_tete_est_complet(page: Page, serveur: str) -> None:
    page.set_viewport_size({"width": 1280, "height": 800})
    page.goto(serveur + FICHE)
    expect(page.locator("[data-entete-bouton]")).to_be_hidden()
    expect(page.get_by_role("link", name="Nakala")).to_be_visible()
    expect(page.get_by_role("link", name="Mode consultation")).to_be_visible()


def test_le_menu_s_ouvre_et_se_referme(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.set_viewport_size({"width": 400, "height": 800})
    page.goto(serveur + FICHE)
    bouton = page.locator("[data-entete-bouton]")
    nakala = page.get_by_role("link", name="Nakala")
    expect(bouton).to_have_attribute("aria-expanded", "false")
    expect(nakala).to_be_hidden()

    bouton.click()
    expect(bouton).to_have_attribute("aria-expanded", "true")
    expect(nakala).to_be_visible()
    expect(page.get_by_role("link", name="Mode consultation")).to_be_visible()

    # Échap depuis un lien du menu : il se referme, le focus revient au bouton.
    nakala.focus()
    page.keyboard.press("Escape")
    expect(bouton).to_have_attribute("aria-expanded", "false")
    expect(nakala).to_be_hidden()
    expect(bouton).to_be_focused()

    # Un clic ailleurs le referme aussi.
    bouton.click()
    expect(nakala).to_be_visible()
    page.locator("main").click(position={"x": 5, "y": 5})
    expect(nakala).to_be_hidden()
    assert erreurs_js == []


def test_echap_ferme_d_abord_le_sous_menu_importer(page: Page, serveur: str) -> None:
    page.set_viewport_size({"width": 400, "height": 800})
    page.goto(serveur + FICHE)
    page.locator("[data-entete-bouton]").click()
    page.locator("[data-menu-toggle]").click()
    sous_menu = page.locator("[data-menu-panel]")
    expect(sous_menu).to_be_visible()

    page.keyboard.press("Escape")
    expect(sous_menu).to_be_hidden()
    expect(page.get_by_role("link", name="Nakala")).to_be_visible()

    page.keyboard.press("Escape")
    expect(page.get_by_role("link", name="Nakala")).to_be_hidden()
