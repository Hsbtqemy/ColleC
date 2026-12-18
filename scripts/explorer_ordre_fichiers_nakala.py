"""Sonde ORD-1 (ordre des pages) : réordonner les fichiers d'une donnée
existante, et ce que ça coûte en versions.

H5 (juin 2026) a établi que Nakala garde l'ordre de `files[]` tel qu'envoyé,
au dépôt et au `PUT`, sur des données non publiées. Restent, pour remettre
dans l'ordre les pages d'une donnée **déjà publiée** :

1. un `PUT /datas/{id}` dont `files[]` ne change que d'ordre (mêmes sha1,
   noms, descriptions, embargos) est-il accepté, et l'ordre relu est-il le
   nouveau ?
2. crée-t-il une version `.vN` (comme un ajout ou un retrait de fichier), ou
   modifie-t-il en place (comme les métadonnées) ?
3. un `PUT` identique (même ordre) crée-t-il une version ?
4. la version d'avant garde-t-elle l'ancien ordre ?

Déroulé, sur une donnée de test DÉJÀ publiée du compte de la clé (aucune
nouvelle publication) : si elle a moins de trois fichiers, en ajouter
(`POST …/files`, une version chacun) ; relever l'ordre et la version ;
`PUT` du même ordre ; `PUT` de l'ordre inversé ; relire la donnée et sa
version d'avant ; `PUT` de l'ordre d'origine pour finir.

Lancer (apitest seulement ; clé par l'environnement, jamais affichée) :
    NAKALA_CLE=... NAKALA_DONNEE=10.34847/nkl.xxxx \\
        uv run python -X utf8 scripts/explorer_ordre_fichiers_nakala.py

Conclusions (2026-12-18, donnée publiée nkl.111biasj du compte unakala1,
versions 3 → 5 par les deux ajouts) :

- `PUT` du même ordre → 204, version 5 inchangée, `modDate` posée ;
- `PUT` de l'ordre inversé → 204, ordre relu = ordre envoyé, version 5
  inchangée : réordonner se fait en place, sans version (l'étape 3 ne
  s'affiche pas) ; `.v5` relu par son DOI versionné montre l'ordre courant ;
- `PUT` de l'ordre d'origine → 204, ordre rétabli ;
- au passage, les deux `POST …/files` ont rangé le premier ajout derrière
  l'existant et le second devant : la place d'un ajout n'est pas garantie.
"""

from __future__ import annotations

import os
import random
import tempfile
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from archives_tool.external.nakala.write_client import NakalaEcritureClient

HOTE = "https://apitest.nakala.fr"  # jamais la production
CLE = os.environ["NAKALA_CLE"]
DOI = os.environ["NAKALA_DONNEE"]


def _image(chemin: Path) -> None:
    """JPEG 64×64 d'une couleur tirée au sort : sha1 frais à chaque passage."""
    couleur = tuple(random.randrange(256) for _ in range(3))
    Image.new("RGB", (64, 64), couleur).save(chemin, "JPEG")


def _etat(lecture: httpx.Client, doi: str = DOI) -> dict:
    r = lecture.get(f"/datas/{doi}")
    r.raise_for_status()
    return r.json()


def _entree(f: dict) -> dict[str, Any]:
    """Une entrée de `files[]` telle que relue, prête à renvoyer (même
    règle que `_reordonner_files` : description et embargo ré-émis)."""
    e: dict[str, Any] = {"sha1": f["sha1"], "name": f["name"]}
    if f.get("description"):
        e["description"] = f["description"]
    if f.get("embargoed"):
        e["embargoed"] = f["embargoed"]
    return e


def _resume(etat: dict) -> str:
    noms = [f["name"] for f in etat.get("files") or []]
    return (
        f"version {etat.get('version')}, statut {etat.get('status')}, "
        f"modDate {etat.get('modDate')} ; fichiers : {noms}"
    )


def _put(ecriture: NakalaEcritureClient, files: list[dict]) -> None:
    r = ecriture._requete("PUT", f"/datas/{DOI}", json={"files": files})
    print(f"  PUT /datas/{{id}} files[{len(files)}] -> {r.status_code}")


def _completer(lecture: httpx.Client, ecriture: NakalaEcritureClient) -> dict:
    etat = _etat(lecture)
    manque = 3 - len(etat.get("files") or [])
    if manque <= 0:
        return etat
    print(f"Moins de trois fichiers : ajout de {manque} (une version chacun).")
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(manque):
            chemin = Path(tmp) / f"sonde_ordre_{i + 1:02d}.jpg"
            _image(chemin)
            sha1 = ecriture.uploader_fichier(chemin)["sha1"]
            r = ecriture._requete("POST", f"/datas/{DOI}/files", json={"sha1": sha1})
            print(f"  POST /datas/{{id}}/files -> {r.status_code}")
    return _etat(lecture)


def main() -> None:
    lecture = httpx.Client(base_url=HOTE, timeout=60, headers={"X-API-KEY": CLE})
    ecriture = NakalaEcritureClient(HOTE, CLE)
    depart = _etat(lecture)
    print(f"Donnée {DOI} : {_resume(depart)}")
    if depart.get("status") != "published":
        raise SystemExit("La sonde vise une donnée déjà publiée.")

    origine = _completer(lecture, ecriture)
    files = [_entree(f) for f in origine["files"]]
    v0 = origine.get("version")
    print(f"Départ : {_resume(origine)}")

    print("1. PUT du même ordre")
    _put(ecriture, files)
    meme = _etat(lecture)
    print(f"   {_resume(meme)}")

    print("2. PUT de l'ordre inversé")
    _put(ecriture, list(reversed(files)))
    inverse = _etat(lecture)
    print(f"   {_resume(inverse)}")
    ordre_relu = [f["sha1"] for f in inverse["files"]]
    print(
        f"   ordre relu = ordre envoyé : {ordre_relu == [f['sha1'] for f in reversed(files)]}"
    )

    if v0 and inverse.get("version") != v0:
        print(f"3. Version d'avant ({DOI}.v{v0})")
        try:
            print(f"   {_resume(_etat(lecture, f'{DOI}.v{v0}'))}")
        except httpx.HTTPStatusError as exc:
            print(f"   -> {exc.response.status_code}")

    print("4. PUT de l'ordre d'origine")
    _put(ecriture, files)
    print(f"   {_resume(_etat(lecture))}")
    lecture.close()
    ecriture.fermer()


if __name__ == "__main__":
    main()
