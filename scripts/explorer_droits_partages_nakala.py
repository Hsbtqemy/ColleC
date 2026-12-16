"""Sonde ORG-1 : ce que permettent les partages Nakala (deux comptes apitest).

Questions laissées ouvertes par `explorer_droits_nakala.py` (2026-12-15) :
  1. Donnée partagée en LECTURE (ROLE_READER) : drapeaux ? dans `editable` ?
     modification refusée ?
  2. Donnée partagée en ÉDITION (ROLE_EDITOR) : l'éditeur peut-il modifier
     les métadonnées ? PUBLIER ?
  3. Collection d'un autre compte : y ranger une donnée est-il refusé ? et une
     fois partagée en édition, permis ? Drapeaux de la collection partagée ?

Deux comptes de test apitest : le PROPRIÉTAIRE crée une donnée `pending` et
une collection privée, les partage avec l'INVITÉ, qui essaie. Les clés se
passent par l'environnement (jamais dans un fichier) :
    NAKALA_CLE_PROPRIETAIRE   clé d'un compte de test (ex. unakala1)
    NAKALA_CLE_INVITE         clé d'un autre compte (défaut : tnakala, publique)

Écrit sur apitest seulement. Restauration : collection supprimée, donnée
supprimée si elle est restée `pending`. Si l'invité arrive à publier, la
donnée de test reste publiée sur apitest (une publication est définitive).

CONCLUSIONS (live apitest 2026-12-16, propriétaire unakala1, invité tnakala) :
  1. Avant tout partage, l'invité ne lit ni la donnée pending ni la
     collection privée (403).
  2. Partage en LECTURE : drapeaux tous faux, absente de `editable` ;
     modifier → 403 « @IsGranted("edit", data) ».
  3. Partage en ÉDITION : `isEditor` seul, présente dans `editable` ;
     l'invité ajoute et retire une métadonnée et un fichier (201/200/204)
     mais NE PUBLIE PAS : `PUT /datas/{id}` avec `status=published` (route
     de ColleC) comme `PUT …/status/published` → 403 « You are not allowed
     to change the data status ».
  4. Partage en ADMINISTRATION : `isAdmin` et `isEditor` ; l'invité publie
     (204).
  5. Collection d'un autre compte : y ranger une donnée → 403 « Access
     denied for the following collections » ; partagée en édition
     (`isEditor`, dans `editable` des collections) → 201, retrait 200.
  Règles : modifier ⇔ isOwner ou isAdmin ou isEditor ; publier ⇔ isOwner ou
  isAdmin ; ranger ⇔ droit de modifier la collection. Non observable : un
  `isDepositor` seul (le rôle ne se partage pas : rôles de partage d'une
  donnée = lecteur, éditeur, administrateur).
  Traces laissées : les données de test publiées à l'étape 4 restent sur
  apitest (nkl.111biasj, nkl.bdf64omm, compte unakala1).

Lancer :
    NAKALA_CLE_PROPRIETAIRE=… uv run python -X utf8 scripts/explorer_droits_partages_nakala.py
"""

from __future__ import annotations

import json
import os

import httpx

HOTE = os.environ.get("NAKALA_HOST", "https://apitest.nakala.fr").rstrip("/")
if "apitest" not in HOTE:
    raise SystemExit("Sonde réservée à apitest.nakala.fr.")
CLE_PROPRIETAIRE = os.environ.get("NAKALA_CLE_PROPRIETAIRE") or ""
CLE_INVITE = os.environ.get("NAKALA_CLE_INVITE", "01234567-89ab-cdef-0123-456789abcdef")
if not CLE_PROPRIETAIRE or CLE_PROPRIETAIRE == CLE_INVITE:
    raise SystemExit("NAKALA_CLE_PROPRIETAIRE : la clé d'un autre compte de test.")

NKL = "http://nakala.fr/terms#"
XSD = "http://www.w3.org/2001/XMLSchema#string"
DRAPEAUX = ("isOwner", "isAdmin", "isEditor", "isDepositor")


def _client(cle: str) -> httpx.Client:
    return httpx.Client(
        base_url=HOTE,
        headers={"X-API-KEY": cle, "Accept": "application/json"},
        timeout=60,
    )


def _section(titre: str) -> None:
    print(f"\n{'=' * 70}\n  {titre}\n{'=' * 70}")


def _court(r: httpx.Response) -> str:
    return f"{r.status_code} {r.text[:250]}"


