"""Édition inline d'un champ item (cartouche métadonnées).

Whitelist stricte (cf. `CHAMPS_ITEM_EDITABLES_INLINE`). Restent
exclus et gérés par la page `/item/{cote}/modifier` complète :
- `cote` : touche aux chemins fichiers (renommage)
- `fonds_id` : immuable (suppression + recréation pour déplacer)
- `version` : purement technique (verrou optimiste)
- champs personnalisés JSON : nécessitent une UI dédiée
  (vocabulaires, listes)

`etat_catalogage` est inclus dans l'inline depuis V0.9.3 — workflow
de vérification en série (cf. dashboard.CHAMPS_ITEM_EDITABLES_INLINE).
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from archives_tool.api.deps import (
    est_lecture_seule,
    get_db,
    get_utilisateur_courant,
)
from archives_tool.api.erreurs_htmx import est_requete_htmx
from archives_tool.api.routes._helpers import resoudre_item_ou_404
from archives_tool.api.services.champs_personnalises import (
    lister_champs_actifs_pour_item,
)
from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    CollectionInvalide,
    formulaire_depuis_collection,
    lire_collection_par_cote,
    modifier_collection,
)
from archives_tool.api.services.fonds import (
    FondsIntrouvable,
    FondsInvalide,
    formulaire_depuis_fonds,
    lire_fonds_par_cote,
    modifier_fonds,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.dashboard import (
    CHAMPS_COLLECTION_EDITABLES_INLINE,
    CHAMPS_FONDS_EDITABLES_INLINE,
    CHAMPS_ITEM_EDITABLES_INLINE,
    ChampMetadonnee,
    composer_metadonnees_par_section,
)
from archives_tool.api.services.vocabulaires import resoudre_vocabulaire
from archives_tool.api.services.vocabulaires_db import (
    options_depuis_vocabulaire,
)
from archives_tool.api.services.items import (
    ItemInvalide,
    formulaire_depuis_item,
    modifier_item,
)
from archives_tool.api.templating import templates, url_champ_item

router = APIRouter()


# --- Édition inline de l'item rendue côté serveur (htmx 4, REF-3) -----------
#
# Le cartouche de la fiche item n'utilise plus `inline_edit.js` : le
# double-clic demande l'éditeur au serveur (GET …/editer), qui le rend avec
# la version FRAÎCHE de l'item ; l'enregistrement (POST, branche HTMX)
# renvoie la valeur rendue par la même macro que le cartouche, plus les
# échanges hors cible (badge d'état, année dérivée). Collection et fonds
# passent encore par `inline_edit.js` (REF-3, lot 3).


def _champ_cartouche(db: Session, item, field: str) -> ChampMetadonnee | None:
    """La ligne du cartouche pour `field`, telle que le composeur la rend."""
    sections = composer_metadonnees_par_section(
        item, lister_champs_actifs_pour_item(db, item.id)
    )
    for champs in sections.values():
        for champ in champs:
            if champ.cle == field:
                return champ
    return None


def _rendre_lecture(
    request: Request, db: Session, item, field: str, fonds: str, oob: bool = False
) -> HTMLResponse:
    champ = _champ_cartouche(db, item, field)
    if champ is None:
        raise HTTPException(status_code=404, detail=f"Champ {field!r} introuvable.")
    url = url_champ_item(item.cote, fonds)
    contexte: dict[str, object] = {
        "champ": champ,
        "url_editer": url(field, "/editer"),
        "promouvoir_url": (
            f"/item/{quote(item.cote, safe='')}/promouvoir-cle"
            f"?fonds={quote(fonds, safe='')}"
        ),
        "oob_etat": item.etat_catalogage
        if oob and field == "etat_catalogage"
        else None,
        "oob_annee": _champ_cartouche(db, item, "annee")
        if oob and field == "date"
        else None,
    }
    return templates.TemplateResponse(
        request, "partials/inline_htmx_lecture.html", contexte
    )


def _rendre_editeur(
    request: Request,
    item,
    champ: ChampMetadonnee,
    fonds: str,
    valeur: str,
    version: int,
    erreurs: dict | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    url = url_champ_item(item.cote, fonds)
    return templates.TemplateResponse(
        request,
        "partials/inline_htmx_editeur.html",
        {
            "champ": champ,
            "url_post": url(champ.cle),
            "url_lecture": url(champ.cle),
            "valeur": valeur,
            "version": version,
            "erreurs": erreurs,
        },
        status_code=status_code,
    )


@router.get(
    "/item/{cote}/champ/{field}/editer",
    response_class=HTMLResponse,
    response_model=None,
)
def ouvrir_editeur_inline(
    cote: str,
    field: str,
    request: Request,
    fonds: Annotated[str, Query(...)],
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Éditeur d'un champ, rendu serveur avec la version fraîche de l'item."""
    if est_lecture_seule():
        raise HTTPException(
            status_code=423, detail="Mode lecture seule : édition désactivée."
        )
    item, _fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    champ = _champ_cartouche(db, item, field)
    if champ is None or not champ.editable:
        raise HTTPException(
            status_code=403, detail=f"Champ {field!r} non éditable inline."
        )
    return _rendre_editeur(
        request, item, champ, fonds, champ.valeur or "", item.version
    )


