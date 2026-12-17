"""Routes web — index de personnes (TRA-1, lot Index).

- `GET /personnes` : l'index (toute la base, un fonds ou une collection,
  sous-collections comprises ; filtrable par rôle et par type de pièce),
  avec l'export en tableur et en annotations W3C `identifying` (`.json`).
- `GET /personnes/{id}` : la page d'une personne (fiche, variantes, liens,
  doublons probables, mur de ses pièces, filtrable) ; `POST` : sa fiche, ses
  variantes, ses liens, une fusion, sa suppression.
- `GET /item/{cote}/index` : l'index d'un item (en arbre), la saisie à la
  main, le complément d'une pièce, les créateurs Nakala proposés, ses
  annexes à importer.
- `GET|POST /item/{cote}/index/pieces/{id}/emplacements/{id}/zone` : tracer
  la zone d'une pièce sur une image (lot 3) ; `…/zone/supprimer` la retire.
- `GET|POST /item/{cote}/index/import` : aperçu puis écriture d'un import.
- `GET /index/lots`, `POST /index/lots/{id}/annuler` : les lots.

Couche ColleC : rien n'est poussé vers Nakala. Les écritures sont bloquées
423 en lecture seule de l'instance (middleware).
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from archives_tool.api.deps import (
    get_config,
    get_db,
    get_nom_base,
    get_utilisateur_courant,
)
from archives_tool.api.routes._helpers import (
    charger_fonds_ou_404,
    contexte_base,
    resoudre_item_ou_404,
)
from archives_tool.api.services._erreurs import EntiteIntrouvable, FormulaireInvalide
from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    lire_collection_par_cote,
)
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.index_import import (
    LIBELLES_VERDICT,
    ProfilIndex,
    ProfilIndexInvalide,
    Source,
    Verdict,
    annexes_de,
    appliquer,
    ecrire_table_roles,
    forme_par_defaut,
    intitules_ours,
    lire_entetes,
    ouvrir_source,
    planifier,
    profil_depuis_formulaire,
    proposer_colonnes,
)
from archives_tool.api.services.index_parcours import (
    mur_de_personne,
    roles_et_types_de_personne,
)
from archives_tool.api.services.index_personnes import (
    FormulairePersonne,
    OperationIndexInterdite,
    PersonneIntrouvable,
    ajouter_variante,
    annuler_lot,
    delier,
    effet_suppression,
    fusionner,
    liens_de,
    lier,
    lot_par_id,
    modifier_personne,
    personne_par_id,
    rapprocher,
    suggestions,
    supprimer_personne,
    supprimer_variante,
)
from archives_tool.api.services.index_pieces import (
    VOCAB_ROLES,
    VOCAB_TYPES,
    FiltreIndex,
    ParticipationInvalide,
    SaisieParticipation,
    SaisiePiece,
    TYPE_ITEM_ENTIER,
    ajouter_emplacement,
    ajouter_participation,
    ajouter_participation_a_piece,
    createurs_proposes,
    index_de_item,
    index_perimetre,
    libelles,
    lignes_export,
    lister_lots,
    modifier_piece,
    piece_de_item,
    retirer_emplacement,
    roles_et_types,
    supprimer_participation,
)
from archives_tool.api.services.index_zones import (
    ZoneInvalide,
    collection_identifying,
    est_zonable,
    retirer_zone,
    tracer_zone,
)
from archives_tool.api.services.texte_extraction import BinaireIndisponible
from archives_tool.api.templating import templates
from archives_tool.config import ConfigLocale
from archives_tool.exporters.index_personnes import ecrire_index
from archives_tool.importers.lecteur_tableur import LectureTableurErreur
from archives_tool.models import (
    LIBELLES_CERTITUDE,
    LIBELLES_GENRE_VARIANTE,
    Certitude,
    Fichier,
    GenrePersonne,
    GenreVariante,
    fichiers_pour_liseuse,
)

router = APIRouter()


def _acces(config: ConfigLocale):  # noqa: ANN202
    # Un seul point de remplacement pour les tests : celui des routes du texte.
    from archives_tool.api.routes import texte as routes_texte

    return routes_texte.acces_binaires(config)


# ---------------------------------------------------------------------------
# Index et export
# ---------------------------------------------------------------------------


def _perimetre(db: Session, fonds: str | None, collection: str | None):  # noqa: ANN202
    fonds_obj = charger_fonds_ou_404(db, fonds) if fonds else None
    col = None
    if collection:
        try:
            col = lire_collection_par_cote(
                db, collection, fonds_id=fonds_obj.id if fonds_obj else None
            )
        except CollectionIntrouvable as e:
            raise HTTPException(
                404, detail=f"Collection {collection!r} introuvable."
            ) from e
    return fonds_obj, col


def _filtre(role: str | None, type_piece: str | None) -> FiltreIndex:
    return FiltreIndex(role=role or None, type_piece=type_piece or None)


@router.get("/personnes", response_class=HTMLResponse)
def index_personnes(
    request: Request,
    fonds: str | None = Query(None),
    collection: str | None = Query(None),
    q: str | None = Query(None),
    role: str | None = Query(None),
    type: str | None = Query(None),
    suppression: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    fonds_obj, col = _perimetre(db, fonds, collection)
    perimetre = {
        "fonds_id": fonds_obj.id if fonds_obj else None,
        "collection_id": col.id if col else None,
    }
    filtre = _filtre(role, type)
    entrees = index_perimetre(db, **perimetre, recherche=q, filtre=filtre)
    roles_presents, types_presents = roles_et_types(db, **perimetre)
    filtres = {k: v for k, v in (("fonds", fonds), ("collection", collection)) if v}
    lot = None
    if suppression:
        try:
            lot = lot_par_id(db, suppression)
        except EntiteIntrouvable:
            lot = None
    return templates.TemplateResponse(
        request,
        "pages/personnes.html",
        contexte_base(
            nom_base,
            utilisateur,
            entrees=entrees,
            fonds=fonds_obj,
            collection=col,
            q=q or "",
            filtre=filtre,
            roles_presents=roles_presents,
            types_presents=types_presents,
            filtres=urlencode(filtres),
            filtres_export=urlencode({**filtres, **filtre.params()}),
            lot_suppression=lot,
        ),
    )


@router.get("/personnes/export.{format}")
def exporter_index(
    format: str,
    request: Request,
    fonds: str | None = Query(None),
    collection: str | None = Query(None),
    role: str | None = Query(None),
    type: str | None = Query(None),
    db: Session = Depends(get_db),
) -> Response:
    if format not in ("csv", "xlsx", "json"):
        raise HTTPException(404, detail="Format d'export inconnu (csv, xlsx ou json).")
    fonds_obj, col = _perimetre(db, fonds, collection)
    nom = f"index-personnes{'-' + fonds if fonds else ''}{'-' + collection if collection else ''}"
    if format == "json":
        # Les participations sur une zone, en annotations W3C `identifying`.
        contenu_w3c = collection_identifying(
            db,
            nom=nom,
            fonds_id=fonds_obj.id if fonds_obj else None,
            collection_id=col.id if col else None,
            filtre=_filtre(role, type),
            base_url=str(request.base_url).rstrip("/"),
        )
        return Response(
            json.dumps(contenu_w3c, ensure_ascii=False, indent=2),
            media_type="application/ld+json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{nom}.json"'},
        )
    lignes = lignes_export(
        db,
        fonds_id=fonds_obj.id if fonds_obj else None,
        collection_id=col.id if col else None,
        filtre=_filtre(role, type),
    )
    with tempfile.TemporaryDirectory() as dossier:
        chemin = Path(dossier) / f"{nom}.{format}"
        ecrire_index(lignes, chemin)
        contenu = chemin.read_bytes()
    types = {
        "csv": "text/csv; charset=utf-8",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
    return Response(
        contenu,
        media_type=types[format],
        headers={"Content-Disposition": f'attachment; filename="{nom}.{format}"'},
    )


# ---------------------------------------------------------------------------
# Page d'une personne
# ---------------------------------------------------------------------------


def _personne_ou_404(db: Session, personne_id: int):  # noqa: ANN202
    try:
        return personne_par_id(db, personne_id)
    except PersonneIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e


def _vers_personne(personne_id: int, **params: str) -> RedirectResponse:
    suite = f"?{urlencode(params)}" if params else ""
    return RedirectResponse(f"/personnes/{personne_id}{suite}", status_code=303)


@router.get("/personnes/{personne_id}", response_class=HTMLResponse)
def page_personne(
    personne_id: int,
    request: Request,
    fusion: str | None = Query(None),
    erreur: str | None = Query(None),
    role: str | None = Query(None),
    type: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    personne = _personne_ou_404(db, personne_id)
    lot = None
    if fusion:
        try:
            lot = lot_par_id(db, fusion)
        except EntiteIntrouvable:
            lot = None
    filtre = _filtre(role, type)
    roles_presents, types_presents = roles_et_types_de_personne(db, personne)
    return templates.TemplateResponse(
        request,
        "pages/personne.html",
        contexte_base(
            nom_base,
            utilisateur,
            personne=personne,
            mur=mur_de_personne(db, personne, filtre),
            filtre=filtre,
            roles_presents=roles_presents,
            types_presents=types_presents,
            effet=effet_suppression(db, personne),
            liens=liens_de(db, personne),
            suggestions=suggestions(db, personne),
            genres_variante=LIBELLES_GENRE_VARIANTE,
            GenrePersonne=GenrePersonne,
            lot_fusion=lot,
            erreur=erreur,
        ),
    )


@router.post("/personnes/{personne_id}")
def modifier_fiche_personne(
    personne_id: int,
    forme_retenue: str = Form(...),
    genre: str = Form(GenrePersonne.PERSONNE.value),
    naissance: str = Form(""),
    mort: str = Form(""),
    notes: str = Form(""),
    uri_idref: str = Form(""),
    uri_bnf: str = Form(""),
    uri_viaf: str = Form(""),
    uri_wikidata: str = Form(""),
    liens: str = Form(""),
    version: int = Form(...),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    personne = _personne_ou_404(db, personne_id)
    try:
        formulaire = FormulairePersonne(
            forme_retenue=forme_retenue,
            genre=genre,
            naissance=naissance,
            mort=mort,
            notes=notes,
            uri_idref=uri_idref,
            uri_bnf=uri_bnf,
            uri_viaf=uri_viaf,
            uri_wikidata=uri_wikidata,
            liens=liens,
        )
        modifier_personne(
            db, personne, formulaire, version_attendue=version, utilisateur=utilisateur
        )
    except ConflitVersion as e:
        db.rollback()
        raise HTTPException(409, detail=str(e)) from e
    except (ValueError, FormulaireInvalide, OperationIndexInterdite) as e:
        db.rollback()
        return _vers_personne(personne_id, erreur=_message(e))
    db.commit()
    return _vers_personne(personne_id)


def _message(exc: Exception) -> str:
    erreurs = getattr(exc, "errors", None)
    if callable(erreurs):
        return "; ".join(str(x["msg"]).removeprefix("Value error, ") for x in erreurs())
    return str(exc)


@router.post("/personnes/{personne_id}/variantes")
def ajouter_variante_personne(
    personne_id: int,
    forme: str = Form(...),
    genre: str = Form(GenreVariante.GRAPHIE.value),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    personne = _personne_ou_404(db, personne_id)
    if genre not in {g.value for g in GenreVariante}:
        raise HTTPException(400, detail=f"Genre de variante inconnu : {genre}.")
    try:
        ajouter_variante(db, personne, forme, genre=genre)
    except OperationIndexInterdite as e:
        db.rollback()
        return _vers_personne(personne_id, erreur=str(e))
    db.commit()
    return _vers_personne(personne_id)


@router.post("/personnes/{personne_id}/variantes/{variante_id}/supprimer")
def supprimer_variante_personne(
    personne_id: int, variante_id: int, db: Session = Depends(get_db)
) -> RedirectResponse:
    personne = _personne_ou_404(db, personne_id)
    try:
        supprimer_variante(db, personne, variante_id)
    except PersonneIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    db.commit()
    return _vers_personne(personne_id)


@router.post("/personnes/{personne_id}/liens")
def lier_personne(
    personne_id: int,
    membre: str = Form(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """La personne est le pseudonyme (collectif) de `membre`, une personne
    de l'index désignée par une de ses formes."""
    personne = _personne_ou_404(db, personne_id)
    r = rapprocher(db, membre)
    if r.personne is None:
        motif = "ambigu" if r.ambigus else "inconnu de l'index"
        return _vers_personne(personne_id, erreur=f"« {membre} » : nom {motif}.")
    try:
        lier(db, personne, r.personne)
    except OperationIndexInterdite as e:
        db.rollback()
        return _vers_personne(personne_id, erreur=str(e))
    db.commit()
    return _vers_personne(personne_id)