def _drapeaux(c: httpx.Client, chemin: str) -> str:
    r = c.get(chemin)
    if r.status_code != 200:
        return _court(r)
    d = r.json()
    return json.dumps({k: d.get(k) for k in (*DRAPEAUX, "status")})


def _dans_editable(c: httpx.Client, quoi: str, ident: str) -> bool:
    page = 1
    while True:
        r = c.post(f"/users/{quoi}/editable", json={"page": page, "limit": 100})
        if r.status_code != 200:
            return False
        lot = r.json().get("data") or []
        if any(d.get("identifier") == ident for d in lot):
            return True
        if len(lot) < 100:
            return False
        page += 1


def _meta(propriete: str, valeur, type_uri: str | None = XSD) -> dict:
    m = {"propertyUri": NKL + propriete, "value": valeur}
    if type_uri:
        m["typeUri"] = type_uri
    return m


def _creer_donnee(c: httpx.Client) -> str:
    r = c.post(
        "/datas/uploads",
        files={"file": ("sonde.txt", b"Sonde ORG-1 droits partages\n")},
    )
    print("  upload :", _court(r))
    r.raise_for_status()
    fichier = r.json()
    corps = {
        "status": "pending",
        "files": [{"sha1": fichier["sha1"], "name": fichier["name"]}],
        "metas": [
            {**_meta("title", "Sonde ORG-1 droits partagés"), "lang": "fr"},
            _meta(
                "type",
                "http://purl.org/coar/resource_type/c_18cf",
                "http://www.w3.org/2001/XMLSchema#anyURI",
            ),
            _meta("creator", None, None),
            _meta("created", "2026-12-16"),
            _meta("license", "CC-BY-4.0"),
        ],
    }
    r = c.post("/datas", json=corps)
    print("  POST /datas :", _court(r))
    r.raise_for_status()
    return r.json()["payload"]["id"]


def _creer_collection(c: httpx.Client, titre: str) -> str:
    r = c.post(
        "/collections",
        json={"status": "private", "metas": [{**_meta("title", titre), "lang": "fr"}]},
    )
    print("  POST /collections :", _court(r))
    r.raise_for_status()
    return r.json()["payload"]["id"]


def _partager(c: httpx.Client, chemin: str, groupe: str, role: str) -> None:
    actuels = c.get(f"{chemin}/rights")
    print(f"  GET {chemin}/rights :", _court(actuels))
    for droit in actuels.json() if actuels.status_code == 200 else []:
        gid = (droit.get("group") or {}).get("id") or droit.get("id")
        if gid == groupe:
            r = c.request(
                "DELETE",
                f"{chemin}/rights",
                json={"id": groupe, "role": droit.get("role")},
            )
            print(f"  DELETE {chemin}/rights ({droit.get('role')}) :", _court(r))
    r = c.post(f"{chemin}/rights", json=[{"id": groupe, "role": role}])
    print(f"  POST {chemin}/rights {role} :", _court(r))


def _essayer_modifier(c: httpx.Client, donnee: str) -> None:
    """Métadonnée (dcterms:description) puis fichier : ajout puis retrait."""
    desc = {
        "propertyUri": "http://purl.org/dc/terms/description",
        "value": "ajout par l'invité",
        "lang": "fr",
        "typeUri": XSD,
    }
    r = c.post(f"/datas/{donnee}/metadatas", json=desc)
    print("  invité POST …/metadatas (dcterms:description) :", _court(r))
    if r.status_code < 300:
        r = c.request(
            "DELETE",
            f"/datas/{donnee}/metadatas",
            json={"propertyUri": "http://purl.org/dc/terms/description"},
        )
        print("  invité DELETE …/metadatas :", _court(r))
    up = c.post(
        "/datas/uploads", files={"file": ("invite.txt", b"fichier de l'invite\n")}
    )
    if up.status_code >= 300:
        print("  invité upload :", _court(up))
        return
    f = up.json()
    r = c.post(f"/datas/{donnee}/files", json={"sha1": f["sha1"], "name": f["name"]})
    print("  invité POST …/files :", _court(r))
    if r.status_code < 300:
        r = c.delete(f"/datas/{donnee}/files/{f['sha1']}")
        print("  invité DELETE …/files :", _court(r))


