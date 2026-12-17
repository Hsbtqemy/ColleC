"""Mode transcription (TRA-1, lot 5) : la page dédiée et son API JSON.

- `GET /item/{cote}/transcription?fonds=&fichier=&page=` : la page entière à
  gauche (OpenSeadragon, Annotorious 2.7 sans éditeur : on y trace les
  zones), la zone en cours agrandie et sa saisie à droite.

API JSON (un îlot JavaScript, `transcription.js`, pas des fragments HTMX) :

- `GET    /api/fichiers/{id}/pages/{n}/transcription` : la page et ses zones ;
- `POST   /api/fichiers/{id}/pages/{n}/transcription/zones` : tracer une zone
  (`{x, y, w, h, largeur?, hauteur?, remplacer?}`) ; 409 `texte_a_remplacer`
  pour la première zone d'une page déjà écrite ;
- `PUT    /api/transcription/zones/{id}` : son texte (`{texte, version}`) ou
  son cadre (`{x, y, w, h, version}`) ; 409 si elle a changé ailleurs ;
- `POST   /api/transcription/zones/{id}/deplacer` : `{sens: -1 | 1}` ;
- `DELETE /api/transcription/zones/{id}?version=` ;
- `POST   /api/transcription/zones/{id}/reconnaitre` : lire la zone avec le
  moteur de reconnaissance (`{version, largeur?, hauteur?}`, lot 5 bis) ; 409
  `retouchee` pour une zone retouchée à la main, `verrouillee` pour une page
  verrouillée ;
- `POST   /api/fichiers/{id}/pages/{n}/transcription/reconnaitre` : lire les
  zones vides de la page (`{largeur?, hauteur?}`) ; renvoie `vides`, `lues`.

Sans le moteur (extra `ocr`), les deux dernières répondent 503.

Chaque écriture renvoie l'état de la page (texte recomposé, zones). Les
coordonnées sont en pixels de référence de la page (cadrage § 3) ;
`largeur`/`hauteur` donnent la taille de cet espace quand la page la connaît
(une image rapatriée n'a pas ses dimensions en base).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

from archives_tool.api.deps import (
    get_config,
    get_db,
    get_nom_base,
    get_utilisateur_courant,
)
from archives_tool.api.routes._helpers import contexte_base, resoudre_item_ou_404
from archives_tool.api.routes.pages_pdf import acces_pages
from archives_tool.api.services import moteur_ocr
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.pages.item import _resume_fichier, pdf_en_pages
from archives_tool.api.services.pages_pdf import est_pdf
from archives_tool.api.services.reconnaissance import (
    ImageIndisponible,
    PageVerrouillee,
    ZoneRetouchee,
    reconnaitre_zone,
    reconnaitre_zones_vides,
)
from archives_tool.api.services.transcription import (
    MESSAGE_ZONE_CHANGEE,
    Cadre,
    Reference,
    TexteARemplacer,
    ZoneIntrouvable,
    ZoneInvalide,
    creer_zone,
    deplacer_zone,
    etat_page,
    lire_zone,
    modifier_cadre_zone,
    modifier_texte_zone,
    supprimer_zone,
)
from archives_tool.api.templating import templates
from archives_tool.config import ConfigLocale
from archives_tool.models import Fichier, RoleFichier

router = APIRouter()

_API_PAGE = "/api/fichiers/{fichier_id}/pages/{numero}/transcription"
_API_ZONE = "/api/transcription/zones/{zone_id}"


# ---------------------------------------------------------------------------
# La page
# ---------------------------------------------------------------------------


def _pages_de_l_item(fichiers: list[Fichier]) -> list[Fichier]:
    """Les fichiers qu'on transcrit, dans l'ordre de l'item : les pages, ou
    le PDF qui en tient lieu."""
    pages = [f for f in fichiers if f.role == RoleFichier.PAGE.value]
    if pages:
        return pages
    return [f for f in fichiers if pdf_en_pages(f, fichiers)]


def _voisins(
    fichiers: list[Fichier], fichier: Fichier, numero: int
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Page précédente et suivante : celles du PDF, ou les images voisines."""
    if est_pdf(fichier.nom_fichier):
        avant = {"fichier": fichier.id, "page": numero - 1} if numero > 1 else None
        # La dernière page d'un PDF n'est connue qu'au rendu : la barre de la
        # visionneuse la complète (visionneuse_osd.js).
        return avant, {"fichier": fichier.id, "page": numero + 1}
    pages = _pages_de_l_item(fichiers)
    ids = [f.id for f in pages]
    if fichier.id not in ids:
        return None, None
    i = ids.index(fichier.id)
    avant = {"fichier": ids[i - 1], "page": 1} if i > 0 else None
    apres = {"fichier": ids[i + 1], "page": 1} if i + 1 < len(ids) else None
    return avant, apres


