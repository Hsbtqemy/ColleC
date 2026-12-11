"""Scénario htmx 4, rejoué dans Chromium (REF-3).

Édition en ligne du cartouche item (Entrée, Échap, clic ailleurs, Annuler,
état, date, conflit de version, clavier seul), des bandeaux et synthèses
de collection et de fonds (phase, refus 422, suggestions), tri du
tableau, panneau Colonnes et liseuse. Chaque test finit sans erreur
JavaScript.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.e2e

FICHE = "/item/HK-001?fonds=HK"
COLLECTION = "/collection/HK?fonds=HK"
FONDS = "/fonds/HK"
LISEUSE = "/lire/HK/HK-001"


def _valeur(page: Page, champ: str):
    return page.locator(f'[data-edit-field="{champ}"] [data-value]')


def _ouvrir(page: Page, champ: str):
    """Double-clic sur la valeur : l'éditeur rendu serveur s'ouvre."""
    _valeur(page, champ).locator("[hx-get]").first.dblclick()
    editeur = page.locator("[data-inline-editeur]")
    expect(editeur).to_be_visible()
    return editeur


def test_entree_enregistre_et_persiste(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + FICHE)
    editeur = _ouvrir(page, "titre")
    champ = editeur.locator("input[name=valeur]")
    expect(champ).to_be_focused()
    # Le texte existant est sélectionné : une frappe le remplace.
    assert page.evaluate(
        "() => { const e = document.activeElement;"
        " return e.selectionStart === 0 && e.selectionEnd === e.value.length; }"
    )
    champ.fill("Titre saisi au clavier")
    champ.press("Enter")
    expect(page.locator("[data-inline-editeur]")).to_have_count(0)
    expect(_valeur(page, "titre")).to_contain_text("Titre saisi au clavier")
    page.reload()
    expect(_valeur(page, "titre")).to_contain_text("Titre saisi au clavier")
    assert erreurs_js == []


def test_echap_annule(page: Page, serveur: str, erreurs_js: list[str]) -> None:
    page.goto(serveur + FICHE)
    avant = _valeur(page, "titre").inner_text()
    editeur = _ouvrir(page, "titre")
    editeur.locator("input[name=valeur]").fill("Ne doit pas rester")
    editeur.locator("input[name=valeur]").press("Escape")
    expect(page.locator("[data-inline-editeur]")).to_have_count(0)
    expect(_valeur(page, "titre")).to_have_text(avant)
    assert erreurs_js == []


def test_clic_ailleurs_enregistre(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + FICHE)
    editeur = _ouvrir(page, "titre")
    editeur.locator("input[name=valeur]").fill("Titre enregistré au clic ailleurs")
    page.locator("h1").first.click()
    expect(_valeur(page, "titre")).to_contain_text("Titre enregistré au clic ailleurs")
    assert erreurs_js == []


def test_annuler_n_enregistre_pas(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + FICHE)
    avant = _valeur(page, "titre").inner_text()
    editeur = _ouvrir(page, "titre")
    editeur.locator("input[name=valeur]").fill("Ne doit pas rester non plus")
    editeur.locator("[data-inline-annuler]").click()
    expect(page.locator("[data-inline-editeur]")).to_have_count(0)
    expect(_valeur(page, "titre")).to_have_text(avant)
    page.reload()
    expect(_valeur(page, "titre")).to_have_text(avant)
    assert erreurs_js == []


def test_etat_met_a_jour_le_badge(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + FICHE)
    badge = page.locator("#badge-etat-item")
    avant = badge.inner_text()
    editeur = _ouvrir(page, "etat_catalogage")
    editeur.locator("select[name=valeur]").select_option("valide")
    expect(page.locator("[data-inline-editeur]")).to_have_count(0)
    expect(badge).not_to_have_text(avant)
    expect(badge).to_contain_text(re.compile("valid", re.IGNORECASE))
    assert erreurs_js == []


def test_date_met_a_jour_l_annee(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + FICHE)
    editeur = _ouvrir(page, "date")
    editeur.locator("input[name=valeur]").fill("1975-04")
    editeur.locator("input[name=valeur]").press("Enter")
    expect(page.locator("#valeur-annee")).to_contain_text("1975")
    assert erreurs_js == []


def test_conflit_de_version_409(
    page: Page, serveur: str, base_e2e: Path, erreurs_js: list[str]
) -> None:
    """L'item change ailleurs entre l'ouverture et l'enregistrement :
    le conflit s'affiche dans la ligne, la saisie n'écrase rien."""
    page.goto(serveur + FICHE)
    editeur = _ouvrir(page, "titre")
    with sqlite3.connect(base_e2e) as cnx:
        cnx.execute("UPDATE item SET version = version + 1 WHERE cote = 'HK-001'")
    editeur.locator("input[name=valeur]").fill("Écriture concurrente")
    editeur.locator("input[name=valeur]").press("Enter")
    alerte = _valeur(page, "titre").locator("[role=alert]")
    expect(alerte).to_contain_text("Conflit")
    # Le 409 est une réponse attendue, pas une erreur JavaScript ; le
    # navigateur journalise seulement l'échec HTTP de la ressource.
    assert [e for e in erreurs_js if "409" not in e] == []


def test_clavier_seul_ouvre_enregistre_et_rend_le_focus(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    """Tab jusqu'à la zone, Entrée l'ouvre ; après Entrée (enregistrer) ou
    Échap (annuler), le focus revient sur la zone : on peut continuer au
    clavier sans repartir du haut de la page."""
    page.goto(serveur + FICHE)
    zone = _valeur(page, "titre").locator(".zone-editable")
    zone.focus()
    page.keyboard.press("Enter")
    champ = page.locator("[data-inline-editeur] input[name=valeur]")
    expect(champ).to_be_focused()
    page.keyboard.type("Titre tapé sans souris")
    page.keyboard.press("Enter")
    expect(page.locator("[data-inline-editeur]")).to_have_count(0)
    expect(_valeur(page, "titre")).to_contain_text("Titre tapé sans souris")
    zone = _valeur(page, "titre").locator(".zone-editable")
    expect(zone).to_be_focused()

    page.keyboard.press("Enter")
    expect(champ).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("[data-inline-editeur]")).to_have_count(0)
    expect(_valeur(page, "titre").locator(".zone-editable")).to_be_focused()
    assert erreurs_js == []


def test_collection_titre_et_phase(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + COLLECTION)
    editeur = _ouvrir(page, "titre")
    editeur.locator("input[name=valeur]").fill("Miroir HK renommée")
    editeur.locator("input[name=valeur]").press("Enter")
    expect(_valeur(page, "titre")).to_contain_text("Miroir HK renommée")

    editeur = _ouvrir(page, "phase")
    editeur.locator("select[name=valeur]").select_option("finalisation")
    expect(page.locator("[data-inline-editeur]")).to_have_count(0)
    expect(_valeur(page, "phase")).to_contain_text("finalisation")
    page.reload()
    expect(_valeur(page, "titre")).to_contain_text("Miroir HK renommée")
    expect(_valeur(page, "phase")).to_contain_text("finalisation")
    assert erreurs_js == []


def test_collection_titre_vide_refuse_422(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    """Le refus revient dans l'éditeur, avec la saisie et le motif."""
    page.goto(serveur + COLLECTION)
    avant = _valeur(page, "titre").inner_text()
    editeur = _ouvrir(page, "titre")
    editeur.locator("input[name=valeur]").fill("")
    editeur.locator("input[name=valeur]").press("Enter")
    expect(_valeur(page, "titre").locator("[role=alert]")).to_be_visible()
    expect(page.locator("[data-inline-editeur]")).to_have_count(1)
    page.reload()
    expect(_valeur(page, "titre")).to_have_text(avant)
    assert [e for e in erreurs_js if "422" not in e] == []


