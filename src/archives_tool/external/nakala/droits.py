"""Droits de la clé Nakala sur une donnée (ORG-1).

Sonde apitest du 2026-12-15 (`scripts/explorer_droits_nakala.py`) :
`GET /datas/{id}`, lu avec une clé, porte `isOwner`, `isAdmin`, `isEditor`,
`isDepositor`, relatifs à cette clé et cumulatifs (propriétaire : les quatre ;
éditeur par partage : `isEditor` seul ; donnée d'un autre, sans droit :
aucun). La portée `editable` de `POST /users/datas/{scope}` liste les
données que la clé peut modifier. Le listing d'une collection ne porte pas
ces drapeaux : un rapatriement de collection lit donc `editable` une fois.
"""

from __future__ import annotations

from typing import Any

from archives_tool.external.nakala.client import (
    ClientLectureNakala,
    normaliser_identifiant_nakala,
)

#: Drapeaux qui donnent le droit de modifier (`isDepositor` seul ne suffit
#: pas : le déposant n'est pas forcément resté propriétaire).
DRAPEAUX_MODIFIER = ("isOwner", "isAdmin", "isEditor")

TAILLE_PAGE = 100
PAGES_MAX = 1000  # borne anti-boucle : 100 000 données


def modifiable_depuis_donnee(brut: dict[str, Any]) -> bool | None:
    """Droit de modifier lu dans une donnée de `GET /datas/{id}` ou une
    collection de `GET /collections/{id}` (mêmes drapeaux, vérifié le
    2026-12-16) ; None si la projection ne les porte pas (listing de
    collection)."""
    if not any(cle in brut for cle in DRAPEAUX_MODIFIER):
        return None
    return any(bool(brut.get(cle)) for cle in DRAPEAUX_MODIFIER)


def dois_modifiables(client: ClientLectureNakala) -> set[str]:
    """Les données que la clé du client peut modifier (portée `editable`).
    Sans clé : aucune."""
    if not getattr(client, "api_key", None):
        return set()
    dois: set[str] = set()
    for page in range(1, PAGES_MAX + 1):
        corps = client.lister_depots("editable", page=page, taille=TAILLE_PAGE)
        donnees = corps.get("data") or []
        dois |= {
            normaliser_identifiant_nakala(d["identifier"])
            for d in donnees
            if d.get("identifier")
        }
        derniere = corps.get("lastPage")
        if len(donnees) < TAILLE_PAGE or (derniere and page >= int(derniere)):
            break
    return dois
