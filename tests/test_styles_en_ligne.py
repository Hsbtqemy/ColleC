"""Cliquet des styles en ligne (REF-5).

Les attributs `style=` des gabarits se convertissent, page par page, en
classes de `static/css/collec.css` (cadrage : docs/developpeurs/
composants-ui.md § Feuille de style). Ce test refuse que leur nombre
remonte. Un lot de conversion qui en retire abaisse `PLAFOND` d'autant,
dans le même commit.

Seule exception admise à terme : une valeur calculée (largeur d'une barre,
position), qui ne peut pas vivre dans la feuille.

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

# 1 488 au relevé du 2026-12-14 (hors commentaires Jinja) ; lot 2 (page de
# lecture d'un item) : 1 377 ; lot 3, fonds et synthèses : 1 218 ; collection,
# tableau des items, filtres et colonnes : 1 107 ; recherche et accueil : 1 037 ;
# lot 4, fiche item : 921 ; visionneuse de catalogage : 894 ; formulaires
# d'édition : 759 ; lot 5, référentiels, journal et contrôles : 531 ; Nakala :
# 299 ; assistant d'import : 126 ; ShareDocs et enrichissement : 8.
PLAFOND = 8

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
# estimée, échelle de la couche texte).
PLAFOND_SCRIPTS = 10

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
