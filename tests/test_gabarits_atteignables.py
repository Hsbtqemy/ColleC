"""Aucun gabarit mort (REF-4, élagage).

Un gabarit est atteignable si le code Python le nomme (chaîne littérale,
hors commentaires et docstrings), ou si un gabarit atteignable l'inclut,
l'étend ou l'importe. Un gabarit que rien n'atteint est du code mort : il
se retire, ou se rebranche.

Les routes rendent leurs gabarits par nom littéral ; un nom calculé
(f-string) ne serait pas vu ici et ferait échouer ce test : nommer le
gabarit en entier.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

RACINE_SRC = Path(__file__).resolve().parent.parent / "src" / "archives_tool"
RACINE_GABARITS = RACINE_SRC / "web" / "templates"

_COMMENTAIRE_JINJA = re.compile(r"\{#.*?#\}", re.S)
_CHAINE_JINJA = re.compile(r"[\"']([\w./-]+\.html)[\"']")


def _gabarits() -> set[str]:
    return {
        p.relative_to(RACINE_GABARITS).as_posix()
        for p in RACINE_GABARITS.rglob("*.html")
    }


def _docstrings(arbre: ast.AST) -> set[int]:
    """Identifiants des nœuds qui sont des docstrings (à ignorer)."""
    ids: set[int] = set()
    for noeud in ast.walk(arbre):
        corps = getattr(noeud, "body", None)
        if isinstance(corps, list) and corps:
            premier = corps[0]
            if isinstance(premier, ast.Expr) and isinstance(
                premier.value, ast.Constant
            ):
                ids.add(id(premier.value))
    return ids


def _nommes_par_python(noms: set[str]) -> set[str]:
    trouves: set[str] = set()
    for fichier in RACINE_SRC.rglob("*.py"):
        arbre = ast.parse(fichier.read_text(encoding="utf-8"))
        ignores = _docstrings(arbre)
        for noeud in ast.walk(arbre):
            if (
                isinstance(noeud, ast.Constant)
                and isinstance(noeud.value, str)
                and noeud.value in noms
                and id(noeud) not in ignores
            ):
                trouves.add(noeud.value)
    return trouves


def _references(nom: str, noms: set[str]) -> set[str]:
    texte = (RACINE_GABARITS / nom).read_text(encoding="utf-8")
    texte = _COMMENTAIRE_JINJA.sub("", texte)
    return {m for m in _CHAINE_JINJA.findall(texte) if m in noms}


def test_tout_gabarit_est_atteignable() -> None:
    noms = _gabarits()
    vus: set[str] = set()
    pile = list(_nommes_par_python(noms))
    while pile:
        nom = pile.pop()
        if nom in vus:
            continue
        vus.add(nom)
        pile.extend(_references(nom, noms) - vus)
    assert sorted(noms - vus) == []


def test_le_test_voit_les_gabarits() -> None:
    """Garde-fou : si le dossier bouge, le test du dessus passerait à vide."""
    assert len(_gabarits()) > 50
