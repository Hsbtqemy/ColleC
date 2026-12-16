"""Sonde ORG-1 (mise à jour des fichiers depuis Nakala) : le lien d'un fichier
retiré d'une donnée publiée marche-t-il encore ?

La mise à jour depuis Nakala garde en local un Fichier dont le fichier a été
retiré sur Nakala (décision du 2026-12-16). Ce Fichier garde son URL :
`/data/{doi}/{sha1}` (téléchargement) ou `/iiif/{doi}/{sha1}/info.json`
(image). En juin, le téléchargement d'un fichier retiré d'une donnée publiée
a été vu en 200 ; l'IIIF ne l'avait pas été.

Déroulé, sur une donnée de test DÉJÀ publiée du compte de la clé (aucune
nouvelle publication) : téléverser une image JPEG fraîche, l'ajouter
(`POST /datas/{id}/files`, +1 version), relever ses URLs, la retirer
(`DELETE /datas/{id}/files/{sha1}`, +1 version), relever de nouveau.

Lancer (apitest seulement ; clé par l'environnement, jamais affichée) :
    NAKALA_CLE=... NAKALA_DONNEE=10.34847/nkl.xxxx \\
        uv run python -X utf8 scripts/explorer_fichier_retire_nakala.py

Conclusions (2026-12-16, donnée publiée nkl.111biasj du compte unakala1,
versions 1 → 3) :

- POST …/files → 200, version 2 ; DELETE …/files/{sha1} → 204, version 3 ;
- après le retrait, `/data/{doi}/{sha1}` (200 image/jpeg) et
  `/iiif/{doi}/{sha1}/info.json` (200 ld+json) répondent toujours, avec la
  clé comme sans clé, et de même par le DOI versionné `.v2` : un Fichier gardé
  en local après un retrait sur Nakala garde un lien et une image qui marchent ;
- `…/full/!200,200/0/default.jpg` (la vignette de `vers_thumb`) → 500 sur
  cette image de 64 px, fichier présent ou retiré : IIIF 3 refuse
  d'agrandir sans `^` (`full/^!200,200` → 200). Sans lien avec le retrait ;
  concerne seulement les images plus petites que la vignette.
"""

from __future__ import annotations

import os
import random
import tempfile
from pathlib import Path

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


def _etat(lecture: httpx.Client) -> dict:
    r = lecture.get(f"/datas/{DOI}")
    r.raise_for_status()
    return r.json()


def _relever(lecture: httpx.Client, sha1: str, version: int | None) -> None:
    urls = [
        f"/data/{DOI}/{sha1}",
        f"/iiif/{DOI}/{sha1}/info.json",
        f"/iiif/{DOI}/{sha1}/full/!200,200/0/default.jpg",
    ]
    if version:
        urls += [
            f"/data/{DOI}.v{version}/{sha1}",
            f"/iiif/{DOI}.v{version}/{sha1}/info.json",
        ]
    for url in urls:
        r = lecture.get(url)
        print(f"    {r.status_code} {r.headers.get('content-type', '')[:30]:30} {url}")
    # Sans clé : ce que voit un visiteur anonyme (donnée publiée).
    with httpx.Client(base_url=HOTE, timeout=30) as anonyme:
        for url in urls[:2]:
            r = anonyme.get(url)
            print(f"    {r.status_code} (anonyme) {url}")


def main() -> None:
    lecture = httpx.Client(base_url=HOTE, timeout=60, headers={"X-API-KEY": CLE})
    ecriture = NakalaEcritureClient(HOTE, CLE)
    avant = _etat(lecture)
    print(
        f"Donnée {DOI} : statut {avant.get('status')}, version {avant.get('version')}"
    )
    if avant.get("status") != "published":
        raise SystemExit("La sonde vise une donnée déjà publiée.")

    with tempfile.TemporaryDirectory() as tmp:
        chemin = Path(tmp) / "sonde_retrait.jpg"
        _image(chemin)
        sha1 = ecriture.uploader_fichier(chemin)["sha1"]
    print(f"Téléversé : {sha1[:12]}…")

    r = ecriture._requete("POST", f"/datas/{DOI}/files", json={"sha1": sha1})
    print(f"POST /datas/{{id}}/files -> {r.status_code}")
    ajoute = _etat(lecture)
    v_ajout = ajoute.get("version")
    print(f"  version {v_ajout} ; fichiers : {[f['name'] for f in ajoute['files']]}")
    print("  URLs, fichier présent :")
    _relever(lecture, sha1, v_ajout)

    r = ecriture._requete("DELETE", f"/datas/{DOI}/files/{sha1}")
    print(f"DELETE /datas/{{id}}/files/{{sha1}} -> {r.status_code}")
    retire = _etat(lecture)
    print(
        f"  version {retire.get('version')} ; fichiers : {[f['name'] for f in retire['files']]}"
    )
    print("  URLs, fichier retiré :")
    _relever(lecture, sha1, v_ajout)
    lecture.close()
    ecriture.fermer()


if __name__ == "__main__":
    main()