def _publier(c: httpx.Client, donnee: str) -> bool:
    """Route de ColleC (`PUT /datas/{id}`, metas + status) puis, si refusée,
    la route dédiée `PUT /datas/{id}/status/published`."""
    metas = c.get(f"/datas/{donnee}").json()["metas"]
    r = c.put(f"/datas/{donnee}", json={"metas": metas, "status": "published"})
    print(
        "  invité PUT /datas (metas + status=published, route de ColleC) :", _court(r)
    )
    if r.status_code < 300:
        return True
    r = c.put(f"/datas/{donnee}/status/published")
    print("  invité PUT …/status/published :", _court(r))
    return r.status_code < 300


def main() -> None:
    proprio, invite = _client(CLE_PROPRIETAIRE), _client(CLE_INVITE)
    moi_p, moi_i = proprio.get("/users/me").json(), invite.get("/users/me").json()
    groupe_invite = moi_i["userGroupId"]
    print(f"Propriétaire {moi_p['username']} ; invité {moi_i['username']}")
    donnee = collection = None
    publiee = False
    try:
        _section("Le propriétaire crée une donnée pending et une collection privée")
        donnee = _creer_donnee(proprio)
        collection = _creer_collection(proprio, "Sonde ORG-1 collection d'un autre")
        print("  invité GET donnée :", _drapeaux(invite, f"/datas/{donnee}"))
        print(
            "  invité GET collection :", _drapeaux(invite, f"/collections/{collection}")
        )

        _section("1. Donnée partagée en LECTURE (ROLE_READER)")
        _partager(proprio, f"/datas/{donnee}", groupe_invite, "ROLE_READER")
        print("  invité drapeaux :", _drapeaux(invite, f"/datas/{donnee}"))
        print("  dans editable :", _dans_editable(invite, "datas", donnee))
        _essayer_modifier(invite, donnee)

        _section("2. Donnée partagée en ÉDITION (ROLE_EDITOR)")
        _partager(proprio, f"/datas/{donnee}", groupe_invite, "ROLE_EDITOR")
        print("  invité drapeaux :", _drapeaux(invite, f"/datas/{donnee}"))
        print("  dans editable :", _dans_editable(invite, "datas", donnee))
        _essayer_modifier(invite, donnee)

        _section("3. Ranger une donnée de l'invité dans la collection du propriétaire")
        r = invite.post(
            "/users/datas/owned", json={"page": 1, "limit": 1, "status": ["published"]}
        )
        a_ranger = r.json()["data"][0]["identifier"]
        r = invite.post(f"/datas/{a_ranger}/collections", json=[collection])
        print(
            f"  invité POST /datas/{a_ranger}/collections (sans partage) :", _court(r)
        )
        if r.status_code < 300:
            print(
                "  retrait :",
                _court(
                    invite.request(
                        "DELETE", f"/datas/{a_ranger}/collections", json=[collection]
                    )
                ),
            )
        _partager(proprio, f"/collections/{collection}", groupe_invite, "ROLE_EDITOR")
        print(
            "  invité drapeaux collection :",
            _drapeaux(invite, f"/collections/{collection}"),
        )
        print(
            "  collection dans editable :",
            _dans_editable(invite, "collections", collection),
        )
        r = invite.post(f"/datas/{a_ranger}/collections", json=[collection])
        print(f"  invité POST /datas/{a_ranger}/collections (éditeur) :", _court(r))
        if r.status_code < 300:
            print(
                "  retrait :",
                _court(
                    invite.request(
                        "DELETE", f"/datas/{a_ranger}/collections", json=[collection]
                    )
                ),
            )

        _section("4. L'éditeur PUBLIE-t-il la donnée ? (définitif si oui)")
        publiee = _publier(invite, donnee)
        print(
            "  statut lu par le propriétaire :", _drapeaux(proprio, f"/datas/{donnee}")
        )

        if not publiee:
            _section("5. Donnée partagée en ADMINISTRATION (ROLE_ADMIN) : publier ?")
            _partager(proprio, f"/datas/{donnee}", groupe_invite, "ROLE_ADMIN")
            print("  invité drapeaux :", _drapeaux(invite, f"/datas/{donnee}"))
            publiee = _publier(invite, donnee)
            print(
                "  statut lu par le propriétaire :",
                _drapeaux(proprio, f"/datas/{donnee}"),
            )
    finally:
        _section("Restauration")
        if collection:
            print(
                f"  DELETE /collections/{collection} :",
                _court(proprio.delete(f"/collections/{collection}")),
            )
        if donnee and not publiee:
            print(
                f"  DELETE /datas/{donnee} :",
                _court(proprio.delete(f"/datas/{donnee}")),
            )
        elif donnee:
            print(f"  {donnee} reste publiée sur apitest (publication définitive).")


if __name__ == "__main__":
    main()
