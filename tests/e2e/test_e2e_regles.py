"""Règles d'écriture de l'interface (refondation § 5), rejouées dans Chromium.

- l'en-tête anti-CSRF part avec les requêtes HTMX, et un formulaire POST
  classique passe sans lui (`Sec-Fetch-Site: same-origin`) ;
- les comportements sortis des gabarits (formulaires.js) marchent :
  confirmation, clé dérivée du libellé, case mémorisée ;
- le tri s'active au clavier ;
- les pages se chargent sous une CSP stricte pour les scripts, sans
  violation.
"""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, Route, expect

pytestmark = pytest.mark.e2e

FICHE = "/item/HK-001?fonds=HK"
COLLECTION = "/collection/HK?fonds=HK"
COLLECTION_LIBRE = "/collection/FA-OEUVRES?fonds=FA"
CHAMPS = "/collection/HK/champs?fonds=HK"
VISIONNEUSE = "/item/HK-001/visionneuse?fonds=HK"

#: CSP stricte pour les scripts : aucun script en ligne, aucun gestionnaire
#: `on…=`, pas d'eval (WebAssembly permis : PDF.js décode JPEG 2000 avec).
#: Les styles en ligne restent permis jusqu'à REF-5 (CSS simple).
CSP = (
    "default-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' https:; "
    "worker-src 'self' blob:; "
    "font-src 'self' data:; "
    "object-src 'none'; base-uri 'self'; form-action 'self'"
)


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


def _poser_csp(route: Route) -> None:
    if route.request.resource_type != "document":
        route.continue_()
        return
    reponse = route.fetch()
    route.fulfill(
        response=reponse,
        headers={**reponse.headers, "content-security-policy": CSP},
    )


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
    page.route("**/*", _poser_csp)
    reponse = page.goto(serveur + chemin)
    assert reponse is not None and reponse.status == 200
    assert "content-security-policy" in reponse.headers
    page.wait_for_load_state("networkidle")
    assert violations == []
    assert erreurs_js == []