@router.get(
    "/item/{cote}/champ/{field}", response_class=HTMLResponse, response_model=None
)
def lire_champ_inline(
    cote: str,
    field: str,
    request: Request,
    fonds: Annotated[str, Query(...)],
    db: Session = Depends(get_db),
) -> HTMLResponse:
    """Valeur en lecture (bouton Annuler de l'éditeur)."""
    item, _fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    return _rendre_lecture(request, db, item, field, fonds)


@router.post(
    "/item/{cote}/champ/{field}",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_edition_inline(
    cote: str,
    field: str,
    request: Request,
    fonds: Annotated[str, Query(...)],
    version: Annotated[int, Form(...)],
    valeur: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Modifie un seul champ. Retourne :
    - 200 + fragment HTML pour swap dans `[data-value]` ;
    - 409 + fragment d'erreur si la version est périmée ;
    - 400 + fragment d'erreur si la valeur est invalide ;
    - 403 si le champ n'est pas dans la whitelist.
    """
    item, _fonds_obj = resoudre_item_ou_404(db, cote, fonds)

    # V0.9.4 inline-edit-champs-perso : un `field` est valide soit
    # via la whitelist DC core, soit via les ChampPersonnalise actifs
    # des collections de l'item. On distingue les deux pour router
    # l'ecriture (setattr vs metadonnees) et la resolution de
    # libelle humain (OPTIONS_PAR_CHAMP hardcoded vs vocab DB).
    champ_perso = None
    if field not in CHAMPS_ITEM_EDITABLES_INLINE:
        for c in lister_champs_actifs_pour_item(db, item.id):
            if c.cle == field and c.type != "liste_multiple":
                champ_perso = c
                break
        if champ_perso is None:
            raise HTTPException(
                status_code=403, detail=f"Champ {field!r} non éditable inline."
            )

    # `formulaire_depuis_item` initialise deja
    # `formulaire.metadonnees = dict(item.metadonnees)` -> on modifie
    # cette copie sans craindre d'ecraser les autres cles (cf. fix
    # bug observe sur PF-002 dans /modifier — preservation).
    htmx = est_requete_htmx(request)
    if htmx:
        champ = _champ_cartouche(db, item, field)
        # Valeur inchangée : on referme l'éditeur sans écrire (pas de
        # version incrémentée pour un simple clic hors du champ).
        if champ is not None and (champ.valeur or "") == valeur:
            return _rendre_lecture(request, db, item, field, fonds)

    formulaire = formulaire_depuis_item(item)
    formulaire.version = version
    if champ_perso is None:
        setattr(formulaire, field, valeur)
    elif valeur:
        formulaire.metadonnees[field] = valeur
    else:
        formulaire.metadonnees.pop(field, None)

    try:
        item_modifie = modifier_item(db, item.id, formulaire, modifie_par=utilisateur)
    except ConflitVersion as e:
        return templates.TemplateResponse(
            request,
            "partials/inline_htmx_conflit.html"
            if htmx
            else "partials/inline_edit_conflit.html",
            {"field": field, "exc": e, "valeur": valeur},
            status_code=409,
        )
    except ItemInvalide as e:
        if htmx and champ is not None:
            # 422 : l'éditeur revient avec la saisie et le motif du refus.
            db.rollback()
            return _rendre_editeur(
                request,
                item,
                champ,
                fonds,
                valeur,
                version,
                erreurs=e.erreurs,
                status_code=422,
            )
        return templates.TemplateResponse(
            request,
            "partials/inline_edit_erreur.html",
            {"field": field, "erreurs": e.erreurs, "valeur": valeur},
            status_code=400,
        )

    if htmx:
        return _rendre_lecture(request, db, item_modifie, field, fonds, oob=True)

    # Pour les champs à vocabulaire, on renvoie le libellé humain
    # (« Texte » plutôt que l'URI COAR) avec la valeur brute stockée
    # dans `data-edit-raw` pour que la prochaine édition pré-remplisse
    # correctement le <select>.
    if champ_perso is None:
        valeur_brute = getattr(item_modifie, field, None)
        options, valeur_affichee = resoudre_vocabulaire(field, valeur_brute)
    else:
        # Champ perso : valeur dans metadonnees, vocab via DB.
        valeur_brute = (item_modifie.metadonnees or {}).get(field)
        options = None
        valeur_affichee = valeur_brute
        if champ_perso.vocabulaire is not None:
            options = options_depuis_vocabulaire(champ_perso.vocabulaire)
            for code, libelle in options:
                if code == valeur_brute:
                    valeur_affichee = libelle
                    break
    contexte: dict[str, object] = {
        "entity": item_modifie,
        "field": field,
        "valeur_brute": valeur_brute,
        "valeur_affichee": valeur_affichee,
        "vocabulaire": options is not None,
    }
    # V0.9.8 : `annee` est dérivée de `date` à l'enregistrement (champ
    # lecture seule dans le cartouche). Quand on édite la date inline,
    # on renvoie l'année recalculée pour qu'`inline_edit.js` repeigne la
    # cellule sans reload — sinon l'affichage reste figé sur l'ancienne.
    if field == "date" and champ_perso is None:
        contexte["annee_apres"] = item_modifie.annee
    return templates.TemplateResponse(
        request,
        "partials/inline_edit_valeur.html",
        contexte,
    )


@router.post(
    "/collection/{cote}/champ/{field}",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_edition_inline_collection(
    cote: str,
    field: str,
    request: Request,
    fonds: Annotated[str | None, Query()] = None,
    version: Annotated[int, Form(...)] = 0,
    valeur: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Modifie un seul champ d'une Collection. Symétrique de la route
    item ci-dessus.

    `fonds` désambiguïse une cote partagée avec un fonds (cas
    courant : miroir et son fonds parent ont la même cote). `None`
    autorisé pour les collections libres transversales — la cote y
    est unique.

    Refuse les champs hors :data:`CHAMPS_COLLECTION_EDITABLES_INLINE`
    (cote / fonds_id / type_collection passent par la page Modifier).
    """
    if field not in CHAMPS_COLLECTION_EDITABLES_INLINE:
        raise HTTPException(
            status_code=403, detail=f"Champ {field!r} non éditable inline."
        )

    # Empty string from JS (transversale sans fonds) → None pour le
    # lookup par cote. Cohérent avec parser_filtres_collection qui
    # ignore les fonds vides.
    fonds_id: int | None = None
    if fonds:
        try:
            fonds_obj = lire_fonds_par_cote(db, fonds)
            fonds_id = fonds_obj.id
        except FondsIntrouvable:
            raise HTTPException(status_code=404, detail=f"Fonds {fonds!r} introuvable.")
    try:
        collection = lire_collection_par_cote(db, cote, fonds_id=fonds_id)
    except CollectionIntrouvable:
        raise HTTPException(status_code=404, detail=f"Collection {cote!r} introuvable")

    # Le formulaire de modification ne s'applique pas aux miroirs sur
    # les champs structurants (cote, fonds_id). Mais sur les champs
    # documentaires (titre, description, phase…) c'est légitime — la
    # miroir reflète bien le fonds, on doit pouvoir éditer son titre
    # sans toucher au fonds parent.
    formulaire = formulaire_depuis_collection(collection)
    formulaire.version = version
    # `setattr` direct : tous les champs whitelist sont des attributs
    # plats du formulaire (pas de chemin `metadonnees.<k>` comme pour
    # les items à champs personnalisés).
    setattr(formulaire, field, valeur)

    try:
        collection_modifiee = modifier_collection(
            db, collection.id, formulaire, modifie_par=utilisateur
        )
    except ConflitVersion as e:
        return templates.TemplateResponse(
            request,
            "partials/inline_edit_conflit.html",
            {"field": field, "exc": e, "valeur": valeur},
            status_code=409,
        )
    except CollectionInvalide as e:
        return templates.TemplateResponse(
            request,
            "partials/inline_edit_erreur.html",
            {"field": field, "erreurs": e.erreurs, "valeur": valeur},
            status_code=400,
        )

    valeur_brute = getattr(collection_modifiee, field, None)
    options, valeur_affichee = resoudre_vocabulaire(field, valeur_brute)

    return templates.TemplateResponse(
        request,
        "partials/inline_edit_valeur.html",
        {
            "entity": collection_modifiee,
            "field": field,
            "valeur_brute": valeur_brute,
            "valeur_affichee": valeur_affichee,
            "vocabulaire": options is not None,
        },
    )


@router.post(
    "/fonds/{cote}/champ/{field}",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_edition_inline_fonds(
    cote: str,
    field: str,
    request: Request,
    version: Annotated[int, Form(...)],
    valeur: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Modifie un seul champ d'un Fonds. Symétrique de la route
    collection ci-dessus (sans `?fonds=` désambiguïsation puisque
    `Fonds.cote` est unique globalement).

    Refuse les champs hors :data:`CHAMPS_FONDS_EDITABLES_INLINE`
    (cote / version passent par la page Modifier).
    """
    if field not in CHAMPS_FONDS_EDITABLES_INLINE:
        raise HTTPException(
            status_code=403, detail=f"Champ {field!r} non éditable inline."
        )

    try:
        fonds = lire_fonds_par_cote(db, cote)
    except FondsIntrouvable:
        raise HTTPException(status_code=404, detail=f"Fonds {cote!r} introuvable")

    formulaire = formulaire_depuis_fonds(fonds)
    formulaire.version = version
    setattr(formulaire, field, valeur)

    try:
        fonds_modifie = modifier_fonds(
            db, fonds.id, formulaire, modifie_par=utilisateur
        )
    except ConflitVersion as e:
        return templates.TemplateResponse(
            request,
            "partials/inline_edit_conflit.html",
            {"field": field, "exc": e, "valeur": valeur},
            status_code=409,
        )
    except FondsInvalide as e:
        return templates.TemplateResponse(
            request,
            "partials/inline_edit_erreur.html",
            {"field": field, "erreurs": e.erreurs, "valeur": valeur},
            status_code=400,
        )

    valeur_brute = getattr(fonds_modifie, field, None)
    options, valeur_affichee = resoudre_vocabulaire(field, valeur_brute)

    return templates.TemplateResponse(
        request,
        "partials/inline_edit_valeur.html",
        {
            "entity": fonds_modifie,
            "field": field,
            "valeur_brute": valeur_brute,
            "valeur_affichee": valeur_affichee,
            "vocabulaire": options is not None,
        },
    )
