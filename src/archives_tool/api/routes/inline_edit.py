"""Édition en ligne d'un champ : item (cartouche), collection, fonds.

Tout est rendu par le serveur (htmx 4, REF-3) : l'éditeur (GET
`…/champ/<cle>/editer`, avec la version lue en base à l'ouverture), la
valeur en lecture (GET `…/champ/<cle>`, bouton Annuler) et le résultat
d'un enregistrement (POST `…/champ/<cle>`) :
- 200 + valeur rendue par la même macro que la page ;
- 200 sans écriture si la valeur est inchangée ;
- 422 + l'éditeur avec la saisie et le motif du refus ;
- 409 + fragment de conflit si la version est périmée ;
- 403 si le champ n'est pas éditable en ligne, 423 en lecture seule.

Item — whitelist stricte (cf. `CHAMPS_ITEM_EDITABLES_INLINE`). Restent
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

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from archives_tool.api.deps import (
    est_lecture_seule,
    get_db,
    get_utilisateur_courant,
)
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
from archives_tool.api.services.couche_nakala import (
    CHAMPS_COLLECTION_NAKALA,
    est_champ_nakala,
)
from archives_tool.api.services.pages.champs_editables import (
    CHAMPS_COLLECTION_EDITABLES_INLINE,
    CHAMPS_FONDS_EDITABLES_INLINE,
    CHAMPS_ITEM_EDITABLES_INLINE,
)
from archives_tool.api.services.pages.item import (
    ChampMetadonnee,
    composer_metadonnees_par_section,
)
from archives_tool.api.services.suggestions import (
    champ_suggestible,
    suggerer_valeurs,
)
from archives_tool.api.services.vocabulaires import resoudre_vocabulaire
from archives_tool.api.services.items import (
    ItemInvalide,
    formulaire_depuis_item,
    modifier_item,
)
from archives_tool.api.templating import templates, url_champ, url_champ_item

router = APIRouter()


# --- Item : cartouche de la fiche ----------------------------------------
#
# La valeur relue est rendue par la même macro que le cartouche, plus les
# échanges hors cible (badge d'état, année dérivée).


def _motif_non_editable(item, field: str) -> str:
    if item.nakala_en_lecture_seule and est_champ_nakala(field):
        return (
            f"Champ {field!r} en lecture seule : la clé Nakala n'a pas le droit "
            "de modifier cette donnée."
        )
    return f"Champ {field!r} non éditable inline."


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
    return _rendre_formulaire(
        request,
        champ,
        url_champ_item(item.cote, fonds)(champ.cle),
        valeur,
        version,
        erreurs=erreurs,
        status_code=status_code,
    )


def _rendre_formulaire(
    request: Request,
    champ: ChampMetadonnee,
    url: str,
    valeur: str,
    version: int,
    *,
    suggestions: list[str] | None = None,
    erreurs: dict | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """L'éditeur d'un champ (`url` : POST d'enregistrement et GET de
    lecture, le même chemin)."""
    return templates.TemplateResponse(
        request,
        "partials/inline_htmx_editeur.html",
        {
            "champ": champ,
            "url_post": url,
            "url_lecture": url,
            "valeur": valeur,
            "version": version,
            "suggestions": suggestions or [],
            "erreurs": erreurs,
        },
        status_code=status_code,
    )


def _refuser_en_lecture_seule() -> None:
    if est_lecture_seule():
        raise HTTPException(
            status_code=423, detail="Mode lecture seule : édition désactivée."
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
    _refuser_en_lecture_seule()
    item, _fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    champ = _champ_cartouche(db, item, field)
    if champ is None or not champ.editable:
        raise HTTPException(status_code=403, detail=_motif_non_editable(item, field))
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
    """Modifie un seul champ de l'item (contrat : docstring du module)."""
    item, _fonds_obj = resoudre_item_ou_404(db, cote, fonds)

    # Un `field` est valide soit via la whitelist DC core, soit via les
    # ChampPersonnalise actifs des collections de l'item (hors
    # liste_multiple). On distingue les deux pour router l'écriture
    # (setattr vs metadonnees).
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
    champ = _champ_cartouche(db, item, field)
    if champ is None:
        raise HTTPException(
            status_code=403, detail=f"Champ {field!r} non éditable inline."
        )
    if not champ.editable:
        raise HTTPException(status_code=403, detail=_motif_non_editable(item, field))

    # Valeur inchangée : on referme l'éditeur sans écrire (pas de version
    # incrémentée pour un simple clic hors du champ).
    if (champ.valeur or "") == valeur:
        return _rendre_lecture(request, db, item, field, fonds)

    # `formulaire_depuis_item` copie `item.metadonnees` : on modifie cette
    # copie sans écraser les autres clés.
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
        return _rendre_conflit(request, e, "l'item")
    except ItemInvalide as e:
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
    return _rendre_lecture(request, db, item_modifie, field, fonds, oob=True)


