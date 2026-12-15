"""Sonde ORG-1 : rattacher et détacher une donnée **publiée** à des collections.

CONCLUSIONS (validées live apitest 2026-12-15, clé publique apitest) :
  1. `POST /datas/{id}/collections` rattache une donnée publiée à plusieurs
     collections d'un coup → 201 « Data added in the collections » ; statut
     et version inchangés (pas de `.v2`).
  2. PAS IDEMPOTENT, TOUT OU RIEN : une collection déjà rattachée dans le lot
     → 500 « Data … is already in collection … » et rien n'est fait, même
     pour les autres collections du lot.
  3. `DELETE /datas/{id}/collections` détache seulement les DOI donnés → 200 ;
     même règle : une collection du lot qui ne contient pas la donnée → 500
     « Data … not found in collection … ».
  4. Collection inexistante → 404 « Following collections not found » (avec
     la liste).
  5. `DELETE /collections/{id}` d'une collection qui contient une donnée
     publiée → 204 : la collection disparaît, la donnée est détachée sans
     bruit.
  6. `GET /collections/{id}/datas` voit le rattachement aussitôt.
  Conséquence : relire `collectionsIds` et n'envoyer que la différence
  (`nakala_depot.rattacher_item`).

Question (structure-projet.md § 4, « à vérifier sur apitest avant de coder ») :
les 178 numéros de Por Favor sont publiés ; la synchronisation de
l'organisation devra les rattacher aux collections de l'arbre et, sur
demande, les détacher. Nakala le permet-il sur une donnée publiée ?

Vérifie, sur une donnée publiée du compte de test (la première que liste
`POST /users/datas/owned`) :
  1. `POST /datas/{id}/collections` (corps : liste de DOI) vers deux
     collections privées neuves : code, message, `collectionsIds` relu ;
  2. idempotence : re-rattacher à une collection déjà rattachée ; un lot
     mêlant une collection déjà rattachée et une nouvelle ;
  3. `DELETE /datas/{id}/collections` (corps : un DOI) : sélectif ou
     tout ? (pour les relations, DELETE purge tout) ; un lot mêlant une
     collection rattachée et une qui ne l'est pas ;
  4. la donnée reste publiée, sans nouvelle version ;
  5. rattacher à une collection inexistante ;
  6. une collection qui contient une donnée publiée se supprime-t-elle ?
  7. `GET /collections/{id}/datas` voit-il le rattachement ?

Se restaure : les collections créées sont détachées puis supprimées ; les
rattachements d'origine de la donnée ne sont pas touchés (on ne détache
que les collections de la sonde).

Lancer :
    uv run python -X utf8 scripts/explorer_rattachement_collections_nakala.py
"""

from __future__ import annotations

import json
import os

import httpx

CLE = os.environ.get("NAKALA_API_KEY", "01234567-89ab-cdef-0123-456789abcdef")
HOTE = os.environ.get("NAKALA_HOST", "https://apitest.nakala.fr").rstrip("/")
if "apitest" not in HOTE:
    raise SystemExit("Sonde réservée à apitest.nakala.fr.")

# Donnée publiée du compte de test : la première trouvée (apitest est remis
# à zéro de temps en temps, un identifiant figé finit par disparaître).
DONNEE = ""
INEXISTANTE = "10.34847/nkl.zzzzzzzz"


def _section(titre: str) -> None:
    print(f"\n{'=' * 70}\n  {titre}\n{'=' * 70}")


def _court(r: httpx.Response) -> str:
    return f"{r.status_code} {r.text[:300]}"


def _etat(c: httpx.Client) -> dict:
    d = c.get(f"/datas/{DONNEE}").json()
    return {
        "status": d.get("status"),
        "version": d.get("version"),
        "collectionsIds": sorted(d.get("collectionsIds") or []),
    }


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


def main() -> None:
    entetes = {"X-API-KEY": CLE, "Accept": "application/json"}
    crees: list[str] = []
    global DONNEE
    with httpx.Client(base_url=HOTE, headers=entetes, timeout=60) as c:
        r = c.post(
            "/users/datas/owned", json={"page": 1, "limit": 1, "status": ["published"]}
        )
        r.raise_for_status()
        DONNEE = r.json()["data"][0]["identifier"]
        _section(f"État initial de la donnée {DONNEE}")
        initial = _etat(c)
        print(json.dumps(initial, ensure_ascii=False))
        try:
            a = _creer_collection(c, "Sonde ORG-1 A")
            b = _creer_collection(c, "Sonde ORG-1 B")
            cc = _creer_collection(c, "Sonde ORG-1 C")
            crees += [a, b, cc]

            _section("1. Rattacher la donnée publiée à A et B d'un coup")
            r = c.post(f"/datas/{DONNEE}/collections", json=[a, b])
            print(_court(r))
            print(json.dumps(_etat(c), ensure_ascii=False))

            _section("2. Re-rattacher à A (déjà rattachée)")
            print(_court(c.post(f"/datas/{DONNEE}/collections", json=[a])))

            _section("2b. Lot mêlé : A (déjà rattachée) + C (nouvelle)")
            print(_court(c.post(f"/datas/{DONNEE}/collections", json=[a, cc])))
            print("C rattachée malgré A :", cc in _etat(c)["collectionsIds"])

            _section("7. GET /collections/{A}/datas")
            r = c.get(f"/collections/{a}/datas")
            print(
                r.status_code, [d.get("identifier") for d in r.json().get("data", [])]
            )

            _section("3. Détacher de A seulement")
            r = c.request("DELETE", f"/datas/{DONNEE}/collections", json=[a])
            print(_court(r))
            apres = _etat(c)
            print(json.dumps(apres, ensure_ascii=False))
            print("B toujours rattachée :", b in apres["collectionsIds"])
            print(
                "rattachements d'origine intacts :",
                set(initial["collectionsIds"]) <= set(apres["collectionsIds"]),
            )

            _section("3b. Détacher un lot mêlé : A (déjà détachée) + C")
            etat_c = cc in _etat(c)["collectionsIds"]
            r = c.request("DELETE", f"/datas/{DONNEE}/collections", json=[a, cc])
            print(_court(r))
            print(
                "C rattachée avant", etat_c, "→ après", cc in _etat(c)["collectionsIds"]
            )

            _section("4. Statut et version inchangés")
            print("status", initial["status"], "→", apres["status"])
            print("version", initial["version"], "→", apres["version"])

            _section("5. Rattacher à une collection inexistante")
            print(_court(c.post(f"/datas/{DONNEE}/collections", json=[INEXISTANTE])))

            _section("6. Supprimer B alors qu'elle contient la donnée publiée")
            r = c.delete(f"/collections/{b}")
            print(_court(r))
            if r.status_code < 300:
                crees.remove(b)
            print(json.dumps(_etat(c), ensure_ascii=False))
        finally:
            _section("Restauration")
            for col in crees:
                d = c.request("DELETE", f"/datas/{DONNEE}/collections", json=[col])
                s = c.delete(f"/collections/{col}")
                print(col, "détacher", d.status_code, "supprimer", s.status_code)
            final = _etat(c)
            print(json.dumps(final, ensure_ascii=False))
            print("revenu à l'état initial :", final == initial)


if __name__ == "__main__":
    main()