@router.get("/item/{cote}/transcription", response_class=HTMLResponse)
def page_transcription(
    cote: str,
    request: Request,
    fonds: str = Query(...),
    fichier: int = Query(...),
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    nom_base: str = Depends(get_nom_base),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> HTMLResponse:
    item, fonds_obj = resoudre_item_ou_404(db, cote, fonds)
    f = _fichier_de_l_item(db, item.id, fichier)
    if page != 1 and not est_pdf(f.nom_fichier):
        raise HTTPException(404, detail="Une image n'a qu'une page.")
    fichiers = list(item.fichiers)
    position = next((i for i, x in enumerate(fichiers, 1) if x.id == f.id), 1)
    base = f"/item/{item.cote}/transcription"

    def lien(cible: dict[str, Any] | None) -> str | None:
        if cible is None:
            return None
        return base + "?" + urlencode({"fonds": fonds_obj.cote, **cible})

    avant, apres = _voisins(fichiers, f, page)
    retour = f"/item/{item.cote}/visionneuse?" + urlencode(
        {"fonds": fonds_obj.cote, "fichier_courant": position, "page": page}
    )
    return templates.TemplateResponse(
        request,
        "pages/transcription.html",
        contexte_base(
            nom_base,
            utilisateur,
            item=item,
            fonds=fonds_obj,
            fichier=_resume_fichier(f, pages_rendues=est_pdf(f.nom_fichier)),
            numero=page,
            est_pdf=est_pdf(f.nom_fichier),
            api=_API_PAGE.format(fichier_id=f.id, numero=page),
            ocr=moteur_ocr.moteur_disponible(),
            retour=retour,
            precedente=lien(avant),
            suivante=lien(apres),
            nav_pdf={
                "action": base,
                "params": {"fonds": fonds_obj.cote, "fichier": f.id},
                "document_entier": False,
            },
        ),
    )


def _fichier_de_l_item(db: Session, item_id: int, fichier_id: int) -> Fichier:
    f = db.get(Fichier, fichier_id)
    if f is None or f.item_id != item_id:
        raise HTTPException(404, detail="Fichier introuvable dans cet item.")
    return f


# ---------------------------------------------------------------------------
# API JSON
# ---------------------------------------------------------------------------


def _fichier_ou_404(db: Session, fichier_id: int) -> Fichier:
    f = db.get(Fichier, fichier_id)
    if f is None:
        raise HTTPException(404, detail=f"Fichier {fichier_id} introuvable.")
    return f


async def _payload(request: Request) -> dict[str, Any]:
    try:
        donnees = await request.json()
    except Exception as exc:  # noqa: BLE001 — corps illisible
        raise HTTPException(400, detail="Corps JSON invalide.") from exc
    if not isinstance(donnees, dict):
        raise HTTPException(400, detail="Le corps doit être un objet JSON.")
    return donnees


def _entier(donnees: dict[str, Any], cle: str) -> int:
    valeur = donnees.get(cle)
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise HTTPException(400, detail=f"`{cle}` : un nombre est attendu.")
    return round(valeur)


def _cadre(donnees: dict[str, Any]) -> Cadre:
    return Cadre(*(_entier(donnees, k) for k in ("x", "y", "w", "h")))


def _reference(donnees: dict[str, Any]) -> Reference | None:
    if donnees.get("largeur") is None or donnees.get("hauteur") is None:
        return None
    largeur, hauteur = _entier(donnees, "largeur"), _entier(donnees, "hauteur")
    if largeur < 1 or hauteur < 1:
        return None
    return Reference(largeur, hauteur)


def _version(donnees: dict[str, Any]) -> int | None:
    return None if donnees.get("version") is None else _entier(donnees, "version")


def _etat(db: Session, fichier_id: int, numero: int, **extra: Any) -> JSONResponse:
    fichier = _fichier_ou_404(db, fichier_id)
    return JSONResponse({**etat_page(db, fichier, numero), **extra})


def _conflit(db: Session, zone_id: int, e: ConflitVersion) -> JSONResponse:
    db.rollback()
    try:
        zone = lire_zone(db, zone_id)
        etat = etat_page(db, _fichier_ou_404(db, zone.fichier_id), zone.page)
    except ZoneIntrouvable:
        etat = None
    return JSONResponse(
        {
            "detail": MESSAGE_ZONE_CHANGEE,
            "version_actuelle": e.version_actuelle,
            "etat": etat,
        },
        status_code=409,
    )


def _invalide(e: ZoneInvalide) -> JSONResponse:
    return JSONResponse(
        {"detail": " ".join(e.erreurs.values()), "erreurs": e.erreurs},
        status_code=422,
    )


@router.get(_API_PAGE)
def lire_transcription(
    fichier_id: int, numero: int, db: Session = Depends(get_db)
) -> JSONResponse:
    return _etat(db, fichier_id, numero)


@router.post(_API_PAGE + "/zones")
async def tracer_zone(
    fichier_id: int,
    numero: int,
    request: Request,
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> JSONResponse:
    donnees = await _payload(request)
    fichier = _fichier_ou_404(db, fichier_id)
    try:
        zone = creer_zone(
            db,
            fichier,
            numero,
            _cadre(donnees),
            reference=_reference(donnees),
            remplacer=donnees.get("remplacer") is True,
            acces=acces_pages(config),
            utilisateur=utilisateur,
        )
    except TexteARemplacer as e:
        db.rollback()
        return JSONResponse(
            {"detail": str(e), "texte_a_remplacer": True}, status_code=409
        )
    except ZoneInvalide as e:
        db.rollback()
        return _invalide(e)
    return JSONResponse(
        {**etat_page(db, fichier, numero), "zone_id": zone.id}, status_code=201
    )


@router.put(_API_ZONE)
async def modifier_zone(
    zone_id: int,
    request: Request,
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> JSONResponse:
    donnees = await _payload(request)
    try:
        if "texte" in donnees:
            if not isinstance(donnees["texte"], str):
                raise HTTPException(400, detail="`texte` : une chaîne est attendue.")
            zone = modifier_texte_zone(
                db,
                zone_id,
                donnees["texte"],
                version=_version(donnees),
                utilisateur=utilisateur,
            )
        else:
            zone = modifier_cadre_zone(
                db,
                zone_id,
                _cadre(donnees),
                version=_version(donnees),
                reference=_reference(donnees),
                acces=acces_pages(config),
                utilisateur=utilisateur,
            )
    except ZoneIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    except ZoneInvalide as e:
        db.rollback()
        return _invalide(e)
    except ConflitVersion as e:
        return _conflit(db, zone_id, e)
    return _etat(db, zone.fichier_id, zone.page, zone_id=zone.id)


@router.post(_API_ZONE + "/deplacer")
async def deplacer(
    zone_id: int,
    request: Request,
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> JSONResponse:
    donnees = await _payload(request)
    try:
        zone = deplacer_zone(
            db, zone_id, _entier(donnees, "sens"), utilisateur=utilisateur
        )
    except ZoneIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    except ZoneInvalide as e:
        return _invalide(e)
    return _etat(db, zone.fichier_id, zone.page, zone_id=zone.id)


@router.delete(_API_ZONE)
def supprimer(
    zone_id: int,
    version: int | None = Query(None),
    db: Session = Depends(get_db),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> JSONResponse:
    try:
        fichier_id, numero = supprimer_zone(
            db, zone_id, version=version, utilisateur=utilisateur
        )
    except ZoneIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    except ConflitVersion as e:
        return _conflit(db, zone_id, e)
    return _etat(db, fichier_id, numero)


# ---------------------------------------------------------------------------
# Reconnaissance (lot 5 bis)
# ---------------------------------------------------------------------------


def _indisponible(detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status_code=503)


@router.post(_API_ZONE + "/reconnaitre")
async def reconnaitre(
    zone_id: int,
    request: Request,
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> JSONResponse:
    donnees = await _payload(request)
    if not moteur_ocr.moteur_disponible():
        return _indisponible(moteur_ocr.MESSAGE_INDISPONIBLE)
    try:
        # Plusieurs secondes de calcul : hors de la boucle d'événements.
        zone = await run_in_threadpool(
            reconnaitre_zone,
            db,
            zone_id,
            version=_version(donnees),
            reference=_reference(donnees),
            acces=acces_pages(config),
            utilisateur=utilisateur,
        )
    except ZoneIntrouvable as e:
        raise HTTPException(404, detail=str(e)) from e
    except ZoneRetouchee as e:
        db.rollback()
        return JSONResponse({"detail": str(e), "retouchee": True}, status_code=409)
    except PageVerrouillee as e:
        db.rollback()
        return JSONResponse({"detail": str(e), "verrouillee": True}, status_code=409)
    except ConflitVersion as e:
        return _conflit(db, zone_id, e)
    except ImageIndisponible as e:
        db.rollback()
        return JSONResponse({"detail": str(e)}, status_code=422)
    except moteur_ocr.MoteurIndisponible as e:
        db.rollback()
        return _indisponible(str(e))
    return _etat(db, zone.fichier_id, zone.page, zone_id=zone.id)


@router.post(_API_PAGE + "/reconnaitre")
async def reconnaitre_page(
    fichier_id: int,
    numero: int,
    request: Request,
    db: Session = Depends(get_db),
    config: ConfigLocale = Depends(get_config),
    utilisateur: str = Depends(get_utilisateur_courant),
) -> JSONResponse:
    donnees = await _payload(request)
    fichier = _fichier_ou_404(db, fichier_id)
    if not moteur_ocr.moteur_disponible():
        return _indisponible(moteur_ocr.MESSAGE_INDISPONIBLE)
    try:
        bilan = await run_in_threadpool(
            reconnaitre_zones_vides,
            db,
            fichier,
            numero,
            reference=_reference(donnees),
            acces=acces_pages(config),
            utilisateur=utilisateur,
        )
    except PageVerrouillee as e:
        db.rollback()
        return JSONResponse({"detail": str(e), "verrouillee": True}, status_code=409)
    except ImageIndisponible as e:
        db.rollback()
        return JSONResponse({"detail": str(e)}, status_code=422)
    except moteur_ocr.MoteurIndisponible as e:
        db.rollback()
        return _indisponible(str(e))
    return _etat(db, fichier_id, numero, vides=bilan.vides, lues=bilan.lues)
