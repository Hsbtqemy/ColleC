"""Routes web — fonds : lecture, modification, collaborateurs, suppression.

`/fonds/{cote}` : recherche stricte par `fonds.cote`.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.deps import (
    get_db,
    get_nom_base,
    get_utilisateur_courant,
)
from archives_tool.api.services.collaborateurs_fonds import (
    CollaborateurFondsIntrouvable,
    CollaborateurFondsInvalide,
    FormulaireCollaborateurFonds,
    ajouter_collaborateur_fonds,
    modifier_collaborateur_fonds,
    supprimer_collaborateur_fonds,
)
from archives_tool.api.routes._helpers import (
    charger_fonds_ou_404 as _charger_fonds_ou_404,
    contexte_base as _contexte_base,
)
from archives_tool.api.services.pages.fonds import (
    composer_synthese_fonds,
    composer_page_fonds,
)
from archives_tool.api.services.fonds import (
    FondsIntrouvable,
    FondsInvalide,
    FormulaireFonds,
    formulaire_depuis_fonds,
    modifier_fonds,
    supprimer_fonds,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.templating import templates
from archives_tool.models import (
    CollaborateurFonds,
    LIBELLES_ROLE,
    PhaseChantier,
    RoleCollaborateur,
)

router = APIRouter()


ROLES_OPTIONS: list[str] = [r.value for r in RoleCollaborateur]


# ---------------------------------------------------------------------------
# Fonds : lecture + modification
# ---------------------------------------------------------------------------


@router.get("/fonds/{cote}", response_class=HTMLResponse)
def page_fonds(
    cote: str,
    request: Request,
    q: str = Query(
        "",
        description=(
            "Termes à surligner — propagé depuis la page de recherche "
            "via le filtre `surligner_q`."
        ),
    ),
    modifier_collab: int | None = Query(
        None,
        description=(
            "Si fourni et appartient à ce fonds, bascule la ligne du "
            "collaborateur en mode édition inline (pattern identique au "
            "?modifier=<vid> de la page vocabulaire détail)."
        ),
    ),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Page lecture d'un fonds : bandeau, collections, collaborateurs, items récents."""
    try:
        detail = composer_page_fonds(db, cote)
    except FondsIntrouvable as e:
        raise HTTPException(
            status_code=404, detail=f"Fonds {cote!r} introuvable."
        ) from e
    # Synthèse fonds : aggrégats cross-collection + temporel + vignettes.
    # Auto-masqué côté template si `synthese.vide`.
    synthese = composer_synthese_fonds(db, detail.fonds)
    # Premier item du fonds (cote ASC) pour le bouton « Mode consultation »
    # du header — entrée naturelle pour parcourir le fonds en mode liseuse.
    from archives_tool.models import Item

    premier_item_cote = db.scalar(
        select(Item.cote)
        .where(Item.fonds_id == detail.fonds.id)
        .order_by(Item.cote)
        .limit(1)
    )
    consultation_url = (
        f"/lire/{detail.fonds.cote}/{premier_item_cote}" if premier_item_cote else None
    )

    # Mode édition inline d'un collaborateur (cf. ?modifier_collab=<id>).
    # Pré-remplit le formulaire depuis les valeurs en base. Si l'id ne
    # pointe pas sur un collaborateur de ce fonds, on ignore silencieusement
    # (anti-confused-deputy léger — pas de 404 brutal pour un id taquiné
    # via URL).
    collaborateur_en_modification: int | None = None
    formulaire_collab = None
    if modifier_collab is not None:
        cible = next(
            (c for c in detail.collaborateurs if c.id == modifier_collab),
            None,
        )
        if cible is not None:
            collaborateur_en_modification = cible.id
            formulaire_collab = FormulaireCollaborateurFonds(
                nom=cible.nom,
                roles=[r.value for r in cible.roles],
                periode=cible.periode or "",
                notes=cible.notes or "",
            )

    return templates.TemplateResponse(
        request,
        "pages/fonds_lecture.html",
        _contexte_base(
            nom_base,
            utilisateur,
            detail=detail,
            synthese=synthese,
            roles_options=ROLES_OPTIONS,
            libelles_roles=LIBELLES_ROLE,
            consultation_url=consultation_url,
            q_surligne=q,
            collaborateur_en_modification=collaborateur_en_modification,
            formulaire_collab=formulaire_collab,
        ),
    )


