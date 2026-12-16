"""Sonde ORG-1 : rattacher la donnée d'un AUTRE déposant à une collection à soi.

Question : une donnée publique d'un autre compte, sur laquelle la clé n'a
aucun droit (`isOwner`/`isAdmin`/`isEditor`/`isDepositor` faux), peut-elle
être rangée dans une collection de la clé ? Par quelle route :
  - `POST /datas/{id}/collections` (écrit sur la donnée, route de ColleC) ;
  - `POST /collections/{id}/datas` (écrit sur la collection) ?
Et peut-on l'en retirer (`DELETE` symétriques) ? La donnée change-t-elle
(version, `modDate`, `collectionsIds`) ?

Déroulé : une donnée tierce publiée trouvée par `/search` ; deux
collections privées neuves A et B ; route « donnée » vers A, route
« collection » vers B ; relecture ; retrait ; suppression de A et B.

Se restaure : A et B sont supprimées à la fin quoi qu'il arrive (supprimer
une collection détache ses données sans les toucher, sonde du 2026-12-15).

CONCLUSIONS (live apitest 2026-12-16, compte `tnakala`, donnée tierce
publiée `nkl.6f20p10q`, quatre drapeaux faux) :
  1. `POST /datas/{id}/collections` → 201 « Data added in the collections » :
     la donnée tierce entre dans la collection de la clé.
  2. `DELETE /datas/{id}/collections` → 200 : elle en ressort.
  3. `POST /collections/{id}/datas` → 201, `DELETE` symétrique → 200 : même
     résultat par la route « collection ».
  4. La donnée ne change pas : statut, version et `modDate` identiques ; seul
     `collectionsIds` suit le rattachement. Les drapeaux restent faux.
  Règle : ranger une donnée dans une collection dépend des droits sur la
  COLLECTION, pas sur la donnée. Non sondé : rattacher à la collection d'un
  autre compte (attendu refusé).

Lancer :
    uv run python -X utf8 scripts/explorer_rattachement_tiers_nakala.py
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


def _section(titre: str) -> None:
    print(f"\n{'=' * 70}\n  {titre}\n{'=' * 70}")


def _court(r: httpx.Response) -> str:
    return f"{r.status_code} {r.text[:300]}"


def _etat(c: httpx.Client, ident: str) -> dict:
    d = c.get(f"/datas/{ident}").json()
    return {
        "status": d.get("status"),
        "version": d.get("version"),
        "modDate": d.get("modDate"),
        "collectionsIds": sorted(d.get("collectionsIds") or []),
        **{k: d.get(k) for k in DRAPEAUX},
    }


def _contenu(c: httpx.Client, collection: str) -> list[str]:
    r = c.get(f"/collections/{collection}/datas", params={"page": 1, "limit": 25})
    if r.status_code != 200:
        return [f"lecture impossible : {_court(r)}"]
    return [d.get("identifier") for d in r.json().get("data") or []]


def _donnee_tierce(c: httpx.Client, moi: str) -> str:
    """Une donnée publiée d'un autre compte, sans aucun droit pour la clé."""
    for q in ("*", "test", "image"):
        for page in (1, 2, 3):
            r = c.get("/search", params={"q": q, "page": page, "limit": 25})
            if r.status_code != 200:
                break
            for d in r.json().get("datas") or []:
                ident = d.get("identifier")
                comptes = {x.get("username") for x in d.get("rights") or []}
                if not ident or moi in comptes:
                    continue
                lu = c.get(f"/datas/{ident}")
                if lu.status_code != 200:
                    continue  # une collection, pas une donnée
                brut = lu.json()
                if brut.get("status") == "published" and not any(
                    brut.get(k) for k in DRAPEAUX
                ):
                    return ident
    raise SystemExit("Aucune donnée tierce publiée trouvée.")


def _creer_collection(c: httpx.Client, titre: str) -> str:
    r = c.post(
        "/collections",
        json={
            "status": "private",
            "metas": [
                {
                    "propertyUri": "http://nakala.fr/terms#title",
                    "value": titre,
                    "lang": "fr",
                    "typeUri": "http://www.w3.org/2001/XMLSchema#string",
                }
            ],
        },
    )
    print("POST /collections :", _court(r))
    r.raise_for_status()
    return r.json()["payload"]["id"]


def _essayer(c: httpx.Client, tiers: str, collection: str, route: str) -> None:
    if route == "donnee":
        chemin, corps = f"/datas/{tiers}/collections", [collection]
    else:
        chemin, corps = f"/collections/{collection}/datas", [tiers]
    _section(f"Rattacher par POST {chemin}")
    r = c.post(chemin, json=corps)
    print("  →", _court(r))
    print("  donnée :", json.dumps(_etat(c, tiers), ensure_ascii=False))
    print("  contenu de la collection :", _contenu(c, collection))
    if r.status_code >= 300:
        return
    _section(f"Retirer par DELETE {chemin}")
    r = c.request("DELETE", chemin, json=corps)
    print("  →", _court(r))
    print("  donnée :", json.dumps(_etat(c, tiers), ensure_ascii=False))
    print("  contenu de la collection :", _contenu(c, collection))


def main() -> None:
    entetes = {"X-API-KEY": CLE, "Accept": "application/json"}
    crees: list[str] = []
    with httpx.Client(base_url=HOTE, headers=entetes, timeout=60) as c:
        moi = c.get("/users/me").json().get("username")
        tiers = _donnee_tierce(c, moi)
        _section(f"Compte {moi} — donnée tierce {tiers}")
        initial = _etat(c, tiers)
        print(json.dumps(initial, ensure_ascii=False))
        try:
            a = _creer_collection(c, "Sonde ORG-1 tiers A")
            crees.append(a)
            _essayer(c, tiers, a, "donnee")
            b = _creer_collection(c, "Sonde ORG-1 tiers B")
            crees.append(b)
            _essayer(c, tiers, b, "collection")
        finally:
            _section("Restauration")
            for col in crees:
                print(
                    f"  DELETE /collections/{col} :",
                    _court(c.delete(f"/collections/{col}")),
                )
            final = _etat(c, tiers)
            print("  donnée finale :", json.dumps(final, ensure_ascii=False))
            print(
                "  collectionsIds d'origine retrouvés :",
                final["collectionsIds"] == initial["collectionsIds"],
            )


if __name__ == "__main__":
    main()
