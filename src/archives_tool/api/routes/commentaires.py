"""Routes web — commentaires sur un passage du texte d'une page (TRA-1,
lot 4 bis), depuis la visionneuse de catalogage.

- `POST /item/{cote}/fichiers/{id}/pages/{n}/commentaires` : commente le
  passage [debut, fin) du texte de la page.
- `POST /item/{cote}/commentaires/{id}` : modifie le contenu.
- `POST /item/{cote}/commentaires/{id}/reancrer` : réancre un commentaire
  « à revoir » (ou détaché) sur un passage du texte actuel.
- `POST /item/{cote}/commentaires/{id}/detacher` : le laisse sur la page,
  sans passage.
- `POST /item/{cote}/commentaires/{id}/supprimer`.

Pour HTMX, chaque écriture rend la page commentée
(`#commentaires-<fichier>-<page>`) : 422 avec le formulaire rouvert et ses
erreurs, 409 si le texte ou le commentaire a changé entre-temps. Sans
JavaScript : retour à la visionneuse, même fichier, même page (PRG). Bloqué
423 en lecture seule de l'instance (middleware).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from archives_tool.api.deps import get_db, get_utilisateur_courant
from archives_tool.api.erreurs_htmx import est_requete_htmx
from archives_tool.api.routes._helpers import resoudre_item_ou_404
from archives_tool.api.services.commentaires import (
    CommentaireIntrouvable,
    CommentaireInvalide,
    FormulaireCommentaire,
    PageCommentee,
    creer_commentaire,
    detacher_commentaire,
    lire_commentaire,
    modifier_commentaire,
    page_commentee,
    reancrer_commentaire,
    supprimer_commentaire,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.templating import templates
from archives_tool.models import AnnotationRegion, Fichier, Item

router = APIRouter()

MESSAGE_TEXTE_CHANGE = (
    "Le texte de la page a changé depuis son affichage : sélectionnez de "
    "nouveau le passage."
)
MESSAGE_COMMENTAIRE_CHANGE = (
    "Ce commentaire a été modifié entre-temps : voici sa version actuelle."
)


def _formulaire(note: str, a_verifier: bool, lien: str, version: int | None = None):
    return FormulaireCommentaire(
        note=note, a_verifier=a_verifier, lien=lien, version=version
    )


def _fichier_de_l_item(db: Session, item: Item, fichier_id: int) -> Fichier:
    fichier = db.get(Fichier, fichier_id)
    if fichier is None or fichier.item_id != item.id:
        raise HTTPException(
            status_code=404, detail="Fichier introuvable dans cet item."
        )
    return fichier


def _commentaire_de_l_item(
    db: Session, item: Item, commentaire_id: int
) -> AnnotationRegion:
    try:
        annotation = lire_commentaire(db, commentaire_id)
    except CommentaireIntrouvable as e:
        raise HTTPException(status_code=404, detail="Commentaire introuvable.") from e
    if annotation.fichier.item_id != item.id:
        raise HTTPException(status_code=404, detail="Commentaire introuvable.")
    return annotation


def _repondre(
    request: Request,
    db: Session,
    item: Item,
    fonds_cote: str,
    fichier_id: int,
    numero: int,
    position: int,
    *,
    status_code: int = 200,
    **etat: Any,
) -> Response:
    """La page commentée (HTMX), ou le retour à la visionneuse."""
    if not est_requete_htmx(request):
        if status_code >= 400:
            erreur = etat.get("message") or "Le commentaire n'a pas été enregistré."
            raise HTTPException(status_code=status_code, detail=erreur)
        return RedirectResponse(
            f"/item/{item.cote}/visionneuse?fonds={fonds_cote}"
            f"&fichier_courant={max(1, position)}&page={numero}",
            status_code=303,
        )
    pc = page_commentee(db, fichier_id, numero)
    if pc is None:
        pc = PageCommentee(fichier_id, numero, None, 1, (), ())
    contexte = {
        "pc": pc,
        "cote": item.cote,
        "fonds_cote": fonds_cote,
        "position": position,
        "creation": None,
        "modification": None,
        "message": None,
        **etat,
    }
    return templates.TemplateResponse(
        request, "partials/_commentaires_page.html", contexte, status_code=status_code
    )


@router.post(
    "/item/{cote}/fichiers/{fichier_id}/pages/{numero}/commentaires",
    response_class=HTMLResponse,
)
def creer(
    request: Request,
    cote: str,
    fichier_id: int,
    numero: int,
    fonds: str = Query(...),
    debut: int = Form(...),
    fin: int = Form(...),
    version_texte: int | None = Form(None),
    note: str = Form(""),
    a_verifier: bool = Form(False),
    lien: str = Form(""),
    fichier_courant: int = Form(1),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> Response:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    fichier = _fichier_de_l_item(db, item, fichier_id)
    formulaire = _formulaire(note, a_verifier, lien)
    reponse = dict(
        request=request,
        db=db,
        item=item,
        fonds_cote=fonds_obj.cote,
        fichier_id=fichier.id,
        numero=numero,
        position=fichier_courant,
    )
    try:
        creer_commentaire(
            db,
            fichier,
            numero,
            debut,
            fin,
            formulaire,
            version_texte=version_texte,
            utilisateur=utilisateur,
        )
    except ConflitVersion:
        db.rollback()
        return _repondre(**reponse, status_code=409, message=MESSAGE_TEXTE_CHANGE)
    except CommentaireInvalide as e:
        db.rollback()
        pc = page_commentee(db, fichier.id, numero)
        citation = (pc.texte or "")[max(0, debut) : max(0, fin)] if pc else ""
        creation = {
            "debut": debut,
            "fin": fin,
            "citation": citation,
            "formulaire": formulaire,
            "erreurs": e.erreurs,
        }
        return _repondre(**reponse, status_code=422, creation=creation)
    return _repondre(**reponse)


@router.post("/item/{cote}/commentaires/{commentaire_id}", response_class=HTMLResponse)
def modifier(
    request: Request,
    cote: str,
    commentaire_id: int,
    fonds: str = Query(...),
    note: str = Form(""),
    a_verifier: bool = Form(False),
    lien: str = Form(""),
    version: int | None = Form(None),
    fichier_courant: int = Form(1),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> Response:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    annotation = _commentaire_de_l_item(db, item, commentaire_id)
    reponse = dict(
        request=request,
        db=db,
        item=item,
        fonds_cote=fonds_obj.cote,
        fichier_id=annotation.fichier_id,
        numero=annotation.page,
        position=fichier_courant,
    )
    formulaire = _formulaire(note, a_verifier, lien, version)
    try:
        modifier_commentaire(db, commentaire_id, formulaire, utilisateur=utilisateur)
    except ConflitVersion:
        db.rollback()
        return _repondre(**reponse, status_code=409, message=MESSAGE_COMMENTAIRE_CHANGE)
    except CommentaireInvalide as e:
        db.rollback()
        modification = {
            "id": commentaire_id,
            "formulaire": formulaire,
            "erreurs": e.erreurs,
        }
        return _repondre(**reponse, status_code=422, modification=modification)
    return _repondre(**reponse)


@router.post(
    "/item/{cote}/commentaires/{commentaire_id}/reancrer", response_class=HTMLResponse
)
def reancrer(
    request: Request,
    cote: str,
    commentaire_id: int,
    fonds: str = Query(...),
    debut: int = Form(...),
    fin: int = Form(...),
    version_texte: int | None = Form(None),
    fichier_courant: int = Form(1),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> Response:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    annotation = _commentaire_de_l_item(db, item, commentaire_id)
    reponse = dict(
        request=request,
        db=db,
        item=item,
        fonds_cote=fonds_obj.cote,
        fichier_id=annotation.fichier_id,
        numero=annotation.page,
        position=fichier_courant,
    )
    try:
        reancrer_commentaire(
            db,
            commentaire_id,
            debut,
            fin,
            version_texte=version_texte,
            utilisateur=utilisateur,
        )
    except ConflitVersion:
        db.rollback()
        return _repondre(**reponse, status_code=409, message=MESSAGE_TEXTE_CHANGE)
    except CommentaireInvalide as e:
        db.rollback()
        message = next(iter(e.erreurs.values()), "Passage refusé.")
        return _repondre(**reponse, status_code=422, message=message)
    return _repondre(**reponse)


@router.post(
    "/item/{cote}/commentaires/{commentaire_id}/detacher", response_class=HTMLResponse
)
def detacher(
    request: Request,
    cote: str,
    commentaire_id: int,
    fonds: str = Query(...),
    fichier_courant: int = Form(1),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> Response:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    annotation = _commentaire_de_l_item(db, item, commentaire_id)
    fichier_id, numero = annotation.fichier_id, annotation.page
    detacher_commentaire(db, commentaire_id, utilisateur=utilisateur)
    return _repondre(
        request, db, item, fonds_obj.cote, fichier_id, numero, fichier_courant
    )


@router.post(
    "/item/{cote}/commentaires/{commentaire_id}/supprimer", response_class=HTMLResponse
)
def supprimer(
    request: Request,
    cote: str,
    commentaire_id: int,
    fonds: str = Query(...),
    fichier_courant: int = Form(1),
    db: Session = Depends(get_db),
) -> Response:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    annotation = _commentaire_de_l_item(db, item, commentaire_id)
    fichier_id, numero = annotation.fichier_id, annotation.page
    supprimer_commentaire(db, commentaire_id)
    return _repondre(
        request, db, item, fonds_obj.cote, fichier_id, numero, fichier_courant
    )