def _rendre_conflit(request: Request, exc: ConflitVersion, nom: str) -> HTMLResponse:
    """409 : la fiche a changé depuis l'ouverture de l'éditeur."""
    return templates.TemplateResponse(
        request,
        "partials/inline_htmx_conflit.html",
        {"exc": exc, "nom": nom},
        status_code=409,
    )


# --- Collection et fonds : bandeaux et synthèses --------------------------
#
# Une seule mécanique pour les deux entités : `_Entite` dit comment lire,
# pré-remplir et modifier chacune. Les valeurs sont des attributs plats
# (pas de champs personnalisés ici).

#: Champs saisis sur plusieurs lignes.
_CHAMPS_MULTILIGNES = frozenset(
    {"description", "description_publique", "description_interne"}
)

_LIBELLES_CHAMPS: dict[str, str] = {
    "titre": "Titre",
    "description": "Description",
    "description_publique": "Description publique",
    "description_interne": "Description interne",
    "phase": "Phase",
    "date_debut": "Date de début",
    "date_fin": "Date de fin",
    "responsable_archives": "Responsable des archives",
    "personnalite_associee": "Personnalité associée",
    "doi_nakala": "DOI Nakala",
}


@dataclass(frozen=True)
class _Entite:
    nom: str  # "collection" / "fonds" : segment d'URL et type de suggestion
    article: str  # pour les messages : « la collection », « le fonds »
    champs: frozenset[str]
    formulaire_depuis: Callable[[Any], Any]
    modifier: Callable[..., Any]
    invalide: type[Exception]


_COLLECTION = _Entite(
    "collection",
    "la collection",
    CHAMPS_COLLECTION_EDITABLES_INLINE,
    formulaire_depuis_collection,
    modifier_collection,
    CollectionInvalide,
)
_FONDS = _Entite(
    "fonds",
    "le fonds",
    CHAMPS_FONDS_EDITABLES_INLINE,
    formulaire_depuis_fonds,
    modifier_fonds,
    FondsInvalide,
)


def _lire_collection(db: Session, cote: str, fonds: str | None):
    """`fonds` désambiguïse une cote partagée (une miroir a la cote de son
    fonds) ; absent pour une collection transversale, de cote unique."""
    fonds_id: int | None = None
    if fonds:
        try:
            fonds_id = lire_fonds_par_cote(db, fonds).id
        except FondsIntrouvable:
            raise HTTPException(status_code=404, detail=f"Fonds {fonds!r} introuvable.")
    try:
        return lire_collection_par_cote(db, cote, fonds_id=fonds_id)
    except CollectionIntrouvable:
        raise HTTPException(status_code=404, detail=f"Collection {cote!r} introuvable")


def _lire_fonds(db: Session, cote: str):
    try:
        return lire_fonds_par_cote(db, cote)
    except FondsIntrouvable:
        raise HTTPException(status_code=404, detail=f"Fonds {cote!r} introuvable")


def _verifier_champ(entite: _Entite, field: str) -> None:
    if field not in entite.champs:
        raise HTTPException(
            status_code=403, detail=f"Champ {field!r} non éditable inline."
        )


def _verifier_couche_collection(col, field: str) -> None:
    """403 sur la couche Nakala d'une collection en lecture seule (ORG-1)."""
    if col.nakala_en_lecture_seule and field in CHAMPS_COLLECTION_NAKALA:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Champ {field!r} en lecture seule : la clé Nakala n'a pas le "
                "droit de modifier cette collection."
            ),
        )


def _valeur(obj, field: str) -> str:
    return getattr(obj, field, None) or ""


def _champ_entite(field: str) -> ChampMetadonnee:
    """Description du champ pour l'éditeur : type de saisie et options."""
    options, _libelle = resoudre_vocabulaire(field, None)
    return ChampMetadonnee(
        cle=field,
        libelle=_LIBELLES_CHAMPS.get(field, field),
        valeur=None,
        type_donnee="multiligne" if field in _CHAMPS_MULTILIGNES else "texte",
        options=options,
    )