def test_fonds_identifiant_avec_suggestions(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + FONDS)
    responsable = _ouvrir(page, "responsable_archives")
    champ = responsable.locator("input[name=valeur]")
    expect(champ).to_have_attribute("list", "suggestions-responsable_archives")
    assert responsable.locator("datalist option").count() >= 1
    champ.fill("Responsable saisi en ligne")
    page.locator("h1").first.click()  # clic ailleurs : enregistre
    valeur = _valeur(page, "responsable_archives")
    expect(valeur).to_contain_text("Responsable saisi en ligne")
    page.reload()
    valeur = _valeur(page, "responsable_archives")
    expect(valeur).to_contain_text("Responsable saisi en ligne")
    assert erreurs_js == []


def test_tri_du_tableau(page: Page, serveur: str, erreurs_js: list[str]) -> None:
    page.goto(serveur + COLLECTION)
    entete = page.locator('#tableau-items th[data-sort-key="titre"]')
    expect(entete).to_have_attribute("aria-sort", "none")
    entete.click()
    expect(page).to_have_url(re.compile(r"tri=titre"))
    expect(
        page.locator('#tableau-items th[data-sort-key="titre"]')
    ).not_to_have_attribute("aria-sort", "none")
    assert erreurs_js == []


def test_panneau_colonnes(page: Page, serveur: str, erreurs_js: list[str]) -> None:
    """Le piège de la migration : le panneau se câblait sur `after:swap`,
    émis sous htmx 4 par le déclencheur et plus par la cible."""
    page.goto(serveur + COLLECTION)
    colonnes = page.locator("#tableau-items thead th")
    avant = colonnes.count()
    page.locator('[data-action="columns"]').click()
    modale = page.locator("[data-modal-colonnes]")
    expect(modale).to_be_visible()
    expect(modale).to_have_attribute("data-cable", "1")
    modale.locator("[data-ajouter]").first.click()
    modale.locator("button[type=submit]").click()
    expect(colonnes).to_have_count(avant + 1)
    assert erreurs_js == []


def test_liseuse_page_suivante(page: Page, serveur: str, erreurs_js: list[str]) -> None:
    page.goto(serveur + LISEUSE)
    page.locator('a[title="Page suivante"]').first.click()
    expect(page).to_have_url(re.compile(r"fichier=2"))
    expect(page.locator("#zone-visionneuse")).not_to_have_class(
        re.compile("en-chargement")
    )
    assert erreurs_js == []
