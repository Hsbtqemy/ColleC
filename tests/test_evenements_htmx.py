"""Garde-fou : un seul module nomme les événements HTMX (REF-3).

Refondation § 5, règle 7 : changer de version de htmx ne doit toucher
que `static/js/evenements_htmx.js`. La migration 1.9 → 4 l'a montré : un
nom d'événement ou une lecture de `event.detail` dispersés dans les îlots
cassent sans erreur visible (panneau Colonnes).
"""

from __future__ import annotations

import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "src" / "archives_tool" / "web"
MODULE = WEB / "static" / "js" / "evenements_htmx.js"

# Nom d'événement htmx, lecture de `detail.ctx`, ou appel direct à l'API
# d'événements de htmx.
_INTERDIT = re.compile(r"htmx:[a-z]|\.detail\.ctx|htmx\.(on|off|trigger|onLoad)\(")


def _sources() -> list[Path]:
    js = [
        p
        for p in (WEB / "static" / "js").rglob("*.js")
        if "vendor" not in p.parts and p != MODULE
    ]
    return js + list((WEB / "templates").rglob("*.html"))


def test_aucun_evenement_htmx_hors_du_module() -> None:
    fautifs = [
        f"{p.relative_to(WEB)}:{n}: {ligne.strip()}"
        for p in _sources()
        for n, ligne in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
        if _INTERDIT.search(ligne)
    ]
    assert fautifs == [], "\n".join(fautifs)


def test_le_module_est_charge_juste_apres_htmx() -> None:
    base = (WEB / "templates" / "base.html").read_text(encoding="utf-8")
    i_htmx = base.index("js/vendor/htmx/htmx.min.js")
    i_module = base.index("js/evenements_htmx.js")
    autres = [m.start() for m in re.finditer(r"<script src=", base)]
    assert i_htmx < i_module
    # Aucun autre script entre htmx et le module.
    assert [a for a in autres if i_htmx < a < i_module][1:] == []
