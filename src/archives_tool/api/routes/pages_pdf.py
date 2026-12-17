"""Routes web — pages de PDF rendues en image (TRA-1, lot 3 bis).

- `GET /item/{cote}/fichiers/{id}/pages/{n}.json` : la page pour
  OpenSeadragon, une pyramide à deux niveaux (`legacy-image-pyramid`), avec
  ses pixels de référence (300 dpi) et le nombre de pages du PDF.
- `GET /item/{cote}/fichiers/{id}/pages/{n}/{niveau}.jpg` : un niveau rendu
  (`moitie`, puis `pleine` au zoom), depuis le cache de l'instance.

Le premier appel sur un PDF de Nakala le télécharge dans le cache ; le
premier appel sur une page la rend. Lecture seule : rien n'est écrit en base.
"""

from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from archives_tool.api.deps import chemin_base_courant, get_config, get_db
from archives_tool.api.routes._helpers import resoudre_item_ou_404
from archives_tool.api.services.pages_pdf import (
    NIVEAUX,
    InfosPage,
    PageHorsDocument,
    dossier_cache,
    est_pdf,
    image_page,
    infos_page,
)
from archives_tool.api.services.texte_extraction import (
    AccesBinaires,
    BinaireIndisponible,
)
from archives_tool.config import ConfigLocale
from archives_tool.models import Fichier

router = APIRouter()

_PAGE = "/item/{cote}/fichiers/{fichier_id}/pages/{numero}"


def acces_pages(config: ConfigLocale) -> AccesBinaires:
    """Racines, Nakala et cache de l'instance. Point de remplacement pour
    les tests."""
    return AccesBinaires(
        racines=dict(config.racines),
        nakala=config.nakala,
        cache=dossier_cache(config, chemin_base_courant()),
    )


def _pdf_ou_404(db: Session, cote: str, fonds: str, fichier_id: int) -> Fichier:
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    fichier = db.get(Fichier, fichier_id)
    if fichier is None or fichier.item_id != item.id:
        raise HTTPException(404, detail="Fichier introuvable dans cet item.")
    if not est_pdf(fichier.nom_fichier):
        raise HTTPException(404, detail="Ce fichier n'est pas un PDF.")
    return fichier


def _infos_ou_erreur(fichier: Fichier, numero: int, acces: AccesBinaires) -> InfosPage:
    try:
        return infos_page(fichier, numero, acces)
    except PageHorsDocument as exc:
        raise HTTPException(404, detail=f"Page {numero} absente : {exc}.") from exc
    except BinaireIndisponible as exc:
        raise HTTPException(503, detail=f"PDF indisponible : {exc}.") from exc
    except Exception as exc:  # noqa: BLE001 — PDF illisible (PdfiumError…)
        raise HTTPException(422, detail="PDF illisible.") from exc


@router.get(_PAGE + ".json")
def pyramide_page(
    cote: str,
    fichier_id: int,
    numero: int,
    fonds: str = Query(...),
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
) -> JSONResponse:
    """La page pour OpenSeadragon : ses deux niveaux, ses pixels de
    référence, le nombre de pages."""
    fichier = _pdf_ou_404(db, cote, fonds, fichier_id)
    infos = _infos_ou_erreur(fichier, numero, acces_pages(config))
    base = f"/item/{quote(cote, safe='')}/fichiers/{fichier.id}/pages/{numero}"
    requete = f"?fonds={quote(fonds, safe='')}"
    niveaux = []
    for niveau in NIVEAUX:
        largeur, hauteur = infos.taille(niveau)
        niveaux.append(
            {
                "url": f"{base}/{niveau}.jpg{requete}",
                "width": largeur,
                "height": hauteur,
            }
        )
    return JSONResponse(
        {
            "type": "legacy-image-pyramid",
            "levels": niveaux,
            "page": numero,
            "nb_pages": infos.nb_pages,
            "dpi": infos.dpi,
            "largeur_px": infos.largeur_px,
            "hauteur_px": infos.hauteur_px,
        }
    )


@router.get(_PAGE + "/{niveau}.jpg")
def image_page_pdf(
    cote: str,
    fichier_id: int,
    numero: int,
    niveau: str,
    fonds: str = Query(...),
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
) -> FileResponse:
    """Un niveau rendu de la page (rendu à la première demande)."""
    if niveau not in NIVEAUX:
        raise HTTPException(404, detail="Niveau inconnu.")
    fichier = _pdf_ou_404(db, cote, fonds, fichier_id)
    acces = acces_pages(config)
    _infos_ou_erreur(fichier, numero, acces)
    try:
        chemin = image_page(fichier, numero, niveau, acces)
    except BinaireIndisponible as exc:
        raise HTTPException(503, detail=f"PDF indisponible : {exc}.") from exc
    except Exception as exc:  # noqa: BLE001 — rendu impossible (PdfiumError…)
        raise HTTPException(422, detail="Page impossible à rendre.") from exc
    return FileResponse(
        chemin,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=3600"},
    )
