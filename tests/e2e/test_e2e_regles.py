"""Règles d'écriture de l'interface (refondation § 5), rejouées dans Chromium.

- l'en-tête anti-CSRF part avec les requêtes HTMX, et un formulaire POST
  classique passe sans lui (`Sec-Fetch-Site: same-origin`) ;
- les comportements sortis des gabarits (formulaires.js) marchent :
  confirmation, clé dérivée du libellé, case mémorisée ;
- le tri s'active au clavier ;
- les pages se chargent sous la CSP que pose l'application (ni script ni
  style en ligne), sans violation.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from archives_tool.api.middleware import POLITIQUE_CSP

pytestmark = pytest.mark.e2e

FICHE = "/item/HK-001?fonds=HK"
COLLECTION = "/collection/HK?fonds=HK"
COLLECTION_LIBRE = "/collection/FA-OEUVRES?fonds=FA"
CHAMPS = "/collection/HK/champs?fonds=HK"
VISIONNEUSE = "/item/HK-001/visionneuse?fonds=HK"


def test_htmx_pose_l_en_tete_anti_csrf(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + FICHE)
    page.locator('[data-edit-field="titre"] [data-value] [hx-get]').first.dblclick()
    champ = page.locator("[data-inline-editeur] input[name=valeur]")
    champ.fill("Titre et en-tête")
    with page.expect_request(lambda r: r.method == "POST") as requete:
        champ.press("Enter")
    assert requete.value.headers.get("x-collec-requete") == "1"
    expect(page.locator('[data-edit-field="titre"] [data-value]')).to_contain_text(
        "Titre et en-tête"
    )
    assert erreurs_js == []


def test_formulaire_classique_confirmation_puis_envoi(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    """« − Retirer » : un <form method=post> classique, avec data-confirmer.
    Refuser la confirmation n'envoie rien ; l'accepter envoie, et le garde
    anti-CSRF laisse passer (le navigateur déclare same-origin)."""
    page.goto(serveur + COLLECTION_LIBRE)
    lignes = page.locator("#tableau-items tbody tr")
    avant = lignes.count()
    assert avant >= 1
    envois: list[str] = []
    page.on("request", lambda r: envois.append(r.url) if r.method == "POST" else None)

    page.once("dialog", lambda d: d.dismiss())
    page.locator('button[aria-label^="Retirer"]').first.click()
    page.wait_for_timeout(300)
    assert envois == []
    expect(lignes).to_have_count(avant)

    page.once("dialog", lambda d: d.accept())
    with page.expect_response(lambda r: r.request.method == "POST") as reponse:
        page.locator('button[aria-label^="Retirer"]').first.click()
    assert reponse.value.status < 400, reponse.value.status
    page.wait_for_load_state()
    expect(page.locator("#tableau-items tbody tr")).to_have_count(avant - 1)
    assert erreurs_js == []


def test_tri_au_clavier(page: Page, serveur: str, erreurs_js: list[str]) -> None:
    page.goto(serveur + COLLECTION)
    lien = page.locator('#tableau-items th[data-sort-key="titre"] a')
    lien.focus()
    expect(lien).to_be_focused()
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(r"tri=titre"))
    expect(
        page.locator('#tableau-items th[data-sort-key="titre"]')
    ).not_to_have_attribute("aria-sort", "none")
    assert erreurs_js == []


def test_cle_derivee_du_libelle(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + CHAMPS)
    libelle = page.locator("#champ-libelle")
    cle = page.locator("#champ-cle")
    libelle.fill("1er Éditeur à l'œuvre")
    expect(cle).to_have_value("er_editeur_a_l_oeuvre")
    cle.fill("ma_cle")
    libelle.fill("Autre libellé")
    expect(cle).to_have_value("ma_cle")
    assert erreurs_js == []


def test_case_epinglee_memorisee(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    page.goto(serveur + VISIONNEUSE)
    case = page.locator("#panneau-fichiers-pin")
    expect(case).not_to_be_checked()
    case.evaluate("c => c.click()")  # case masquée : piloté par son libellé visible
    expect(case).to_be_checked()
    page.reload()
    expect(page.locator("#panneau-fichiers-pin")).to_be_checked()
    assert erreurs_js == []


@pytest.mark.parametrize(
    "chemin",
    [
        "/",
        FICHE,
        COLLECTION,
        COLLECTION_LIBRE,
        "/fonds/HK",
        "/lire/HK/HK-001",
        VISIONNEUSE,
        CHAMPS,
        "/vocabulaires",
        "/etiquettes",
        "/recherche?q=hara",
        "/fonds",
        "/journal",
        "/nakala",
        "/sharedocs",
        "/import",
    ],
)
def test_pages_sous_csp_stricte(
    page: Page, serveur: str, erreurs_js: list[str], chemin: str
) -> None:
    violations: list[str] = []
    page.expose_function("signalerViolation", lambda v: violations.append(v))
    page.add_init_script(
        "document.addEventListener('securitypolicyviolation', e =>"
        " window.signalerViolation(e.violatedDirective + ' ' + (e.blockedURI || '')"
        " + ' ' + (e.sourceFile || '') + ':' + e.lineNumber));"
    )
    reponse = page.goto(serveur + chemin)
    assert reponse is not None and reponse.status == 200
    # La politique est celle de l'application (middleware_csp), pas une
    # politique posée par le test.
    assert reponse.headers.get("content-security-policy") == POLITIQUE_CSP
    page.wait_for_load_state("networkidle")
    assert violations == []
    assert erreurs_js == []


def test_couleur_d_etiquette_sous_csp(
    page: Page, serveur: str, erreurs_js: list[str]
) -> None:
    """La couleur d'une étiquette vient de la feuille (data-couleur), pas
    d'un style= que la CSP bloquerait : elle doit s'afficher."""
    violations: list[str] = []
    page.expose_function("signalerViolation", lambda v: violations.append(v))
    page.add_init_script(
        "document.addEventListener('securitypolicyviolation', e =>"
        " window.signalerViolation(e.violatedDirective + ' ' + (e.sample || '')));"
    )
    page.goto(serveur + "/etiquettes")
    page.fill("#etiquette-libelle", "Urgent")
    page.select_option("#etiquette-couleur", label="Rouge")
    page.get_by_role("button", name="Créer").click()
    apercu = page.locator(".etiquette-apercu", has_text="Urgent")
    expect(apercu).to_have_css("background-color", "rgb(226, 75, 74)")  # #E24B4A
    assert violations == []
    assert erreurs_js == []
