"""Cliquet des styles en ligne (REF-5).

Les attributs `style=` des gabarits se convertissent, page par page, en
classes de `static/css/collec.css` (cadrage : docs/developpeurs/
composants-ui.md § Feuille de style). Ce test refuse que leur nombre
remonte. Un lot de conversion qui en retire abaisse `PLAFOND` d'autant,
dans le même commit.

Seule exception admise à terme : une valeur calculée (largeur d'une barre,
position), qui ne peut pas vivre dans la feuille.
"""

from __future__ import annotations

import re
from pathlib import Path

RACINE_GABARITS = (
    Path(__file__).resolve().parent.parent
    / "src"
    / "archives_tool"
    / "web"
    / "templates"
)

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
