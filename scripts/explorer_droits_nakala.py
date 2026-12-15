"""Sonde ORG-1 : quel drapeau de `GET /datas/{id}` dit qu'on peut modifier
une donnée ?

Question (structure-projet.md § 8, décision du 2026-12-15 : droits par
donnée) : `GET /datas/{id}`, lu avec une clé, porte `isOwner`, `isEditor`,
`isDepositor`, `isAdmin`, relatifs à cette clé. Lequel (ou quelle
combinaison) vaut « la clé peut modifier la donnée » ?

Référence : la portée `editable` de `POST /users/datas/{scope}` liste ce que
la clé peut modifier. La sonde lit, pour des données possédées, partagées
avec la clé et seulement lisibles, les quatre drapeaux et l'appartenance à
`editable`, puis `GET /datas/{id}/rights` sur une donnée possédée.

**Lecture seule** : aucune écriture, rien à restaurer.

CONCLUSIONS (live apitest 2026-12-15, clé publique du compte `tnakala`) :
  1. Les drapeaux sont cumulatifs : sur une donnée possédée, les quatre
     sont vrais (`GET …/rights` : ROLE_DEPOSITOR + ROLE_OWNER).
  2. Donnée d'un autre compte partagée en édition (`shared`) : seul
     `isEditor` est vrai, et la donnée est dans `editable`.
  3. Donnée publique d'un autre compte, sans droit : les quatre sont faux,
     et elle n'est pas dans `editable`.
  4. `readable` ne liste que les données qui portent un droit explicite
     pour la clé (possédées, partagées), pas toutes les données publiques.
  Règle retenue : la clé peut modifier une donnée ⇔ `isOwner` ou `isAdmin`
  ou `isEditor` (en pratique `isEditor` suffit, les droits étant
  cumulatifs ; `isDepositor` seul n'est pas retenu). Non observé faute de
  données : un partage en lecture seule (ROLE_READER), attendu à faux.

Lancer :
    uv run python -X utf8 scripts/explorer_droits_nakala.py
"""

from __future__ import annotations

import json
import os

import httpx

CLE = os.environ.get("NAKALA_API_KEY", "01234567-89ab-cdef-0123-456789abcdef")
HOTE = os.environ.get("NAKALA_HOST", "https://apitest.nakala.fr").rstrip("/")
if "apitest" not in HOTE:
    raise SystemExit("Sonde réservée à apitest.nakala.fr.")

DRAPEAUX = ("isOwner", "isAdmin", "isEditor", "isDepositor")
ECHANTILLON = 4


def _section(titre: str) -> None:
    print(f"\n{'=' * 70}\n  {titre}\n{'=' * 70}")


def _identifiants(
    c: httpx.Client, scope: str, *, pages: int = 1
) -> tuple[list[str], int]:
    """Identifiants d'une portée (premières pages) et total annoncé."""
    ids: list[str] = []
    total = 0
    for page in range(1, pages + 1):
        r = c.post(f"/users/datas/{scope}", json={"page": page, "limit": 100})
        if r.status_code != 200:
            print(f"  {scope} page {page} → {r.status_code} {r.text[:200]}")
            break
        corps = r.json()
        total = corps.get("total") or total
        donnees = corps.get("data") or []
        ids += [d["identifier"] for d in donnees if d.get("identifier")]
        if len(donnees) < 100:
            break
    return ids, total


def _drapeaux(c: httpx.Client, ident: str) -> dict:
    d = c.get(f"/datas/{ident}").json()
    proprio = (d.get("owner") or {}).get("username")
    deposant = (d.get("depositor") or {}).get("username")
    return {
        **{k: d.get(k) for k in DRAPEAUX},
        "status": d.get("status"),
        "owner": proprio,
        "depositor": deposant,
    }


def _donnees_d_autres_deposants(
    c: httpx.Client, moi: str | None, connus: set[str]
) -> list[str]:
    trouves: list[str] = []
    for q in ("*", "test", "image"):
        for page in (1, 2, 3):
            r = c.get("/search", params={"q": q, "page": page, "limit": 25})
            if r.status_code != 200:
                break
            for d in r.json().get("datas") or []:
                ident = d.get("identifier")
                comptes = {x.get("username") for x in d.get("rights") or []}
                if not ident or ident in connus or ident in trouves or moi in comptes:
                    continue
                if c.get(f"/datas/{ident}").status_code == 200:
                    trouves.append(ident)
                if len(trouves) >= ECHANTILLON:
                    return trouves
    return trouves


def main() -> None:
    with httpx.Client(
        base_url=HOTE,
        headers={"X-API-KEY": CLE, "Accept": "application/json"},
        timeout=60,
    ) as c:
        _section("Compte")
        moi = c.get("/users/me").json()
        print(
            json.dumps(
                {k: moi.get(k) for k in ("username", "roles")}, ensure_ascii=False
            )
        )

        _section("Portées")
        portees: dict[str, list[str]] = {}
        for scope in ("owned", "deposited", "shared", "editable", "readable"):
            ids, total = _identifiants(c, scope, pages=10 if scope == "editable" else 1)
            portees[scope] = ids
            print(f"  {scope:<10} total annoncé {total:>5}, lus {len(ids)}")
        editable = set(portees["editable"])

        # Données publiques d'autres déposants, trouvées par la recherche :
        # `readable` ne liste que ce qui porte un droit explicite pour la clé,
        # et la recherche renvoie aussi des collections (404 sur /datas).
        connus = set(portees["owned"]) | set(portees["shared"]) | editable
        etrangers = _donnees_d_autres_deposants(c, moi.get("username"), connus)

        groupes = {
            "possédées": portees["owned"][:ECHANTILLON],
            "partagées (non possédées)": [
                i for i in portees["shared"] if i not in set(portees["owned"])
            ][:ECHANTILLON],
            "publiques d'autres déposants": etrangers,
        }
        for nom, ids in groupes.items():
            _section(f"Drapeaux — données {nom}")
            if not ids:
                print("  (aucune)")
            for ident in ids:
                d = _drapeaux(c, ident)
                print(
                    f"  {ident}  editable={ident in editable}  {json.dumps(d, ensure_ascii=False)}"
                )

        if portees["owned"]:
            ident = portees["owned"][0]
            _section(f"GET /datas/{ident}/rights")
            r = c.get(f"/datas/{ident}/rights")
            print(f"  {r.status_code} {r.text[:800]}")


if __name__ == "__main__":
    main()