@router.post("/personnes/{personne_id}/liens/{lien_id}/supprimer")
def delier_personne(
    personne_id: int, lien_id: int, db: Session = Depends(get_db)
) -> RedirectResponse:
    personne = _personne_ou_404(db, personne_id)
    try:
        delier(db, personne, lien_id)
    except PersonneIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    db.commit()
    return _vers_personne(personne_id)


@router.post("/personnes/{personne_id}/fusionner")
def fusionner_personne(
    personne_id: int,
    autre_id: int | None = Form(None),
    autre: str = Form(""),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    """L'autre personne (par son id, ou par une de ses formes) devient une
    variante de celle-ci. Annulable depuis le bandeau ou la page des lots."""
    garder = _personne_ou_404(db, personne_id)
    if autre_id is None:
        r = rapprocher(db, autre)
        if r.personne is None:
            motif = "ambigu" if r.ambigus else "inconnu de l'index"
            return _vers_personne(personne_id, erreur=f"« {autre} » : nom {motif}.")
        absorber = r.personne
    else:
        absorber = _personne_ou_404(db, autre_id)
    try:
        lot = fusionner(db, garder, absorber, utilisateur=utilisateur)
    except OperationIndexInterdite as e:
        db.rollback()
        return _vers_personne(personne_id, erreur=str(e))
    db.commit()
    return _vers_personne(personne_id, fusion=lot.id)


@router.post("/personnes/{personne_id}/supprimer")
def supprimer_personne_route(
    personne_id: int,
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    """La personne part avec ses participations ; annulable depuis le
    bandeau de l'index ou la page des lots."""
    personne = _personne_ou_404(db, personne_id)
    try:
        lot = supprimer_personne(db, personne, utilisateur=utilisateur)
    except OperationIndexInterdite as e:
        db.rollback()
        return _vers_personne(personne_id, erreur=str(e))
    db.commit()
    return RedirectResponse(f"/personnes?suppression={lot.id}", status_code=303)


# ---------------------------------------------------------------------------
# Index d'un item
# ---------------------------------------------------------------------------


def _vers_index_item(cote: str, fonds: str, **params: str) -> RedirectResponse:
    suite = urlencode({"fonds": fonds, **params})
    return RedirectResponse(f"/item/{cote}/index?{suite}", status_code=303)


@router.get("/item/{cote}/index", response_class=HTMLResponse)
def index_item(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    erreur: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    tous = ProfilIndex(forme="ours", annexe="*")
    pieces = index_de_item(db, item)
    pages = fichiers_pour_liseuse(item.fichiers)
    return templates.TemplateResponse(
        request,
        "pages/item_index.html",
        contexte_base(
            nom_base,
            utilisateur,
            item=item,
            fonds=fonds_obj,
            pieces=pieces,
            # Emplacements sur une image : une zone peut s'y tracer (lot 3).
            zones_possibles={
                e.id for pi in pieces for e in pi.emplacements if est_zonable(e)
            },
            createurs=createurs_proposes(db, item),
            annexes=annexes_de(item, tous),
            pages=pages,
            # Un PDF dans la séquence : ses pages se choisissent (lot 3 bis).
            pages_pdf=any(f.nom_fichier.lower().endswith(".pdf") for f in pages),
            roles=sorted(libelles(db, VOCAB_ROLES).values()),
            types=sorted(libelles(db, VOCAB_TYPES).values()),
            certitudes=LIBELLES_CERTITUDE,
            type_item_entier=TYPE_ITEM_ENTIER,
            erreur=erreur,
        ),
    )


@router.post("/item/{cote}/index/participations")
def ajouter_participation_item(
    cote: str,
    fonds: str = Query(...),
    nom: str = Form(...),
    role: str = Form(...),
    type_piece: str = Form(TYPE_ITEM_ENTIER),
    certitude: str = Form(Certitude.ATTRIBUEE.value),
    fichier_id: str = Form(""),
    page: str = Form(""),
    page_imprimee: str = Form(""),
    titre: str = Form(""),
    partie_de: str = Form(""),
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    fid = _entier(fichier_id)
    try:
        saisie = SaisieParticipation(
            nom=nom,
            role=role,
            type_piece=type_piece or TYPE_ITEM_ENTIER,
            certitude=_certitude(certitude),
            fichier_id=fid,
            page=_page_du_fichier(db, fid, page, config),
            page_imprimee=page_imprimee,
            titre=titre,
            partie_de_id=_entier(partie_de),
        )
        ajouter_participation(db, item, saisie, utilisateur=utilisateur)
    except ParticipationInvalide as e:
        db.rollback()
        return _vers_index_item(cote, fonds, erreur=str(e))
    db.commit()
    return _vers_index_item(cote, fonds)


def _entier(valeur: str) -> int | None:
    return int(valeur) if valeur.strip().isdigit() else None


def _page_du_fichier(
    db: Session, fichier_id: int | None, page: str, config: ConfigLocale
) -> int:
    """La page d'un emplacement : 1 pour une image ; pour un PDF, la page
    saisie (TRA-1, lot 3 bis), vérifiée contre le nombre de pages du PDF
    quand son binaire est accessible (il se télécharge alors dans le cache)."""
    from archives_tool.api.routes.pages_pdf import acces_pages
    from archives_tool.api.services.pages_pdf import (
        PageHorsDocument,
        est_pdf,
        infos_page,
    )

    fichier = db.get(Fichier, fichier_id) if fichier_id is not None else None
    if fichier is None or not est_pdf(fichier.nom_fichier):
        return 1
    numero = _entier(page) or 1
    try:
        infos_page(fichier, numero, acces_pages(config))
    except PageHorsDocument as exc:
        raise ParticipationInvalide(
            f"Pas de page {numero} dans {fichier.nom_fichier} : {exc}."
        ) from exc
    except Exception:  # noqa: BLE001 — binaire inaccessible : on ne peut vérifier
        pass
    return numero


def _certitude(valeur: str) -> Certitude:
    if valeur not in {c.value for c in Certitude}:
        raise HTTPException(400, detail=f"Certitude inconnue : {valeur}.")
    return Certitude(valeur)


def _piece_ou_404(db: Session, item, piece_id: int):  # noqa: ANN001, ANN202
    try:
        return piece_de_item(db, item, piece_id)
    except EntiteIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e


@router.post("/item/{cote}/index/pieces/{piece_id}")
def modifier_piece_item(
    cote: str,
    piece_id: int,
    fonds: str = Query(...),
    type_piece: str = Form(...),
    titre: str = Form(""),
    partie_de: str = Form(""),
    version: int = Form(...),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    """Type, titre et pièce parente d'une pièce."""
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    piece = _piece_ou_404(db, item, piece_id)
    saisie = SaisiePiece(
        type_piece=type_piece, titre=titre, partie_de_id=_entier(partie_de)
    )
    try:
        modifier_piece(
            db, piece, saisie, version_attendue=version, utilisateur=utilisateur
        )
    except ConflitVersion as e:
        db.rollback()
        raise HTTPException(409, detail=str(e)) from e
    except ParticipationInvalide as e:
        db.rollback()
        return _vers_index_item(cote, fonds, erreur=str(e))
    db.commit()
    return _vers_index_item(cote, fonds)


@router.post("/item/{cote}/index/pieces/{piece_id}/participations")
def ajouter_participation_piece(
    cote: str,
    piece_id: int,
    fonds: str = Query(...),
    nom: str = Form(...),
    role: str = Form(...),
    certitude: str = Form(Certitude.ATTRIBUEE.value),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    """Une personne de plus sur une pièce existante."""
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    piece = _piece_ou_404(db, item, piece_id)
    saisie = SaisieParticipation(nom=nom, role=role, certitude=_certitude(certitude))
    try:
        ajouter_participation_a_piece(db, piece, saisie, utilisateur=utilisateur)
    except ParticipationInvalide as e:
        db.rollback()
        return _vers_index_item(cote, fonds, erreur=str(e))
    db.commit()
    return _vers_index_item(cote, fonds)


@router.post("/item/{cote}/index/pieces/{piece_id}/emplacements")
def ajouter_emplacement_piece(
    cote: str,
    piece_id: int,
    fonds: str = Query(...),
    fichier_id: str = Form(...),
    page: str = Form(""),
    page_imprimee: str = Form(""),
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
) -> RedirectResponse:
    """Une image (ou une page de PDF) de plus pour une pièce (un article sur
    plusieurs pages)."""
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    piece = _piece_ou_404(db, item, piece_id)
    fid = _entier(fichier_id)
    if fid is None:
        return _vers_index_item(cote, fonds, erreur="Choisir une image.")
    try:
        numero = _page_du_fichier(db, fid, page, config)
        ajouter_emplacement(db, piece, fid, page=numero, page_imprimee=page_imprimee)
    except ParticipationInvalide as e:
        db.rollback()
        return _vers_index_item(cote, fonds, erreur=str(e))
    db.commit()
    return _vers_index_item(cote, fonds)


@router.post(
    "/item/{cote}/index/pieces/{piece_id}/emplacements/{emplacement_id}/supprimer"
)
def retirer_emplacement_piece(
    cote: str,
    piece_id: int,
    emplacement_id: int,
    fonds: str = Query(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    piece = _piece_ou_404(db, item, piece_id)
    try:
        retirer_emplacement(db, piece, emplacement_id)
    except EntiteIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    db.commit()
    return _vers_index_item(cote, fonds)


def _emplacement_ou_404(piece, emplacement_id: int):  # noqa: ANN001, ANN202
    for e in piece.emplacements:
        if e.id == emplacement_id:
            return e
    raise HTTPException(404, detail=f"Emplacement {emplacement_id} introuvable.")


_ZONE = "/item/{cote}/index/pieces/{piece_id}/emplacements/{emplacement_id}/zone"


@router.get(_ZONE, response_class=HTMLResponse)
def page_zone_emplacement(
    cote: str,
    piece_id: int,
    emplacement_id: int,
    request: Request,
    fonds: str = Query(...),
    erreur: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Tracer (ou retracer) la zone d'une pièce sur une de ses images, ou
    sur une page de PDF rendue en image (lot 3 bis)."""
    from archives_tool.api.services.annotations import serialiser_w3c
    from archives_tool.api.services.pages.item import _resume_fichier

    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    piece = _piece_ou_404(db, item, piece_id)
    emplacement = _emplacement_ou_404(piece, emplacement_id)
    if not est_zonable(emplacement):
        raise HTTPException(
            400,
            detail="Une zone se trace sur une image ou une page de PDF.",
        )
    zone = emplacement.annotation
    return templates.TemplateResponse(
        request,
        "pages/item_index_zone.html",
        contexte_base(
            nom_base,
            utilisateur,
            item=item,
            fonds=fonds_obj,
            piece=piece,
            participations=sorted(piece.participations, key=lambda p: p.id),
            roles=libelles(db, VOCAB_ROLES),
            type_piece=libelles(db, VOCAB_TYPES).get(piece.type, piece.type),
            emplacement=emplacement,
            fichier=_resume_fichier(emplacement.fichier),
            zone=serialiser_w3c(zone) if zone else None,
            erreur=erreur,
        ),
    )


@router.post(_ZONE)
def enregistrer_zone_emplacement(
    cote: str,
    piece_id: int,
    emplacement_id: int,
    fonds: str = Query(...),
    selecteur: str = Form(""),
    selecteur_type: str = Form("fragment"),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    piece = _piece_ou_404(db, item, piece_id)
    emplacement = _emplacement_ou_404(piece, emplacement_id)
    try:
        tracer_zone(db, emplacement, selecteur, selecteur_type, utilisateur=utilisateur)
    except ZoneInvalide as e:
        db.rollback()
        suite = urlencode({"fonds": fonds, "erreur": str(e)})
        return RedirectResponse(
            f"/item/{cote}/index/pieces/{piece_id}/emplacements/{emplacement_id}"
            f"/zone?{suite}",
            status_code=303,
        )
    db.commit()
    return _vers_index_item(cote, fonds)


@router.post(_ZONE + "/supprimer")
def retirer_zone_emplacement(
    cote: str,
    piece_id: int,
    emplacement_id: int,
    fonds: str = Query(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """L'emplacement redésigne l'image entière."""
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    piece = _piece_ou_404(db, item, piece_id)
    retirer_zone(db, _emplacement_ou_404(piece, emplacement_id))
    db.commit()
    return _vers_index_item(cote, fonds)


@router.post("/item/{cote}/index/participations/{participation_id}/supprimer")
def supprimer_participation_item(
    cote: str,
    participation_id: int,
    fonds: str = Query(...),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    item, _ = resoudre_item_ou_404(db, cote, fonds)
    try:
        supprimer_participation(db, item, participation_id)
    except EntiteIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    db.commit()
    return _vers_index_item(cote, fonds)


# ---------------------------------------------------------------------------
# Import d'une annexe
# ---------------------------------------------------------------------------


def _annexe_ou_404(item, annexe_id: int) -> Fichier:  # noqa: ANN001
    tous = ProfilIndex(forme="ours", annexe="*")
    for f in annexes_de(item, tous):
        if f.id == annexe_id:
            return f
    raise HTTPException(404, detail=f"Annexe {annexe_id} introuvable dans l'item.")


def _contexte_import(
    db: Session,
    item,
    annexe: Fichier,
    valeurs: dict[str, str],
    config: ConfigLocale,  # noqa: ANN001
) -> dict[str, object]:
    """Lit l'annexe, propose les colonnes (ou les intitulés d'un ours),
    construit le profil et calcule l'aperçu quand il est complet."""
    forme = valeurs.get("forme") or forme_par_defaut(annexe.nom_fichier)
    valeurs = {**valeurs, "forme": forme}
    source = Source(nom=annexe.nom_fichier, item=item, fichier=annexe)
    acces = _acces(config)
    entetes: list[str] = []
    intitules: list[str] = []
    erreur_lecture = None
    try:
        with ouvrir_source(source, acces) as chemin:
            if forme == "ours":
                cles = [
                    c.strip()
                    for c in (valeurs.get("cles") or "Créateur, Contributeur").split(
                        ","
                    )
                ]
                intitules = intitules_ours(chemin, cles)
            else:
                entetes = lire_entetes(
                    chemin, annexe.nom_fichier, valeurs.get("feuille") or None
                )
    except (BinaireIndisponible, LectureTableurErreur, OSError) as e:
        erreur_lecture = str(e)
    # Premier passage pour cette forme : aucun de ses champs propres n'a été
    # soumis (changer de forme repropose les colonnes de la nouvelle).
    propre = {
        "tableau": "colonne_personne",
        "ours": "cles",
        "personnes": "colonne_forme",
    }
    premier_passage = propre[forme] not in valeurs
    if premier_passage:
        valeurs = {**proposer_colonnes(entetes, forme), **valeurs}
        if forme == "tableau" and "colonne_role" not in valeurs:
            valeurs.setdefault("role", "Dessin")
    valeurs.setdefault("roles", ecrire_table_roles({}, intitules))
    plan = profil = None
    erreur_profil = None
    if not premier_passage and erreur_lecture is None:
        try:
            profil = profil_depuis_formulaire(valeurs)
        except ProfilIndexInvalide as e:
            erreur_profil = str(e)
        if profil is not None:
            plan = planifier(db, profil, [source], acces)
    return {
        "annexe": annexe,
        "valeurs": valeurs,
        "entetes": entetes,
        "intitules": intitules,
        "erreur_lecture": erreur_lecture,
        "erreur_profil": erreur_profil,
        "plan": plan,
        "Verdict": Verdict,
        "libelles_verdict": LIBELLES_VERDICT,
        "certitudes": LIBELLES_CERTITUDE,
    }


@router.get("/item/{cote}/index/import", response_class=HTMLResponse)
def apercu_import_index(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    annexe: int = Query(...),
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    fichier = _annexe_ou_404(item, annexe)
    valeurs = {
        k: v for k, v in request.query_params.items() if k not in ("fonds", "annexe")
    }
    contexte = _contexte_import(db, item, fichier, valeurs, config)
    return templates.TemplateResponse(
        request,
        "pages/item_index_import.html",
        contexte_base(
            nom_base, utilisateur, item=item, fonds=fonds_obj, bilan=None, **contexte
        ),
    )


@router.post("/item/{cote}/index/import", response_class=HTMLResponse)
async def appliquer_import_index(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    annexe: int = Query(...),
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    """Recalcule le plan avec le profil reçu et l'écrit dans un lot."""
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    fichier = _annexe_ou_404(item, annexe)
    formulaire = await request.form()
    valeurs = {k: str(v) for k, v in formulaire.items()}
    contexte = _contexte_import(db, item, fichier, valeurs, config)
    plan = contexte["plan"]
    if plan is None:
        raise HTTPException(
            400,
            detail=contexte["erreur_profil"]
            or contexte["erreur_lecture"]
            or "Profil incomplet.",
        )
    bilan = appliquer(
        db,
        plan,
        source=f"{item.cote} : {fichier.nom_fichier}",
        utilisateur=utilisateur,  # type: ignore[arg-type]
    )
    db.commit()
    return templates.TemplateResponse(
        request,
        "pages/item_index_import.html",
        contexte_base(
            nom_base, utilisateur, item=item, fonds=fonds_obj, bilan=bilan, **contexte
        ),
    )


# ---------------------------------------------------------------------------
# Lots
# ---------------------------------------------------------------------------


@router.get("/index/lots", response_class=HTMLResponse)
def page_lots(
    request: Request,
    annule: str | None = Query(None),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "pages/index_lots.html",
        contexte_base(nom_base, utilisateur, lots=lister_lots(db), annule=annule),
    )


@router.post("/index/lots/{lot_id}/annuler")
def annuler_lot_index(
    lot_id: str,
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> RedirectResponse:
    try:
        lot = lot_par_id(db, lot_id)
        annuler_lot(db, lot, utilisateur=utilisateur)
    except EntiteIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    except OperationIndexInterdite as e:
        db.rollback()
        raise HTTPException(409, detail=str(e)) from e
    db.commit()
    return RedirectResponse(f"/index/lots?annule={lot_id}", status_code=303)
