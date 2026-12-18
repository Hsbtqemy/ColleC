"""Ordre des pages (ORD-1, `docs/developpeurs/ordre-pages-cadrage.md`).

- `GET /item/{cote}/ordre`, `GET /collection/{cote}/ordre`,
  `GET /fonds/{cote}/ordre` : aperçu de l'ordre proposé ; rien n'est écrit.
- `POST` sur les mêmes adresses : remet en ordre les items cochés (`items`),
  un lot annulable.
- `POST /ordre-pages/lots/{id}/annuler` : défait un lot.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from archives_tool.api.deps import get_db, get_nom_base, get_utilisateur_courant
from archives_tool.api.routes._helpers import (
    charger_fonds_ou_404,
    contexte_base,
    resoudre_collection_ou_404,
    resoudre_item_ou_404,
)
from archives_tool.api.services.ordre_pages import (
    OrdreImpossible,
    annuler,
    apercu,
    appliquer,
    items_de_portee,
    lot_par_id,
    lots_touchant,
)
from archives_tool.api.templating import templates
from archives_tool.models import Item

router = APIRouter()

#: Au plus tant de cotes laissées par une annulation, portées dans l'URL.
_LAISSES_MAX = 50


@dataclass
class Portee:
    """Ce que vise une remise en ordre, et où revenir."""

    genre: str  # item, collection, fonds
    cote: str
    libelle: str
    url: str  # l'aperçu
    retour: str  # la page de l'item, de la collection ou du fonds
    items: list[Item]
    liseuse: str | None = None  # item seulement : vérifier l'ordre en lisant

    @property
    def nom(self) -> str:
        return f"{self.genre} {self.cote}"

    @property
    def retour_libelle(self) -> str:
        """Le lien de retour, nommé : « Revenir à la fiche », « au fonds »…"""
        return {
            "item": "Revenir à la fiche",
            "collection": "Revenir à la collection",
            "fonds": "Revenir au fonds",
        }[self.genre]


def _portee_item(db: Session, cote: str, fonds: str) -> Portee:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    q = f"?fonds={quote(fonds_obj.cote)}"
    return Portee(
        "item",
        item.cote,
        f"Item {item.cote}",
        f"/item/{quote(item.cote)}/ordre{q}",
        f"/item/{quote(item.cote)}{q}",
        items_de_portee(db, item_id=item.id),
        liseuse=f"/lire/{quote(fonds_obj.cote)}/{quote(item.cote)}",
    )


def _portee_collection(db: Session, cote: str, fonds: str | None) -> Portee:
    col = resoudre_collection_ou_404(db, cote, fonds)
    q = f"?fonds={quote(fonds)}" if fonds else ""
    return Portee(
        "collection",
        col.cote,
        f"Collection {col.cote} (et ses sous-collections)",
        f"/collection/{quote(col.cote)}/ordre{q}",
        f"/collection/{quote(col.cote)}{q}",
        items_de_portee(db, collection_id=col.id),
    )


def _portee_fonds(db: Session, cote: str) -> Portee:
    fonds_obj = charger_fonds_ou_404(db, cote)
    return Portee(
        "fonds",
        fonds_obj.cote,
        f"Fonds {fonds_obj.cote}",
        f"/fonds/{quote(fonds_obj.cote)}/ordre",
        f"/fonds/{quote(fonds_obj.cote)}",
        items_de_portee(db, fonds_id=fonds_obj.id),
    )


def _rendre(
    request: Request, db: Session, portee: Portee, nom_base: str, utilisateur: str
) -> HTMLResponse:
    lot_id = request.query_params.get("lot")
    lot = lot_par_id(db, lot_id) if lot_id else None
    laisses = [c for c in request.query_params.get("laisses", "").split(",") if c]
    return templates.TemplateResponse(
        request,
        "pages/ordre_pages_apercu.html",
        contexte_base(
            nom_base,
            utilisateur,
            portee=portee,
            apercu=apercu(portee.items),
            lot=lot,
            lots=lots_touchant(db, [i.id for i in portee.items]),
            annule=request.query_params.get("annule"),
            laisses=laisses,
        ),
    )


def _appliquer(
    db: Session, portee: Portee, coches: list[str] | None, utilisateur: str
) -> RedirectResponse:
    voulus = {int(i) for i in coches or [] if i.isdigit()}
    items = [i for i in portee.items if i.id in voulus]
    lot = appliquer(db, items, portee=portee.nom, utilisateur=utilisateur)
    db.commit()
    separateur = "&" if "?" in portee.url else "?"
    return RedirectResponse(
        f"{portee.url}{separateur}lot={lot.id if lot else ''}", status_code=303
    )


@router.get("/item/{cote}/ordre", response_class=HTMLResponse)
def apercu_ordre_item(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    return _rendre(request, db, _portee_item(db, cote, fonds), nom_base, utilisateur)


@router.post("/item/{cote}/ordre")
def ordonner_item(
    cote: str,
    fonds: str = Query(...),
    items: Annotated[list[str] | None, Form()] = None,
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    return _appliquer(db, _portee_item(db, cote, fonds), items, utilisateur)


@router.get("/collection/{cote}/ordre", response_class=HTMLResponse)
def apercu_ordre_collection(
    cote: str,
    request: Request,
    fonds: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    portee = _portee_collection(db, cote, fonds)
    return _rendre(request, db, portee, nom_base, utilisateur)


@router.post("/collection/{cote}/ordre")
def ordonner_collection(
    cote: str,
    fonds: str | None = Query(None),
    items: Annotated[list[str] | None, Form()] = None,
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    return _appliquer(db, _portee_collection(db, cote, fonds), items, utilisateur)


@router.get("/fonds/{cote}/ordre", response_class=HTMLResponse)
def apercu_ordre_fonds(
    cote: str,
    request: Request,
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    return _rendre(request, db, _portee_fonds(db, cote), nom_base, utilisateur)


@router.post("/fonds/{cote}/ordre")
def ordonner_fonds(
    cote: str,
    items: Annotated[list[str] | None, Form()] = None,
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    return _appliquer(db, _portee_fonds(db, cote), items, utilisateur)


def _retour_sur(retour: str) -> str:
    """Seulement une adresse de l'application (pas `//hôte`)."""
    return retour if retour.startswith("/") and not retour.startswith("//") else "/"


@router.post("/ordre-pages/lots/{lot_id}/annuler")
def annuler_ordre(
    lot_id: str,
    retour: Annotated[str, Form()] = "/",
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    lot = lot_par_id(db, lot_id)
    if lot is None:
        raise HTTPException(404, detail=f"Remise en ordre {lot_id} introuvable.")
    try:
        bilan = annuler(db, lot, utilisateur=utilisateur)
    except OrdreImpossible as e:
        db.rollback()
        raise HTTPException(409, detail=str(e)) from e
    db.commit()
    retour = _retour_sur(retour)
    laisses = ",".join(quote(c) for c, _ in bilan.laisses[:_LAISSES_MAX])
    separateur = "&" if "?" in retour else "?"
    return RedirectResponse(
        f"{retour}{separateur}annule={lot_id}&laisses={laisses}", status_code=303
    )
