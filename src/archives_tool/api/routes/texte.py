"""Routes web — texte des pages (TRA-1, lot Texte).

- `GET /item/{cote}/texte` : aperçu de l'extraction (couche texte des PDF,
  appariement avec les images, description Nakala des images). Lecture
  seule ; télécharge les PDF qui ne sont pas sur disque.
- `POST /item/{cote}/texte` : applique l'extraction selon la règle de
  remplissage. Relancer ne change rien (pages « inchangées »).
- `POST /item/{cote}/fichiers/{id}/pages/{n}/texte` : saisie à la main du
  texte d'une page et de son verrou, depuis la visionneuse de catalogage.
- `POST /item/{cote}/fichiers/{id}/role` : rôle du fichier dans l'item.

Le texte est de la couche ColleC : permis sur un item en lecture seule sur
Nakala ; bloqué 423 en lecture seule de l'instance (middleware).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from archives_tool.api.deps import (
    get_config,
    get_db,
    get_nom_base,
    get_utilisateur_courant,
)
from archives_tool.api.routes._helpers import (
    contexte_base,
    resoudre_item_ou_404,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.texte_extraction import (
    AccesBinaires,
    appliquer_plan,
    planifier_texte_item,
)
from archives_tool.api.services.texte_pages import (
    LIBELLES_ECRITURE,
    LIBELLES_PREVISION,
    Ecriture,
    TexteEnZones,
    poser_verrou,
    saisir_texte,
)
from archives_tool.api.templating import templates
from archives_tool.config import ConfigLocale
from archives_tool.models import Fichier, RoleFichier

router = APIRouter()


def acces_binaires(config: ConfigLocale) -> AccesBinaires:
    """Accès aux binaires depuis la config locale : racines, puis Nakala ; un
    PDF téléchargé se garde dans le cache de l'instance (lot 3 bis). Point de
    remplacement pour les tests."""
    from archives_tool.api.routes.pages_pdf import acces_pages

    return acces_pages(config)


@router.get("/item/{cote}/texte", response_class=HTMLResponse)
def apercu_texte_item(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    remplacer: bool = Query(False),
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Aperçu : ce que l'extraction écrirait, page par page, sans écrire."""
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    plan = planifier_texte_item(
        db, item, acces_binaires(config), remplacer_machine=remplacer
    )
    return templates.TemplateResponse(
        request,
        "pages/item_texte.html",
        contexte_base(
            nom_base,
            utilisateur,
            item=item,
            fonds=fonds_obj,
            plan=plan,
            remplacer=remplacer,
            libelles=LIBELLES_PREVISION,
            Ecriture=Ecriture,
            bilan=None,
        ),
    )


@router.post("/item/{cote}/texte", response_class=HTMLResponse)
def appliquer_texte_item(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    remplacer: bool = Form(False),
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Applique l'extraction et montre le bilan. Le plan est recalculé au
    moment d'écrire ; relancer ne réécrit rien (règle de remplissage)."""
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    plan = planifier_texte_item(
        db, item, acces_binaires(config), remplacer_machine=remplacer
    )
    bilan = appliquer_plan(
        db, plan, remplacer_machine=remplacer, utilisateur=utilisateur
    )
    db.commit()
    return templates.TemplateResponse(
        request,
        "pages/item_texte.html",
        contexte_base(
            nom_base,
            utilisateur,
            item=item,
            fonds=fonds_obj,
            plan=plan,
            remplacer=remplacer,
            libelles=LIBELLES_ECRITURE,
            Ecriture=Ecriture,
            bilan=bilan,
        ),
    )


@router.post("/item/{cote}/fichiers/{fichier_id}/pages/{numero}/texte")
def saisir_texte_page(
    cote: str,
    fichier_id: int,
    numero: int,
    fonds: str = Query(...),
    texte: str | None = Form(None),
    version: int | None = Form(None),
    verrouillee: bool = Form(False),
    fichier_courant: int = Form(1),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    """Enregistre le texte d'une page saisi à la main (source `manuel`,
    retouché) et son verrou. 409 si la page a changé depuis l'ouverture du
    formulaire. PRG : revient à la visionneuse, même fichier, même page.
    Sans champ `texte` (une page composée de zones de transcription, lot 5),
    seul le verrou change ; avec, sur une telle page : 409."""
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    fichier = db.get(Fichier, fichier_id)
    if fichier is None or fichier.item_id != item.id:
        raise HTTPException(
            status_code=404, detail="Fichier introuvable dans cet item."
        )
    if numero < 1:
        raise HTTPException(status_code=404, detail="Page introuvable.")
    try:
        if texte is not None:
            saisir_texte(
                db,
                fichier,
                numero,
                texte,
                version_attendue=version,
                utilisateur=utilisateur,
            )
        poser_verrou(
            db,
            fichier,
            numero,
            verrouillee,
            version_attendue=None if texte is not None else version,
            utilisateur=utilisateur,
        )
    except (ConflitVersion, TexteEnZones) as e:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(e)) from e
    db.commit()
    return RedirectResponse(
        f"/item/{item.cote}/visionneuse?fonds={fonds_obj.cote}"
        f"&fichier_courant={max(1, fichier_courant)}&page={numero}",
        status_code=303,
    )


@router.post("/item/{cote}/fichiers/{fichier_id}/role")
def changer_role_fichier(
    cote: str,
    fichier_id: int,
    fonds: str = Query(...),
    role: str = Form(...),
    fichier_courant: int = Form(1),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Change le rôle d'un fichier (`page`, `document`, `annexe`), couche
    ColleC. 400 sur un rôle inconnu. PRG vers la visionneuse de catalogage."""
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    fichier = db.get(Fichier, fichier_id)
    if fichier is None or fichier.item_id != item.id:
        raise HTTPException(
            status_code=404, detail="Fichier introuvable dans cet item."
        )
    if role not in {r.value for r in RoleFichier}:
        raise HTTPException(status_code=400, detail=f"Rôle inconnu : {role!r}.")
    if fichier.role != role:
        fichier.role = role
        fichier.version = (fichier.version or 1) + 1
        db.commit()
    return RedirectResponse(
        f"/item/{item.cote}/visionneuse?fonds={fonds_obj.cote}"
        f"&fichier_courant={max(1, fichier_courant)}",
        status_code=303,
    )
