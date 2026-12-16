"""Routes web — collections : création, lecture, modification, choix
d'items, création d'items en série, suppression.

`/collection/{cote}` : si la cote correspond à un fonds existant ET aucun
`?fonds=` n'est précisé, redirige vers `/fonds/{cote}`. Le paramètre
`?fonds=COTE_FONDS` désambiguïse explicitement.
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
from archives_tool.api.services.arbre_collections import (
    options_parent,
    prefixe_nakala_racine,
)
from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    CollectionInvalide,
    FormulaireCollection,
    OperationCollectionInterdite,
    ajouter_items_a_collection,
    creer_collection_libre,
    formulaire_depuis_collection,
    items_disponibles_pour_collection,
    lire_collection_par_cote,
    modifier_collection,
    retirer_item_de_collection,
    supprimer_collection_libre,
)
from archives_tool.api.routes._helpers import (
    charger_fonds_ou_404 as _charger_fonds_ou_404,
    contexte_base as _contexte_base,
    annee_int_ou_none as _annee_int_ou_none,
)
from archives_tool.api.services.pages.collection import (
    composer_options_filtres,
    composer_page_collection,
    composer_synthese_collection,
    parser_filtres_collection,
)
from archives_tool.api.services.fonds import (
    FondsIntrouvable,
    lire_fonds_par_cote,
    lister_fonds,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.couche_nakala import champs_figes_collection
from archives_tool.api.services.items import (
    ids_rattaches_directement,
    lister_items_collection,
)
from archives_tool.api.services.preferences import charger_colonnes_actives
from archives_tool.api.services.vocabulaires import (
    PHASES_OPTIONS,
)
from archives_tool.api.templating import templates
from archives_tool.models import (
    EtatCatalogage,
    Fonds,
    PhaseChantier,
    TypeCollection,
)

router = APIRouter()


# ---------------------------------------------------------------------------
# Collection : lecture
# ---------------------------------------------------------------------------


def _resoudre_collection(db: Session, cote: str, fonds: str | None):
    """Résout la collection cible des routes `/collection/{cote}/...`
    en respectant la désambiguïsation `?fonds=`. Lève `HTTPException`
    404 si le fonds ou la collection sont introuvables."""
    fonds_id: int | None = None
    if fonds is not None:
        try:
            fonds_obj = lire_fonds_par_cote(db, fonds)
            fonds_id = fonds_obj.id
        except FondsIntrouvable as e:
            raise HTTPException(
                status_code=404, detail=f"Fonds {fonds!r} introuvable."
            ) from e
    try:
        collection = lire_collection_par_cote(db, cote, fonds_id=fonds_id)
    except CollectionIntrouvable as e:
        raise HTTPException(
            status_code=404, detail=f"Collection {cote!r} introuvable."
        ) from e
    return collection


def _refuser_si_miroir(collection) -> None:
    if collection.type_collection == TypeCollection.MIROIR.value:
        raise HTTPException(
            status_code=403,
            detail=(
                "Une collection miroir n'est pas modifiable indépendamment "
                "de son fonds."
            ),
        )


def _resoudre_collection_mutable(db: Session, cote: str, fonds: str | None):
    """Pour les routes qui mutent une collection : résout + refuse 403
    si miroir. Centralise la paire `_resoudre_collection` +
    `_refuser_si_miroir`."""
    collection = _resoudre_collection(db, cote, fonds)
    _refuser_si_miroir(collection)
    return collection


def _contexte_arbre(db: Session, fonds_obj, collection=None) -> dict:
    """Parents possibles et préfixe du titre Nakala calculé (ORG-1), pour
    la section « Place dans l'arbre » des formulaires. Sans fonds connu
    (création en mode sélecteur), la section n'est pas rendue."""
    titre_fonds = fonds_obj.titre if fonds_obj is not None else None
    fonds_id = fonds_obj.id if fonds_obj is not None else None
    return {
        "options_parent": options_parent(
            db, fonds_id=fonds_id, titre_fonds=titre_fonds, collection=collection
        ),
        "prefixe_racine": prefixe_nakala_racine(titre_fonds),
    }


def _url_collection(cote: str, fonds: str | None) -> str:
    return f"/collection/{cote}" + (f"?fonds={fonds}" if fonds else "")


