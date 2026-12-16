"""Routes web — accueil (tableau de bord), recherche, liste des fonds."""

from __future__ import annotations


from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from archives_tool.api.deps import (
    get_db,
    get_nom_base,
    get_utilisateur_courant,
)
from archives_tool.api.routes._helpers import (
    contexte_base as _contexte_base,
    annee_int_ou_none as _annee_int_ou_none,
)
from archives_tool.api.services.pages.accueil import composer_dashboard
from archives_tool.api.services.fonds import (
    lister_fonds,
)
from archives_tool.api.templating import templates
from archives_tool.models import (
    EtatCatalogage,
)

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    resume = composer_dashboard(db)
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        _contexte_base(nom_base, utilisateur, resume=resume),
    )


@router.get("/recherche", response_class=HTMLResponse)
def page_recherche(
    request: Request,
    q: str = Query("", description="Requête full-text"),
    fonds_id: int | None = Query(None, description="Limite au fonds (ID)"),
    collection_id: int | None = Query(None, description="Limite à la collection (ID)"),
    types: list[str] | None = Query(
        None,
        description="Types entité (item/fonds/collection). Tous si vide.",
    ),
    # Filtres avancés (items only sauf q2 qui raffine tout).
    etat: list[str] | None = Query(None, description="Filtre par état (items)."),
    langue: list[str] | None = Query(None, description="Filtre par langue (items)."),
    type_coar: list[str] | None = Query(
        None, description="Filtre par type COAR (items)."
    ),
    annee_min: str | None = Query(None, description="Année min EDTF (items)."),
    annee_max: str | None = Query(None, description="Année max EDTF (items)."),
    q2: str = Query(
        "",
        description="Raffinement query (concaténé à q avec AND FTS5).",
    ),
    page: int = Query(1, ge=1, description="Numéro de page (1-based)."),
    page_textes: int = Query(
        1, ge=1, description="Page des résultats dans le texte des pages."
    ),
    par_page: int = Query(
        50,
        ge=10,
        le=200,
        description="Résultats par page (cap 200).",
    ),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Page de résultats de recherche full-text (Lot B V0.9.x).

    - `q` : requête utilisateur libre. Vide → page sans résultats
      (affiche juste la barre + filtres).
    - `fonds_id` / `collection_id` : scope géographique (mutuellement
      exclusifs, le `collection_id` prime si les 2 sont posés).
    - `types` : filtre les entités à inclure. Valeurs reconnues :
      `item`, `fonds`, `collection`. Casse silencieusement les
      invalides.
    - `etat` / `langue` / `type_coar` / `annee_min` / `annee_max` :
      filtres avancés items-only (les fonds/collections passent à
      travers). Validés silencieusement contre les options dynamiques
      de la base (scope-aware).
    - `q2` : raffinement de la query principale, appliqué aux 3 types
      via AND FTS5 implicite.
    - `page` / `par_page` : pagination de la liste plate triée par
      pertinence (BM25). Défaut 50/page, cap 200/page.
    """
    from archives_tool.api.services.recherche import (
        Scope,
        TypeEntite,
        calculer_options_filtres_recherche,
        parser_filtres_recherche,
        rechercher,
        rechercher_pages,
    )
    from archives_tool.models import Collection, Fonds

    # Tuple et non set : l'ordre des cases « Types » doit rester stable
    # d'un démarrage à l'autre.
    tous_types: tuple[TypeEntite, ...] = ("item", "fonds", "collection")
    types_valides: set[TypeEntite] = set(tous_types)
    types_filtres: set[TypeEntite] | None = None
    if types is not None:
        types_filtres = {t for t in types if t in types_valides} or None

    scope = Scope(
        fonds_id=fonds_id if collection_id is None else None,
        collection_id=collection_id,
    )

    # Options dynamiques scope-aware (limite aux valeurs effectivement
    # présentes dans le périmètre — un fonds en français n'affiche pas
    # « polonais » dans la liste).
    options_filtres = calculer_options_filtres_recherche(db, scope)
    filtres = parser_filtres_recherche(
        etat=etat,
        langue=langue,
        type_coar=type_coar,
        annee_min=_annee_int_ou_none(annee_min),
        annee_max=_annee_int_ou_none(annee_max),
        q_dans_resultats=q2,
        options=options_filtres,
    )

    # `rechercher` retourne ResultatsRecherche avec la page courante
    # ET les totaux exacts par type (COUNT séparé sans LIMIT — utile
    # pour le compteur principal et le calcul de nb_pages).
    res = rechercher(
        db,
        q,
        scope=scope,
        types=types_filtres,
        filtres=filtres,
        page=page,
        par_page=par_page,
    )

    # TRA-1 : le texte des pages, à part (son propre classement, sa propre
    # pagination), même portée et mêmes filtres d'items.
    pages_textes = rechercher_pages(
        db, q, scope=scope, filtres=filtres, page=page_textes
    )

    fonds_scope = None
    collection_scope = None
    if fonds_id is not None:
        fonds_scope = db.get(Fonds, fonds_id)
    if collection_id is not None:
        collection_scope = db.get(Collection, collection_id)

    return templates.TemplateResponse(
        request,
        "pages/recherche.html",
        _contexte_base(
            nom_base,
            utilisateur,
            q=q,
            resultats=res.resultats,
            total_par_type=res.total_par_type,
            total_global=res.total,
            cap_atteint=res.cap_atteint,
            page=res.page,
            par_page=res.par_page,
            nb_pages=res.nb_pages,
            premier_index=res.premier_index,
            dernier_index=res.dernier_index,
            fonds_scope=fonds_scope,
            collection_scope=collection_scope,
            types_filtres=types_filtres or set(),
            tous_types=list(tous_types),
            filtres=filtres,
            options_filtres=options_filtres,
            etats_disponibles=list(EtatCatalogage),
            pages_textes=pages_textes,
        ),
    )


@router.get("/fonds", response_class=HTMLResponse)
def liste_fonds(
    request: Request,
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Vue liste sobre des fonds (alternative au dashboard)."""
    fonds = lister_fonds(db)
    return templates.TemplateResponse(
        request,
        "pages/fonds_liste.html",
        _contexte_base(nom_base, utilisateur, fonds=fonds),
    )