def _editeur_entite(
    request: Request,
    db: Session,
    entite: _Entite,
    urls: Callable[..., str],
    field: str,
    valeur: str,
    version: int,
    *,
    erreurs: dict | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    champ = _champ_entite(field)
    # Aide à la saisie sur les champs libres récurrents : valeurs déjà
    # saisies, proposées par un <datalist> rendu ici (plus d'appel JSON).
    suggestions = (
        suggerer_valeurs(db, type_entite=entite.nom, champ=field)
        if champ_suggestible(entite.nom, field) and not champ.options
        else None
    )
    return _rendre_formulaire(
        request,
        champ,
        urls(field),
        valeur,
        version,
        suggestions=suggestions,
        erreurs=erreurs,
        status_code=status_code,
    )


def _lecture_entite(
    request: Request, urls: Callable[..., str], field: str, obj
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "partials/inline_htmx_lecture_entite.html",
        {
            "field": field,
            "valeur": getattr(obj, field, None),
            "url_editer": urls(field, "/editer"),
        },
    )


def _enregistrer_entite(
    request: Request,
    db: Session,
    entite: _Entite,
    obj,
    urls: Callable[..., str],
    field: str,
    valeur: str,
    version: int,
    utilisateur: str,
) -> HTMLResponse:
    if _valeur(obj, field) == valeur:
        return _lecture_entite(request, urls, field, obj)
    # Sur une miroir aussi : seuls des champs documentaires sont dans la
    # whitelist, les champs structurants (cote, fonds) passent par la page
    # Modifier.
    formulaire = entite.formulaire_depuis(obj)
    formulaire.version = version
    setattr(formulaire, field, valeur)
    try:
        modifie = entite.modifier(db, obj.id, formulaire, modifie_par=utilisateur)
    except ConflitVersion as e:
        return _rendre_conflit(request, e, entite.article)
    except entite.invalide as e:
        db.rollback()
        return _editeur_entite(
            request,
            db,
            entite,
            urls,
            field,
            valeur,
            version,
            erreurs=e.erreurs,
            status_code=422,
        )
    return _lecture_entite(request, urls, field, modifie)


@router.get(
    "/collection/{cote}/champ/{field}/editer",
    response_class=HTMLResponse,
    response_model=None,
)
def ouvrir_editeur_collection(
    cote: str,
    field: str,
    request: Request,
    fonds: Annotated[str | None, Query()] = None,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _refuser_en_lecture_seule()
    _verifier_champ(_COLLECTION, field)
    col = _lire_collection(db, cote, fonds)
    _verifier_couche_collection(col, field)
    urls = url_champ("collection", col.cote, fonds)
    return _editeur_entite(
        request, db, _COLLECTION, urls, field, _valeur(col, field), col.version
    )


@router.get(
    "/collection/{cote}/champ/{field}",
    response_class=HTMLResponse,
    response_model=None,
)
def lire_champ_collection(
    cote: str,
    field: str,
    request: Request,
    fonds: Annotated[str | None, Query()] = None,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _verifier_champ(_COLLECTION, field)
    col = _lire_collection(db, cote, fonds)
    urls = url_champ("collection", col.cote, fonds)
    return _lecture_entite(request, urls, field, col)


@router.post(
    "/collection/{cote}/champ/{field}",
    response_class=HTMLResponse,
    response_model=None,
)
def soumettre_edition_inline_collection(
    cote: str,
    field: str,
    request: Request,
    version: Annotated[int, Form(...)],
    fonds: Annotated[str | None, Query()] = None,
    valeur: Annotated[str, Form()] = "",
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Modifie un champ d'une collection (contrat : docstring du module)."""
    _verifier_champ(_COLLECTION, field)
    col = _lire_collection(db, cote, fonds)
    _verifier_couche_collection(col, field)
    urls = url_champ("collection", col.cote, fonds)
    return _enregistrer_entite(
        request, db, _COLLECTION, col, urls, field, valeur, version, utilisateur
    )


@router.get(
    "/fonds/{cote}/champ/{field}/editer",
    response_class=HTMLResponse,
    response_model=None,
)
def ouvrir_editeur_fonds(
    cote: str,
    field: str,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _refuser_en_lecture_seule()
    _verifier_champ(_FONDS, field)
    fonds = _lire_fonds(db, cote)
    urls = url_champ("fonds", fonds.cote)
    return _editeur_entite(
        request, db, _FONDS, urls, field, _valeur(fonds, field), fonds.version
    )


@router.get(
    "/fonds/{cote}/champ/{field}",
    response_class=HTMLResponse,
    response_model=None,
)
def lire_champ_fonds(
    cote: str,
    field: str,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    _verifier_champ(_FONDS, field)
    fonds = _lire_fonds(db, cote)
    return _lecture_entite(request, url_champ("fonds", fonds.cote), field, fonds)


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
    """Modifie un champ d'un fonds (contrat : docstring du module ;
    `Fonds.cote` est unique, pas de `?fonds=`)."""
    _verifier_champ(_FONDS, field)
    fonds = _lire_fonds(db, cote)
    urls = url_champ("fonds", fonds.cote)
    return _enregistrer_entite(
        request, db, _FONDS, fonds, urls, field, valeur, version, utilisateur
    )