# ---------------------------------------------------------------------------
# Création d'une collection libre depuis l'UI
#
# L'URL `/collections/nouvelle` (pluriel) est référencée depuis le menu
# Importer global (`menu_importer.html`) et le bouton « + Créer une
# collection libre » sur la page fonds. Le service `creer_collection_libre`
# existait depuis V0.7-alpha (UI livrée) mais la route web a disparu lors
# du refactor V0.9.0-alpha — les deux liens menaient à un 404 pendant
# longtemps. Restauration ici.
#
# Pour les transversales (collection sans fonds parent), passer par la CLI
# `archives-tool collections creer-libre` — la valeur d'usage côté UI est
# limitée et l'ajout d'une option « Aucun fonds » au selector compliquerait
# le formulaire pour un cas marginal.
# ---------------------------------------------------------------------------


@router.get(
    "/collections/nouvelle",
    response_class=HTMLResponse,
    response_model=None,
)
def page_collection_nouvelle(
    request: Request,
    fonds: str | None = Query(
        None,
        description=(
            "Cote du fonds parent. Si fournie, la libre sera rattachée à "
            "ce fonds et le champ sera verrouillé dans le formulaire. "
            "Sinon, un sélecteur listera tous les fonds existants."
        ),
    ),
    parent: str | None = Query(
        None,
        description=(
            "Cote d'une collection du fonds imposé, présélectionnée comme "
            "parent (lien « + Sous-collection » de la page collection)."
        ),
    ),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Formulaire de création d'une collection libre."""
    fonds_locked = None
    if fonds is not None:
        try:
            fonds_locked = lire_fonds_par_cote(db, fonds)
        except FondsIntrouvable as e:
            raise HTTPException(status_code=404, detail=str(e)) from e

    # Liste tous les fonds pour le sélecteur si pas de fonds pré-imposé.
    tous_fonds = lister_fonds(db) if fonds_locked is None else []

    parent_id = None
    if fonds_locked is not None and parent:
        try:
            parent_id = lire_collection_par_cote(
                db, parent, fonds_id=fonds_locked.id
            ).id
        except CollectionIntrouvable:
            parent_id = None
    formulaire = FormulaireCollection(
        fonds_id=fonds_locked.id if fonds_locked else None,
        parent_id=parent_id,
    )
    return templates.TemplateResponse(
        request,
        "pages/collection_nouvelle.html",
        _contexte_base(
            nom_base,
            utilisateur,
            fonds_locked=fonds_locked,
            tous_fonds=tous_fonds,
            formulaire=formulaire,
            erreurs={},
            phases=list(PhaseChantier),
            **_contexte_arbre(db, fonds_locked),
        ),
    )


@router.post(
    "/collections/nouvelle",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_collection_nouvelle(
    request: Request,
    formulaire: Annotated[FormulaireCollection, Form()],
    fonds: str | None = Query(
        None,
        description=(
            "Cote du fonds locked depuis l'arrivée GET. Sert à reproduire "
            "le mode (locked vs sélecteur) en cas d'erreur de validation. "
            "Absent = mode sélecteur (l'utilisateur peut re-choisir le "
            "fonds au prochain submit)."
        ),
    ),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse | RedirectResponse:
    """Crée la collection libre et redirige vers sa page lecture.

    Erreurs de validation (cote / titre vide, cote en collision) : 400
    avec le formulaire ré-affiché et les erreurs surlignées. Le mode
    (locked vs sélecteur) est porté par `?fonds=<cote>` sur l'URL de
    soumission — sans ça, un utilisateur venu en mode sélecteur qui se
    trompe de cote se retrouverait bloqué sur le fonds qu'il a choisi.
    """
    try:
        col = creer_collection_libre(db, formulaire, cree_par=utilisateur)
    except CollectionInvalide as e:
        # Mode locked (?fonds=X) → on relit X depuis la base. Mode
        # sélecteur (pas de query) → on liste tous les fonds, l'utilisateur
        # peut changer son rattachement avant de resoumettre.
        fonds_locked = None
        if fonds is not None:
            try:
                fonds_locked = lire_fonds_par_cote(db, fonds)
            except FondsIntrouvable:
                # Mode locked sur un fonds qui aurait disparu entre-temps :
                # on retombe en mode sélecteur plutôt que 404 brutal.
                fonds_locked = None
        tous_fonds = lister_fonds(db) if fonds_locked is None else []
        return templates.TemplateResponse(
            request,
            "pages/collection_nouvelle.html",
            _contexte_base(
                nom_base,
                utilisateur,
                fonds_locked=fonds_locked,
                tous_fonds=tous_fonds,
                formulaire=formulaire,
                erreurs=e.erreurs,
                phases=list(PhaseChantier),
                **_contexte_arbre(db, fonds_locked),
            ),
            status_code=400,
        )

    # Redirige vers la lecture de la collection créée. ?fonds=... pour
    # désambiguïser si la cote pourrait coïncider avec d'autres.
    fonds_query = col.fonds.cote if col.fonds else None
    return RedirectResponse(_url_collection(col.cote, fonds_query), status_code=303)


@router.get("/collection/{cote}", response_class=HTMLResponse, response_model=None)
def page_collection(
    cote: str,
    request: Request,
    fonds: str | None = Query(
        None, description="Cote du fonds pour désambiguïser une cote partagée."
    ),
    page: int = Query(1, ge=1),
    par_page: int = Query(50, ge=10, le=200),
    tri: str | None = Query(None),
    ordre: str = Query("asc"),
    etat: list[str] | None = Query(
        None,
        description=(
            "Filtre par état. Accepte les clés répétées "
            "(`?etat=brouillon&etat=valide`, format envoyé par les "
            "`<select multiple>`) et la CSV (`?etat=brouillon,valide`)."
        ),
    ),
    langue: list[str] | None = Query(
        None, description="Filtre par langue (mêmes formats que `etat`)."
    ),
    type_coar: list[str] | None = Query(
        None, description="Filtre par type COAR (mêmes formats que `etat`)."
    ),
    etiquette: list[str] | None = Query(
        None, description="Filtre par étiquette (id ; mêmes formats que `etat`)."
    ),
    # `str | None` plutot que `int | None` : le drawer Filtrer soumet
    # `annee_de=&annee_a=` quand les champs sont vides, ce que la
    # validation int rejette en 422. On parse + filtre les valeurs
    # invalides en silence (coherent avec `parser_filtres_collection`
    # qui ignore les filtres hors options).
    annee_de: str | None = Query(None),
    annee_a: str | None = Query(None),
    q: str = Query(
        "",
        description=(
            "Termes à surligner — propagé depuis la page de recherche "
            "via le filtre `surligner_q`."
        ),
    ),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse | RedirectResponse:
    """Affiche une collection avec items + contexte fonds parent (ou
    fonds représentés si transversale)."""
    if fonds is None:
        fonds_meme_cote = db.scalar(select(Fonds).where(Fonds.cote == cote))
        if fonds_meme_cote is not None:
            return RedirectResponse(f"/fonds/{cote}", status_code=303)

    collection = _resoudre_collection(db, cote, fonds)
    est_htmx = request.headers.get("HX-Request") == "true"
    # Sur un swap HTMX (tri / pagination), seul le tableau est re-rendu : on
    # ne calcule QUE les options de filtres (assez pour valider/appliquer les
    # filtres portés en query string) — pas le contexte de page complet
    # (répartition, traçabilité, fonds, synthèse) qui serait jeté.
    detail = None
    synthese = None
    if est_htmx:
        options = composer_options_filtres(db, collection)
    else:
        detail = composer_page_collection(db, collection)
        options = detail.options_filtres
        synthese = composer_synthese_collection(db, collection, fonds_query=fonds)
    filtres = parser_filtres_collection(
        etat=etat,
        langue=langue,
        type_coar=type_coar,
        annee_de=_annee_int_ou_none(annee_de),
        annee_a=_annee_int_ou_none(annee_a),
        options=options,
        etiquette=etiquette,
    )
    listage = lister_items_collection(
        db,
        collection.id,
        tri=tri,
        ordre=ordre if ordre in ("asc", "desc") else "asc",
        page=page,
        par_page=par_page,
        etats=filtres.etats,
        langues=filtres.langues,
        types_coar=filtres.types_coar,
        annee_de=filtres.annee_de,
        annee_a=filtres.annee_a,
        etiquettes=filtres.etiquettes,
    )
    resolu = charger_colonnes_actives(db, utilisateur, collection.id, "items")
    # Items de la page rattachés directement : les autres viennent d'une
    # sous-collection et ne se retirent pas d'ici (ORG-1).
    ids_directs = ids_rattaches_directement(
        db, collection.id, [i.id for i in listage.items]
    )
    # HTMX swap (tri colonne, pagination) : on ne renvoie que le partial
    # du tableau, pas la page entiere. Sinon HTMX injecte la page complete
    # dans #tableau-items et tout s'imbrique.
    if est_htmx:
        return templates.TemplateResponse(
            request,
            "partials/collection_items.html",
            _contexte_base(
                nom_base,
                utilisateur,
                items=listage,
                cote=collection.cote,
                colonnes_actives=resolu.actives,
                collection_id=collection.id,
                fonds_query=fonds,
                filtres=filtres,
                ids_directs=ids_directs,
            ),
        )
    # Premier item de la collection (cote ASC) pour le bouton « Mode
    # consultation » du header. Transversale : pas de fonds parent
    # → liseuse pas applicable (la liseuse exige un fonds dans l'URL).
    consultation_url: str | None = None
    if collection.fonds_id is not None and listage.items:
        # On a déjà la 1ère page d'items via `listage` — autant la
        # réutiliser plutôt qu'une requête de plus.
        premier = min(listage.items, key=lambda i: i.cote)
        fonds_obj = db.scalar(select(Fonds.cote).where(Fonds.id == collection.fonds_id))
        if fonds_obj:
            consultation_url = f"/lire/{fonds_obj}/{premier.cote}"

    return templates.TemplateResponse(
        request,
        "pages/collection_lecture.html",
        _contexte_base(
            nom_base,
            utilisateur,
            detail=detail,
            synthese=synthese,
            listage=listage,
            colonnes_actives=resolu.actives,
            fonds_query=fonds,
            filtres=filtres,
            etats_disponibles=list(EtatCatalogage),
            consultation_url=consultation_url,
            q_surligne=q,
            phases_options=PHASES_OPTIONS,
            ids_directs=ids_directs,
        ),
    )


# ---------------------------------------------------------------------------
# Collection : édition (libres uniquement)
# ---------------------------------------------------------------------------


@router.get(
    "/collection/{cote}/modifier",
    response_class=HTMLResponse,
)
def page_collection_modifier(
    cote: str,
    request: Request,
    fonds: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    collection = _resoudre_collection_mutable(db, cote, fonds)
    formulaire = formulaire_depuis_collection(collection)
    return templates.TemplateResponse(
        request,
        "pages/collection_modifier.html",
        _contexte_base(
            nom_base,
            utilisateur,
            collection=collection,
            formulaire=formulaire,
            erreurs={},
            fonds_query=fonds,
            phases=list(PhaseChantier),
            champs_figes=champs_figes_collection(collection),
            **_contexte_arbre(db, collection.fonds, collection),
        ),
    )


@router.post(
    "/collection/{cote}/modifier",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_collection_modifier(
    cote: str,
    request: Request,
    formulaire: Annotated[FormulaireCollection, Form()],
    fonds: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse | RedirectResponse:
    collection = _resoudre_collection_mutable(db, cote, fonds)
    # La cote est verrouillée : on impose la valeur du chemin.
    formulaire.cote = collection.cote
    # `fonds_id` est immuable côté UI (cf. décision V0.9.0-alpha.1).
    formulaire.fonds_id = collection.fonds_id
    try:
        modifier_collection(db, collection.id, formulaire, modifie_par=utilisateur)
    except ConflitVersion as e:
        formulaire.version = collection.version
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
            "pages/collection_modifier.html",
            _contexte_base(
                nom_base,
                utilisateur,
                collection=collection,
                formulaire=formulaire,
                erreurs={
                    "_version": (
                        f"Cette collection a été modifiée entre-temps "
                        f"({detail}). Vérifiez les valeurs et resoumettez "
                        "si vous souhaitez écraser."
                    )
                },
                fonds_query=fonds,
                phases=list(PhaseChantier),
                champs_figes=champs_figes_collection(collection),
                **_contexte_arbre(db, collection.fonds, collection),
            ),
            status_code=409,
        )
    except CollectionInvalide as e:
        return templates.TemplateResponse(
            request,
            "pages/collection_modifier.html",
            _contexte_base(
                nom_base,
                utilisateur,
                collection=collection,
                formulaire=formulaire,
                erreurs=e.erreurs,
                fonds_query=fonds,
                phases=list(PhaseChantier),
                champs_figes=champs_figes_collection(collection),
                **_contexte_arbre(db, collection.fonds, collection),
            ),
            status_code=400,
        )
    return RedirectResponse(_url_collection(cote, fonds), status_code=303)


# ---------------------------------------------------------------------------
# Collection : items picker + ajout + retrait
# ---------------------------------------------------------------------------


@router.get(
    "/collection/{cote}/items/picker",
    response_class=HTMLResponse,
)
def page_picker_items(
    cote: str,
    request: Request,
    fonds: str | None = Query(None),
    fonds_filter: str | None = Query(
        None, description="Cote d'un fonds pour restreindre les candidats."
    ),
    recherche: str | None = Query(None),
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Page de sélection d'items à ajouter à une collection libre."""
    collection = _resoudre_collection_mutable(db, cote, fonds)

    # Détermine le filtre fonds par défaut : si la collection est
    # rattachée et qu'aucun filtre n'est explicite, on propose les
    # items du fonds parent. On charge le `Fonds` au plus une fois.
    fonds_filter_obj: Fonds | None = None
    if fonds_filter:
        try:
            fonds_filter_obj = lire_fonds_par_cote(db, fonds_filter)
        except FondsIntrouvable as e:
            raise HTTPException(
                status_code=404,
                detail=f"Fonds {fonds_filter!r} introuvable.",
            ) from e
    elif collection.fonds_id is not None:
        fonds_filter_obj = db.get(Fonds, collection.fonds_id)

    disponibles = items_disponibles_pour_collection(
        db,
        collection.id,
        fonds_id=fonds_filter_obj.id if fonds_filter_obj else None,
        recherche=recherche,
        page=page,
    )
    return templates.TemplateResponse(
        request,
        "pages/items_picker.html",
        _contexte_base(
            nom_base,
            utilisateur,
            collection=collection,
            disponibles=disponibles,
            fonds_options=lister_fonds(db),
            fonds_filter=fonds_filter,
            fonds_filter_effectif=fonds_filter_obj,
            recherche=recherche or "",
            fonds_query=fonds,
        ),
    )


@router.post(
    "/collection/{cote}/items",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_ajouter_items(
    cote: str,
    request: Request,
    item_ids: Annotated[list[int], Form()] = [],  # noqa: B006 — FastAPI lit Form() à chaque requête.
    fonds: str | None = Query(None),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    """Ajoute la sélection (multi-id) à la collection. Idempotent."""
    collection = _resoudre_collection_mutable(db, cote, fonds)
    ajouter_items_a_collection(db, collection.id, item_ids, ajoute_par=utilisateur)
    return RedirectResponse(_url_collection(cote, fonds), status_code=303)


@router.post(
    "/collection/{cote}/items/{item_id}/retirer",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_retirer_item(
    cote: str,
    item_id: int,
    fonds: str | None = Query(None),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Retire un item de la collection. Idempotent. Permis sur miroir
    aussi (l'item reste dans le fonds, invariant 7)."""
    collection = _resoudre_collection(db, cote, fonds)
    retirer_item_de_collection(db, item_id, collection.id)
    return RedirectResponse(_url_collection(cote, fonds), status_code=303)


# ---------------------------------------------------------------------------
# Collection : creation en serie d'items (V0.9.7)
# ---------------------------------------------------------------------------


@router.get(
    "/collection/{cote}/items/serie",
    response_class=HTMLResponse,
)
def page_serie_items_formulaire(
    cote: str,
    request: Request,
    fonds: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Formulaire de creation en serie d'items dans une collection.

    Accepte miroir et libre rattachee (transversale refusee : il
    faudrait choisir un fonds explicite — flux a part).
    """
    collection = _resoudre_collection(db, cote, fonds)
    if collection.fonds_id is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "Creation en serie indisponible sur les transversales "
                "(necessite un fonds explicite). Creer dans une collection "
                "rattachee a un fonds et ajouter manuellement a la "
                "transversale."
            ),
        )
    fonds_obj = db.get(Fonds, collection.fonds_id)
    return templates.TemplateResponse(
        request,
        "pages/items_serie.html",
        _contexte_base(
            nom_base,
            utilisateur,
            collection=collection,
            fonds=fonds_obj,
            fonds_query=fonds,
            etats_disponibles=list(EtatCatalogage),
            erreurs={},
            valeurs={},
        ),
    )


@router.post(
    "/collection/{cote}/items/serie",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_serie_items(
    cote: str,
    request: Request,
    pattern_cote: Annotated[str, Form()],
    de_n: Annotated[int, Form()],
    a_n: Annotated[int, Form()],
    titre_template: Annotated[str, Form()] = "",
    etat: Annotated[str, Form()] = "brouillon",
    type_coar: Annotated[str, Form()] = "",
    langue: Annotated[str, Form()] = "",
    ignorer_existants: Annotated[bool, Form()] = False,
    fonds: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse | RedirectResponse:
    """Crée une serie d'items via le formulaire. Redirige vers la
    collection si succes, re-rend le form avec erreurs sinon."""
    from archives_tool.api.services.items import (
        ItemInvalide,
        creer_items_en_serie,
    )

    collection = _resoudre_collection(db, cote, fonds)
    if collection.fonds_id is None:
        raise HTTPException(
            status_code=400,
            detail="Creation en serie indisponible sur les transversales.",
        )
    fonds_obj = db.get(Fonds, collection.fonds_id)
    # On choisit la miroir comme cible defaut si la collection courante
    # est la miroir, sinon la libre courante. Le service rattachera
    # automatiquement a la miroir (invariant 6) si on cible une libre.
    cible_id = collection.id

    valeurs = {
        "pattern_cote": pattern_cote,
        "de_n": de_n,
        "a_n": a_n,
        "titre_template": titre_template,
        "etat": etat,
        "type_coar": type_coar,
        "langue": langue,
        "ignorer_existants": ignorer_existants,
    }

    try:
        rapport = creer_items_en_serie(
            db,
            fonds_id=fonds_obj.id,
            pattern_cote=pattern_cote,
            de_n=de_n,
            a_n=a_n,
            titre_template=titre_template,
            collection_id=cible_id,
            etat=etat,
            type_coar=type_coar or None,
            langue=langue or None,
            ignorer_existants=ignorer_existants,
            cree_par=utilisateur,
        )
    except ItemInvalide as e:
        return templates.TemplateResponse(
            request,
            "pages/items_serie.html",
            _contexte_base(
                nom_base,
                utilisateur,
                collection=collection,
                fonds=fonds_obj,
                fonds_query=fonds,
                etats_disponibles=list(EtatCatalogage),
                erreurs=e.erreurs,
                valeurs=valeurs,
            ),
            status_code=400,
        )

    # Succes : redirige vers la collection avec un flash dans la query
    # string (lu par le template).
    url = _url_collection(cote, fonds)
    sep = "&" if "?" in url else "?"
    flash = f"{sep}serie_crees={rapport.nb_crees}&serie_ignores={rapport.nb_ignores}"
    return RedirectResponse(url + flash, status_code=303)


@router.post(
    "/collection/{cote}/supprimer", response_class=HTMLResponse, response_model=None
)
def supprimer_collection_route(
    cote: str,
    confirmer: Annotated[str, Form()],
    fonds: str | None = None,
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    fonds_id: int | None = None
    if fonds is not None:
        fonds_obj = _charger_fonds_ou_404(db, fonds)
        fonds_id = fonds_obj.id
    try:
        col = lire_collection_par_cote(db, cote, fonds_id=fonds_id)
    except CollectionIntrouvable as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except OperationCollectionInterdite as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if confirmer != col.cote:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Confirmation invalide : saisir exactement « {col.cote} » "
                f"pour confirmer la suppression de la collection."
            ),
        )
    # Capture le fonds parent avant la suppression (la relation sera
    # invalidée après commit).
    fonds_parent_cote = col.fonds.cote if col.fonds is not None else None
    try:
        supprimer_collection_libre(db, col.id, execute_par=utilisateur)
    except OperationCollectionInterdite as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    if fonds_parent_cote is not None:
        return RedirectResponse(f"/fonds/{fonds_parent_cote}", status_code=303)
    return RedirectResponse("/", status_code=303)
