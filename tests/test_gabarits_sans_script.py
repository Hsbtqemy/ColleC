"""Garde-fou : les gabarits ne portent aucun code JavaScript (REF-3).

Refondation § 5, règle 5 : prêt pour une CSP stricte (`script-src 'self'`),
donc aucun `<script>` en ligne, aucun gestionnaire `on…=`, pas de `hx-on`
ni de `js:`, ni d'URL `javascript:`. Le comportement vit dans `static/js/`, déclaré par des
attributs `data-…` (voir `formulaires.js`).

Seule exception : un bloc de données `<script type="application/json">`,
que le navigateur n'exécute pas et qu'une CSP ne bloque pas.
"""

from __future__ import annotations

import re
from pathlib import Path

GABARITS = Path(__file__).resolve().parents[1] / "src/archives_tool/web/templates"

#: Commentaires Jinja, retirés avant l'analyse (ils citent parfois `<script>`).
_COMMENTAIRE = re.compile(r"\{#.*?#\}", re.S)
_SCRIPT = re.compile(r"<script\b([^>]*)>", re.I)
_GESTIONNAIRE = re.compile(r"\son[a-z]+\s*=", re.I)
_HX_ON = re.compile(r"\shx-on[:\w-]*\s*=|=\s*[\"']js:", re.I)
#: Une URL `javascript:` (href, action…) est du code en ligne pour la CSP.
_URL_JS = re.compile(r"=\s*[\"']\s*javascript:", re.I)


def _gabarits() -> list[tuple[str, str]]:
    return [
        (
            str(p.relative_to(GABARITS)),
            _COMMENTAIRE.sub("", p.read_text(encoding="utf-8")),
        )
        for p in sorted(GABARITS.rglob("*.html"))
    ]


def test_il_y_a_des_gabarits() -> None:
    assert len(_gabarits()) > 50


def test_aucun_script_en_ligne() -> None:
    fautifs = []
    for nom, texte in _gabarits():
        for m in _SCRIPT.finditer(texte):
            attributs = m.group(1)
            if "src=" in attributs or "application/json" in attributs:
                continue
            fautifs.append(f"{nom}:{texte[: m.start()].count(chr(10)) + 1}")
    assert not fautifs, f"<script> en ligne : {fautifs}"


def test_aucun_gestionnaire_en_ligne() -> None:
    fautifs = []
    for nom, texte in _gabarits():
        for motif in (_GESTIONNAIRE, _HX_ON, _URL_JS):
            for m in motif.finditer(texte):
                fautifs.append(f"{nom}:{texte[: m.start()].count(chr(10)) + 1}")
    assert not fautifs, f"gestionnaire en ligne : {fautifs}"
