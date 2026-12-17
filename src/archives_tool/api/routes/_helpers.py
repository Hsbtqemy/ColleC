"""Helpers partagés entre routers web : contexte de rendu et
résolution d'entités → 404 propre."""

from __future__ import annotations

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    lire_collection_par_cote,
)
from archives_tool.api.services.fonds import (
    FondsIntrouvable,
    lire_fonds_par_cote,
)
from archives_tool.api.services.import_web import (
    SessionImportIntrouvable,
    lire_session,
)
from archives_tool.api.services.items import (
    ItemIntrouvable,
    lire_item_par_cote,
)
from archives_tool.models import Collection, Fonds, Item, SessionImport


def contexte_base(
    nom_base: str, utilisateur: str, **extra: object
) -> dict[str, object]:
    """Contexte minimal commun à tous les templates de page : nom de la
    base courante + utilisateur (rendus dans le header de `base.html`)."""
    return {"nom_base": nom_base, "utilisateur": utilisateur, **extra}


#: Dispositions d'un écran de lecture (TRA-1, lot 4) : l'image d'abord, le
#: texte en panneau flottant (`image`) ; l'image et le texte côte à côte
#: (`cote`) ; le texte en grand, l'image cachée, à montrer sur demande à
#: droite (`texte`).
DISPOSITIONS: tuple[str, ...] = ("image", "cote", "texte")
#: La disposition par défaut de chaque écran (décidé le 2026-12-17).
DISPOSITION_PAR_DEFAUT: dict[str, str] = {"liseuse": "image", "catalogage": "cote"}


def disposition_ecran(request: Request, ecran: str) -> str:
    """La disposition choisie pour cet écran : le cookie que pose
    `dispositions.js` (`collec_disposition_<écran>`), sinon le défaut. Le
    serveur rend ainsi d'emblée la bonne mise en page, échanges HTMX
    compris."""
    valeur = request.cookies.get(f"collec_disposition_{ecran}", "")
    return valeur if valeur in DISPOSITIONS else DISPOSITION_PAR_DEFAUT[ecran]


def image_montree(request: Request, ecran: str) -> bool:
    """Dans la disposition « Texte », l'image est cachée tant qu'on ne la
    demande pas ; `dispositions.js` retient la demande par écran dans le
    cookie `collec_image_<écran>` (`1` : montrée)."""
    return request.cookies.get(f"collec_image_{ecran}") == "1"


def panneaux_montres(request: Request, ecran: str) -> bool:
    """Dans la disposition « Texte », les panneaux à côté du texte (la
    notice, et les fichiers de la liseuse) sont repliés tant qu'on ne les
    rouvre pas : cookie `collec_panneaux_<écran>` (`1` : montrés)."""
    return request.cookies.get(f"collec_panneaux_{ecran}") == "1"


def charger_fonds_ou_404(db: Session, cote: str) -> Fonds:
    try:
        return lire_fonds_par_cote(db, cote)
    except FondsIntrouvable as e:
        raise HTTPException(
            status_code=404, detail=f"Fonds {cote!r} introuvable."
        ) from e


def resoudre_item_ou_404(db: Session, cote: str, fonds_cote: str) -> tuple[Item, Fonds]:
    """Charge un item par (cote, fonds_cote). Lève 404 si l'un des deux
    est introuvable."""
    fonds_obj = charger_fonds_ou_404(db, fonds_cote)
    try:
        return lire_item_par_cote(db, cote, fonds_id=fonds_obj.id), fonds_obj
    except ItemIntrouvable as e:
        raise HTTPException(
            status_code=404, detail=f"Item {cote!r} introuvable."
        ) from e


def resoudre_collection_ou_404(
    db: Session, cote: str, fonds_cote: str | None = None
) -> Collection:
    """Charge une collection par (cote, fonds_cote?). Lève 404 si l'un
    des deux est introuvable.

    Pendant de :func:`resoudre_item_ou_404` mais pour les collections.
    Le ``fonds_cote`` est optionnel : sans lui, la résolution se fait
    sur la cote seule (utile pour les collections transversales dont
    le ``fonds_id`` est NULL)."""
    fonds_id: int | None = None
    if fonds_cote is not None:
        fonds_id = charger_fonds_ou_404(db, fonds_cote).id
    try:
        return lire_collection_par_cote(db, cote, fonds_id=fonds_id)
    except CollectionIntrouvable as e:
        raise HTTPException(
            status_code=404, detail=f"Collection {cote!r} introuvable."
        ) from e


def charger_session_import_ou_404(db: Session, session_id: int) -> SessionImport:
    """Charge une session d'import par id. Lève 404 si absente."""
    try:
        return lire_session(db, session_id)
    except SessionImportIntrouvable as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


def annee_int_ou_none(v: str | None) -> int | None:
    """Coerce une valeur de champ annee (chaine ou None) en `int | None`.

    Le drawer Filtrer envoie `annee_de=&annee_a=` quand les inputs sont
    vides, et l'utilisateur peut taper n'importe quoi. On accepte
    silencieusement et on retombe sur None pour tout ce qui n'est pas
    un entier dans [1000, 2100] — coherent avec la philosophie de
    validation silencieuse des filtres collection.
    """
    if v is None or v.strip() == "":
        return None
    try:
        n = int(v.strip())
    except ValueError:
        return None
    return n if 1000 <= n <= 2100 else None
