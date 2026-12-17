"""Suggestions de l'index depuis la couche texte (TRA-1, lot 2 ter).

`GET /index/texte?fonds=…[&collection=…|&item=…]` montre l'aperçu (profil
par défaut au premier passage) ; `POST` le recalcule avec les décisions sur
les noms inconnus (`action=apercu`) ou l'écrit dans un lot (`action=ecrire`).
"""

from __future__ import annotations

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.deps import get_db, get_nom_base, get_utilisateur_courant
from archives_tool.api.routes._helpers import contexte_base
from archives_tool.api.services.collections import CollectionIntrouvable
from archives_tool.api.services.fonds import FondsIntrouvable, lire_fonds_par_cote
from archives_tool.api.services.index_import import ecrire_table_roles
from archives_tool.api.services.index_pieces import LIBELLES_CERTITUDE, lien_liseuse
from archives_tool.api.services.index_texte import (
    AMBIGU,
    DEJA,
    INCONNU,
    LIBELLES_STATUT,
    NOUVELLE,
    PlanTexte,
    ProfilTexte,
    ProfilTexteInvalide,
    appliquer_texte,
    decisions_depuis_formulaire,
    planifier_texte,
    profil_texte_depuis_formulaire,
)
from archives_tool.api.services.items import ItemIntrouvable
from archives_tool.api.services.texte_extraction import items_a_traiter
from archives_tool.api.templating import templates
from archives_tool.models import Certitude, Personne

router = APIRouter()


def _perimetre(  # noqa: ANN202
    db: Session, fonds: str | None, collection: str | None, item: str | None
):
    if not fonds and not collection:
        raise HTTPException(400, detail="Donner un fonds ou une collection.")
    try:
        fonds_obj = lire_fonds_par_cote(db, fonds) if fonds else None
        items = items_a_traiter(
            db, fonds_cote=fonds, collection_cote=collection, item_cote=item
        )
    except (FondsIntrouvable, CollectionIntrouvable, ItemIntrouvable) as e:
        raise HTTPException(404, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(400, detail=str(e)) from e
    return fonds_obj, items


def _contexte(
    db: Session,
    request: Request,
    fonds: str | None,
    collection: str | None,
    item: str | None,
    valeurs: dict[str, str] | None,
) -> dict[str, object]:
    fonds_obj, items = _perimetre(db, fonds, collection, item)
    erreur_profil = None
    profil = ProfilTexte()
    if valeurs is not None:
        try:
            profil = profil_texte_depuis_formulaire(valeurs)
        except ProfilTexteInvalide as e:
            erreur_profil = str(e)
    decisions = decisions_depuis_formulaire(valeurs or {})
    plan: PlanTexte | None = (
        None if erreur_profil else planifier_texte(db, profil, items, decisions)
    )
    params: dict[str, str] = {}
    if fonds:
        params["fonds"] = fonds
    if collection:
        params["collection"] = collection
    if item:
        params["item"] = item
    if item:
        retour = (
            f"/item/{quote(item)}/index?{urlencode({'fonds': fonds})}",
            "← Index de l'item",
        )
        perimetre = f"l'item {item}"
    elif collection:
        retour = (f"/personnes?{urlencode(params)}", "← Index de la collection")
        perimetre = f"la collection {collection}"
    else:
        retour = (f"/personnes?{urlencode(params)}", "← Index du fonds")
        perimetre = f"le fonds {fonds_obj.titre or fonds}"  # type: ignore[union-attr]
    return {
        "fonds": fonds_obj,
        "action": f"/index/texte?{urlencode(params)}",
        "retour": retour,
        "perimetre": perimetre,
        "un_item": bool(item),
        "plan": plan,
        "erreur_profil": erreur_profil,
        "valeurs": {
            "motifs": ecrire_table_roles(profil.motifs)
            if valeurs is None
            else valeurs.get("motifs", ""),
            "signatures": profil.signatures,
            "certitude": Certitude(profil.certitude).value,
        },
        "personnes_index": list(
            db.scalars(select(Personne.forme_retenue).order_by(Personne.cle))
        ),
        "statuts": LIBELLES_STATUT,
        "NOUVELLE": NOUVELLE,
        "DEJA": DEJA,
        "INCONNU": INCONNU,
        "AMBIGU": AMBIGU,
        "certitudes": LIBELLES_CERTITUDE,
        "lien_liseuse": lien_liseuse,
    }


@router.get("/index/texte", response_class=HTMLResponse)
def page_suggestions_texte(
    request: Request,
    fonds: str | None = Query(None),
    collection: str | None = Query(None),
    item: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    contexte = _contexte(db, request, fonds, collection, item, None)
    return templates.TemplateResponse(
        request,
        "pages/index_texte.html",
        contexte_base(nom_base, utilisateur, bilan=None, **contexte),
    )


@router.post("/index/texte", response_class=HTMLResponse)
async def appliquer_suggestions_texte(
    request: Request,
    fonds: str | None = Query(None),
    collection: str | None = Query(None),
    item: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Recalcule l'aperçu avec le profil et les décisions reçus ; l'écrit
    dans un lot si `action=ecrire`."""
    formulaire = await request.form()
    valeurs = {k: str(v) for k, v in formulaire.items()}
    contexte = _contexte(db, request, fonds, collection, item, valeurs)
    plan = contexte["plan"]
    bilan = None
    if valeurs.get("action") == "ecrire":
        if plan is None:
            raise HTTPException(400, detail=contexte["erreur_profil"])
        bilan = appliquer_texte(
            db,
            plan,  # type: ignore[arg-type]
            source=f"Texte des pages : {contexte['perimetre']}",
            utilisateur=utilisateur,
        )
        db.commit()
        if bilan.lot is not None:
            # L'aperçu d'après l'écriture : ce qui reste à décider.
            contexte = _contexte(db, request, fonds, collection, item, valeurs)
    return templates.TemplateResponse(
        request,
        "pages/index_texte.html",
        contexte_base(nom_base, utilisateur, bilan=bilan, **contexte),
    )