@router.get("/fonds/{cote}/modifier", response_class=HTMLResponse)
def formulaire_modifier_fonds(
    cote: str,
    request: Request,
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    fonds = _charger_fonds_ou_404(db, cote)
    formulaire = formulaire_depuis_fonds(fonds)
    return templates.TemplateResponse(
        request,
        "pages/fonds_modifier.html",
        _contexte_base(
            nom_base,
            utilisateur,
            fonds=fonds,
            formulaire=formulaire,
            erreurs={},
            phases=list(PhaseChantier),
        ),
    )


@router.post("/fonds/{cote}/modifier", response_class=HTMLResponse, response_model=None)
def soumettre_modification_fonds(
    cote: str,
    request: Request,
    formulaire: Annotated[FormulaireFonds, Form()],
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse | RedirectResponse:
    fonds = _charger_fonds_ou_404(db, cote)
    # La cote est verrouillée : on impose la valeur du chemin.
    formulaire.cote = fonds.cote
    try:
        modifier_fonds(db, fonds.id, formulaire, modifie_par=utilisateur)
    except ConflitVersion as e:
        formulaire.version = fonds.version
        if e.version_actuelle is None:
            detail = (
                "modification cross-process détectée — la version "
                "actuelle ne peut pas être lue depuis la transaction "
                "courante"
            )
        else:
            detail = (
                f"version {e.version_actuelle} en base, vous avez {e.version_attendue}"
            )
        return templates.TemplateResponse(
            request,
            "pages/fonds_modifier.html",
            _contexte_base(
                nom_base,
                utilisateur,
                fonds=fonds,
                formulaire=formulaire,
                erreurs={
                    "_version": (
                        f"Ce fonds a été modifié entre-temps ({detail}). "
                        "Vérifiez les valeurs et resoumettez si vous "
                        "souhaitez écraser."
                    )
                },
                phases=list(PhaseChantier),
            ),
            status_code=409,
        )
    except FondsInvalide as e:
        return templates.TemplateResponse(
            request,
            "pages/fonds_modifier.html",
            _contexte_base(
                nom_base,
                utilisateur,
                fonds=fonds,
                formulaire=formulaire,
                erreurs=e.erreurs,
                phases=list(PhaseChantier),
            ),
            status_code=400,
        )
    return RedirectResponse(f"/fonds/{cote}", status_code=303)


# ---------------------------------------------------------------------------
# Collaborateurs d'un fonds (CRUD HTMX-friendly)
# ---------------------------------------------------------------------------


def _collaborateur_fonds_appartenant(
    db: Session, collaborateur_id: int, fonds_id: int
) -> CollaborateurFonds:
    c = db.get(CollaborateurFonds, collaborateur_id)
    if c is None or c.fonds_id != fonds_id:
        raise HTTPException(
            status_code=404, detail="Collaborateur introuvable dans ce fonds."
        )
    return c


def _re_rendre_fonds_avec_erreurs_collab(
    request: Request,
    db: Session,
    cote: str,
    formulaire: FormulaireCollaborateurFonds,
    erreurs: dict[str, str],
    nom_base: str,
    utilisateur: str,
    *,
    collaborateur_en_modification: int | None = None,
) -> HTMLResponse:
    """Ré-affiche la page fonds avec les erreurs de validation et le
    formulaire pré-rempli pour que l'utilisateur corrige. Pattern
    PRG-friendly : status 400 ; pas de redirect.

    Propage `synthese` + `consultation_url` + `q_surligne` pour que
    le re-render ait le même rendu que le GET nominal (sans, la page
    perd son bloc synthèse et le bouton mode consultation — UX
    incohérente vis-à-vis du GET). Pre-existing gap rattrapé en Lot B.
    """
    from archives_tool.models import Item

    detail = composer_page_fonds(db, cote)
    synthese = composer_synthese_fonds(db, detail.fonds)
    premier_item_cote = db.scalar(
        select(Item.cote)
        .where(Item.fonds_id == detail.fonds.id)
        .order_by(Item.cote)
        .limit(1)
    )
    consultation_url = (
        f"/lire/{detail.fonds.cote}/{premier_item_cote}" if premier_item_cote else None
    )
    return templates.TemplateResponse(
        request,
        "pages/fonds_lecture.html",
        _contexte_base(
            nom_base,
            utilisateur,
            detail=detail,
            synthese=synthese,
            roles_options=ROLES_OPTIONS,
            libelles_roles=LIBELLES_ROLE,
            consultation_url=consultation_url,
            q_surligne="",
            erreurs_collab=erreurs,
            formulaire_collab=formulaire,
            collaborateur_en_modification=collaborateur_en_modification,
        ),
        status_code=400,
    )


@router.post(
    "/fonds/{cote}/collaborateurs", response_class=HTMLResponse, response_model=None
)
def ajouter_collaborateur_fonds_route(
    cote: str,
    request: Request,
    formulaire: Annotated[FormulaireCollaborateurFonds, Form()],
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse | RedirectResponse:
    fonds = _charger_fonds_ou_404(db, cote)
    try:
        ajouter_collaborateur_fonds(db, fonds.id, formulaire)
    except CollaborateurFondsInvalide as e:
        return _re_rendre_fonds_avec_erreurs_collab(
            request, db, cote, formulaire, e.erreurs, nom_base, utilisateur
        )
    return RedirectResponse(f"/fonds/{cote}", status_code=303)


@router.post(
    "/fonds/{cote}/collaborateurs/{collaborateur_id}",
    response_class=HTMLResponse,
    response_model=None,
)
def modifier_collaborateur_fonds_route(
    cote: str,
    collaborateur_id: int,
    request: Request,
    formulaire: Annotated[FormulaireCollaborateurFonds, Form()],
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse | RedirectResponse:
    fonds = _charger_fonds_ou_404(db, cote)
    _collaborateur_fonds_appartenant(db, collaborateur_id, fonds.id)
    try:
        modifier_collaborateur_fonds(db, collaborateur_id, formulaire)
    except CollaborateurFondsInvalide as e:
        return _re_rendre_fonds_avec_erreurs_collab(
            request,
            db,
            cote,
            formulaire,
            e.erreurs,
            nom_base,
            utilisateur,
            collaborateur_en_modification=collaborateur_id,
        )
    except CollaborateurFondsIntrouvable as e:
        raise HTTPException(status_code=404, detail="Collaborateur introuvable.") from e
    return RedirectResponse(f"/fonds/{cote}", status_code=303)


@router.post(
    "/fonds/{cote}/collaborateurs/{collaborateur_id}/supprimer",
    response_class=HTMLResponse,
    response_model=None,
)
def supprimer_collaborateur_fonds_route(
    cote: str,
    collaborateur_id: int,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    fonds = _charger_fonds_ou_404(db, cote)
    _collaborateur_fonds_appartenant(db, collaborateur_id, fonds.id)
    supprimer_collaborateur_fonds(db, collaborateur_id)
    return RedirectResponse(f"/fonds/{cote}", status_code=303)


# ---------------------------------------------------------------------------
# Suppression du fonds (V0.9.7). Même règle pour la collection libre et
# l'item (routes dans `collections.py` et `items.py`).
#
# Sécurité : double-confirmation par recopie de la cote (param `confirmer`).
# Refus si `confirmer != cote` (clic accidentel, formulaire bookmark).
# Mode lecture seule bloqué par le middleware en amont (423). Miroir refusée
# par le service `supprimer_collection_libre`. Fichier individuel non géré
# dans ce premier cut (dette V0.9.7).
# ---------------------------------------------------------------------------


@router.post(
    "/fonds/{cote}/supprimer", response_class=HTMLResponse, response_model=None
)
def supprimer_fonds_route(
    cote: str,
    confirmer: Annotated[str, Form()],
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    fonds = _charger_fonds_ou_404(db, cote)
    if confirmer != fonds.cote:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Confirmation invalide : saisir exactement « {fonds.cote} » "
                f"pour confirmer la suppression du fonds."
            ),
        )
    supprimer_fonds(db, fonds.id, execute_par=utilisateur)
    return RedirectResponse("/", status_code=303)
