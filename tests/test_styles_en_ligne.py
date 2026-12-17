"""Styles en ligne (REF-5) : aucun, pour tenir sous CSP stricte.

Les attributs `style=` des gabarits ont été convertis, page par page, en
classes de `static/css/collec.css` (cadrage : docs/developpeurs/
composants-ui.md § Feuille de style). Il n'en reste aucun : une valeur
calculée (largeur d'une barre) est l'attribut `width` ou `height` d'un
`<svg>`, attribut de présentation que `style-src` ne bloque pas ; la
couleur d'une étiquette, prise dans une palette fermée, est une règle de
la feuille choisie par `data-couleur`.

Le HTML produit en Python (`api/`) est tenu de même : ni `style=`, ni
`<style>`, ni lien `javascript:`.

Les scripts de `static/js/` (hors vendor) sont tenus de même : une
écriture `.style.` ne pose qu'une valeur calculée (taille d'une page PDF),
jamais une couleur, une marge ni un `display` ; `cssText` et l'attribut
`style` sont refusés.
"""

from __future__ import annotations

import re
from pathlib import Path

RACINE_WEB = Path(__file__).resolve().parent.parent / "src" / "archives_tool" / "web"
RACINE_GABARITS = RACINE_WEB / "templates"
RACINE_SCRIPTS = RACINE_WEB / "static" / "js"
RACINE_API = RACINE_WEB.parent / "api"
FEUILLE = RACINE_WEB / "static" / "css" / "collec.css"

# 1 488 au relevé du 2026-12-14 (hors commentaires Jinja) ; lot 2 (page de
# lecture d'un item) : 1 377 ; lot 3, fonds et synthèses : 1 218 ; collection,
# tableau des items, filtres et colonnes : 1 107 ; recherche et accueil : 1 037 ;
# lot 4, fiche item : 921 ; visionneuse de catalogage : 894 ; formulaires
# d'édition : 759 ; lot 5, référentiels, journal et contrôles : 531 ; Nakala :
# 299 ; assistant d'import : 126 ; ShareDocs et enrichissement : 8 ; barres
# en SVG et étiquettes par data-couleur (CSP stricte) : 0.
PLAFOND = 0

_COMMENTAIRE_JINJA = re.compile(r"\{#.*?#\}", re.S)
_ATTRIBUT_STYLE = re.compile(r"\bstyle=")


def _compter() -> dict[str, int]:
    comptes = {}
    for chemin in sorted(RACINE_GABARITS.rglob("*.html")):
        texte = _COMMENTAIRE_JINJA.sub("", chemin.read_text(encoding="utf-8"))
        n = len(_ATTRIBUT_STYLE.findall(texte))
        if n:
            comptes[chemin.relative_to(RACINE_GABARITS).as_posix()] = n
    return comptes


def test_les_styles_en_ligne_ne_remontent_pas() -> None:
    comptes = _compter()
    total = sum(comptes.values())
    plus_charges = sorted(comptes.items(), key=lambda kv: -kv[1])[:5]
    assert total <= PLAFOND, (
        f"{total} attributs style= dans les gabarits, plafond {PLAFOND} : "
        f"passer par une classe de collec.css. Les plus chargés : {plus_charges}"
    )


# Écritures `.style.` des scripts : 20 au relevé du 2026-12-15 ; toutes
# calculées après conversion (visionneuse_pdf.js : tailles des pages, hauteur
# estimée, échelle de la couche texte). 12 depuis le 2026-12-17 : la bulle
# « Commenter ce passage » (commentaires.js, TRA-1 lot 4 bis) se place au-dessus
# de la sélection (haut, gauche), deux valeurs calculées.
PLAFOND_SCRIPTS = 12

_ECRITURE_STYLE = re.compile(r"\.style\.")
_STYLE_EN_BLOC = re.compile(r"\.style\.cssText|setAttribute\(\s*[\"']style[\"']")


def _scripts() -> list[Path]:
    return [
        p
        for p in sorted(RACINE_SCRIPTS.rglob("*.js"))
        if "vendor" not in p.relative_to(RACINE_SCRIPTS).parts
    ]


def test_les_scripts_n_ecrivent_que_des_styles_calcules() -> None:
    comptes = {}
    en_bloc = []
    for chemin in _scripts():
        texte = chemin.read_text(encoding="utf-8")
        nom = chemin.relative_to(RACINE_SCRIPTS).as_posix()
        if n := len(_ECRITURE_STYLE.findall(texte)):
            comptes[nom] = n
        if _STYLE_EN_BLOC.search(texte):
            en_bloc.append(nom)
    assert not en_bloc, f"cssText ou attribut style écrit par : {en_bloc}"
    total = sum(comptes.values())
    assert total <= PLAFOND_SCRIPTS, (
        f"{total} écritures .style. dans les scripts, plafond {PLAFOND_SCRIPTS} : "
        f"poser une classe ou un attribut data-*. Par fichier : {comptes}"
    )


_EN_LIGNE_PYTHON = re.compile(r"""\bstyle=["']|<style\b|href=["']javascript:""")


def test_le_html_produit_en_python_n_a_rien_en_ligne() -> None:
    fautifs = [
        f"{p.name}:{n}"
        for p in sorted(RACINE_API.rglob("*.py"))
        for n, ligne in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if not ligne.lstrip().startswith("#") and _EN_LIGNE_PYTHON.search(ligne)
    ]
    assert not fautifs, (
        f"style ou script en ligne dans du HTML produit en Python : {fautifs}"
    )


def test_chaque_couleur_d_etiquette_a_sa_regle() -> None:
    from archives_tool.api.services.etiquettes import PALETTE_ETIQUETTES

    feuille = FEUILLE.read_text(encoding="utf-8")
    manquantes = [
        hex_
        for _, hex_ in PALETTE_ETIQUETTES
        if f'[data-couleur="{hex_.lower()}" i]' not in feuille
    ]
    assert not manquantes, f"couleurs sans règle dans collec.css : {manquantes}"
