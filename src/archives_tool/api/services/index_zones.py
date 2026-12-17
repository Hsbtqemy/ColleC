"""Zones de l'index (TRA-1, lot 3).

Une zone est une `AnnotationRegion` tracée sur l'image d'un emplacement
(`Emplacement.annotation_id`) : la pièce, et chacune de ses participations,
y désignent alors une région plutôt que l'image entière. Une zone revient à
un emplacement au plus.

Deux façons de la tracer :

- depuis l'index d'un item (`tracer_zone`) : la zone n'a pas de corps
  propre, tout ce qu'elle dit vient de l'index ;
- dans la visionneuse, une annotation libre qu'on rattache à une pièce de
  l'image : son corps porte alors un lien (`purpose: linking`) vers
  `/api/emplacements/{id}`, que `appliquer_corps` écrit sur l'emplacement
  au lieu de le stocker.

Les corps `identifying` (une personne par participation) ne se stockent pas :
ils se **calculent à la lecture** depuis les participations de la pièce
(`corps_calcules`), si bien qu'une correction de l'index s'y reporte sans
réécrire la zone. À l'écriture, ceux qu'un client renvoie tels quels sont
ôtés. L'export d'un périmètre (`collection_identifying`) donne une annotation
W3C `identifying` par participation sur une zone.

Coordonnées : en pixels de référence de l'image (`Fichier.largeur_px`,
cadrage § 3) ; la visionneuse ramène la taille affichée à cette échelle.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, object_session, selectinload

from archives_tool.api.services._erreurs import FormulaireInvalide
from archives_tool.api.services.index_pieces import (
    VOCAB_ROLES,
    VOCAB_TYPES,
    FiltreIndex,
    _items_du,
    filtrer,
    libelles,
)
from archives_tool.models import (
    AnnotationRegion,
    Emplacement,
    Participation,
    Personne,
    Piece,
)

#: Extensions qu'affiche la visionneuse d'images (OpenSeadragon). Une page de
#: PDF s'y affiche aussi, rendue en image (lot 3 bis).
EXTENSIONS_IMAGE: frozenset[str] = frozenset(
    {"jpg", "jpeg", "png", "tif", "tiff", "gif", "webp", "bmp", "jp2"}
)

MOTIVATION_ZONE = "identifying"

_NOMBRE = r"\d+(?:\.\d+)?"
_RE_FRAGMENT = re.compile(
    rf"^xywh=(?:pixel:)?({_NOMBRE}),({_NOMBRE}),({_NOMBRE}),({_NOMBRE})$"
)
_RE_POLYGONE = re.compile(
    r'^<svg(?:\s+xmlns="http://www\.w3\.org/2000/svg")?\s*>\s*'
    r'<polygon\s+points="([\d\s.,]+)"\s*/?>\s*'
    r"(?:</polygon>)?\s*</svg>$"
)
_RE_LIEN_EMPLACEMENT = re.compile(r"/api/emplacements/(\d+)$")


class ZoneInvalide(FormulaireInvalide):
    """Une zone refusée, avec son message (montré tel quel)."""

    def __init__(self, message: str) -> None:
        super().__init__({"zone": message})
        self.message = message

    def __str__(self) -> str:
        return self.message


# ---------------------------------------------------------------------------
# Sélecteurs
# ---------------------------------------------------------------------------


def normaliser_selecteur(selecteur: str, selecteur_type: str) -> str:
    """Le sélecteur validé : un rectangle `xywh=pixel:x,y,l,h` (entiers) ou
    un polygone SVG d'au moins trois points. Rien d'autre (pas de script
    dans un SVG)."""
    selecteur = (selecteur or "").strip()
    if selecteur_type == "fragment":
        m = _RE_FRAGMENT.match(selecteur.replace(" ", ""))
        if not m:
            raise ZoneInvalide("Zone illisible : tracer un rectangle.")
        x, y, largeur, hauteur = (round(float(v)) for v in m.groups())
        if largeur < 1 or hauteur < 1:
            raise ZoneInvalide("Zone vide : tracer un rectangle plus grand.")
        return f"xywh=pixel:{x},{y},{largeur},{hauteur}"
    if selecteur_type == "svg":
        m = _RE_POLYGONE.match(selecteur)
        if not m:
            raise ZoneInvalide("Zone illisible : tracer un polygone.")
        points = [p for p in re.split(r"\s+", m.group(1).strip()) if p]
        try:
            couples = [tuple(float(v) for v in p.split(",")) for p in points]
        except ValueError:
            couples = []
        if len(couples) < 3 or any(len(c) != 2 for c in couples):
            raise ZoneInvalide("Un polygone demande au moins trois points.")
        texte = " ".join(f"{round(x)},{round(y)}" for x, y in couples)
        return f'<svg><polygon points="{texte}"></polygon></svg>'
    raise ZoneInvalide("Forme de zone inconnue (rectangle ou polygone).")


def est_zonable(emplacement: Emplacement) -> bool:
    """Une zone peut s'y tracer : une image (page 1), ou une page de PDF,
    que la visionneuse montre rendue en image (TRA-1, lot 3 bis)."""
    extension = emplacement.fichier.nom_fichier.rsplit(".", 1)[-1].lower()
    if extension == "pdf":
        return emplacement.page >= 1
    return extension in EXTENSIONS_IMAGE and emplacement.page == 1


# ---------------------------------------------------------------------------
# Tracer, retirer, lier
# ---------------------------------------------------------------------------


def _supprimer_si_vide(db: Session, annotation: AnnotationRegion | None) -> None:
    """Une zone de l'index sans corps propre ni emplacement n'a plus de sens."""
    if annotation is None or annotation.corps:
        return
    reste = db.scalar(
        select(Emplacement.id).where(Emplacement.annotation_id == annotation.id)
    )
    if reste is None:
        db.delete(annotation)


def tracer_zone(
    db: Session,
    emplacement: Emplacement,
    selecteur: str,
    selecteur_type: str,
    *,
    utilisateur: str | None = None,
) -> AnnotationRegion:
    """Trace (ou retrace) la zone d'un emplacement sur son image ou sa page
    de PDF."""
    if not est_zonable(emplacement):
        raise ZoneInvalide("Une zone se trace sur une image ou une page de PDF.")
    valeur = normaliser_selecteur(selecteur, selecteur_type)
    zone = emplacement.annotation
    if zone is None:
        zone = AnnotationRegion(
            fichier_id=emplacement.fichier_id,
            page=emplacement.page,
            selecteur=valeur,
            selecteur_type=selecteur_type,
            corps=[],
            motivation=MOTIVATION_ZONE,
            cree_par=utilisateur,
        )
        db.add(zone)
        db.flush()
        emplacement.annotation_id = zone.id
    else:
        zone.selecteur, zone.selecteur_type = valeur, selecteur_type
        zone.modifie_par, zone.modifie_le = utilisateur, datetime.now()
        zone.version = (zone.version or 1) + 1
    db.flush()
    db.expire(emplacement, ["annotation"])
    return zone


def retirer_zone(db: Session, emplacement: Emplacement) -> None:
    """L'emplacement redésigne l'image entière. Une zone tracée depuis
    l'index disparaît ; une annotation de la visionneuse (qui a son propre
    corps) reste, détachée."""
    zone = emplacement.annotation
    emplacement.annotation_id = None
    db.flush()
    _supprimer_si_vide(db, zone)
    db.flush()
    db.expire(emplacement, ["annotation"])


def lier_zone(db: Session, zone: AnnotationRegion, emplacement: Emplacement) -> None:
    """La zone revient à cet emplacement (et à lui seul)."""
    if (
        emplacement.fichier_id != zone.fichier_id
        or emplacement.page != (zone.page or 1)
        or not est_zonable(emplacement)
    ):
        raise ZoneInvalide("Cette pièce n'est pas sur cette image.")
    for autre in db.scalars(
        select(Emplacement).where(
            Emplacement.annotation_id == zone.id, Emplacement.id != emplacement.id
        )
    ):
        autre.annotation_id = None
    ancienne = emplacement.annotation if emplacement.annotation_id else None
    emplacement.annotation_id = zone.id
    db.flush()
    if ancienne is not None and ancienne.id != zone.id:
        _supprimer_si_vide(db, ancienne)
    db.flush()
    db.expire(zone, ["emplacements"])


def delier_zone(db: Session, zone: AnnotationRegion) -> None:
    for e in db.scalars(
        select(Emplacement).where(Emplacement.annotation_id == zone.id)
    ):
        e.annotation_id = None
    db.flush()
    db.expire(zone, ["emplacements"])


# ---------------------------------------------------------------------------
# Corps calculés et corps reçus
# ---------------------------------------------------------------------------


def uri_personne(personne: Personne, base_url: str = "") -> str:
    """L'URI d'autorité de la personne s'il y en a une, sinon sa page."""
    for uri in (
        personne.uri_idref,
        personne.uri_bnf,
        personne.uri_viaf,
        personne.uri_wikidata,
    ):
        if uri:
            return uri
    return f"{base_url}/personnes/{personne.id}"


def _correspond(source_id: str, personne: Personne) -> bool:
    """Ce corps identifie-t-il cette personne (URI d'autorité ou page) ?"""
    autorites = {
        personne.uri_idref,
        personne.uri_bnf,
        personne.uri_viaf,
        personne.uri_wikidata,
    } - {None, ""}
    return source_id in autorites or source_id.endswith(f"/personnes/{personne.id}")


def designation_piece(piece: Piece, types: dict[str, str]) -> str:
    libelle = types.get(piece.type, piece.type)
    noms = ", ".join(
        dict.fromkeys(p.personne.forme_retenue for p in piece.participations)
    )
    texte = f"{libelle} : {piece.titre}" if piece.titre else libelle
    return f"{texte} — {noms}" if noms else texte


def corps_identifying(personne: Personne, base_url: str = "") -> dict[str, Any]:
    return {
        "type": "SpecificResource",
        "purpose": "identifying",
        "source": {
            "id": uri_personne(personne, base_url),
            "label": personne.forme_retenue,
        },
    }


def corps_lien(
    emplacement: Emplacement, types: dict[str, str], base_url: str = ""
) -> dict[str, Any]:
    return {
        "type": "SpecificResource",
        "purpose": "linking",
        "source": {
            "id": f"{base_url}/api/emplacements/{emplacement.id}",
            "label": designation_piece(emplacement.piece, types),
        },
    }


def corps_calcules(
    zone: AnnotationRegion, *, base_url: str = ""
) -> list[dict[str, Any]]:
    """Ce que l'index dit de la zone : une identification par personne de la
    pièce, puis le lien vers son emplacement. Vide pour une annotation libre."""
    if not zone.emplacements:
        return []
    emplacement = zone.emplacements[0]
    db = object_session(zone)
    types = libelles(db, VOCAB_TYPES) if db is not None else {}
    personnes = dict.fromkeys(p.personne for p in emplacement.piece.participations)
    return [corps_identifying(p, base_url) for p in personnes] + [
        corps_lien(emplacement, types, base_url)
    ]


def _source_id(corps: dict[str, Any]) -> str:
    source = corps.get("source")
    if isinstance(source, str):
        return source
    if isinstance(source, dict):
        return str(source.get("id") or "")
    return ""


def emplacement_du_lien(corps: list[dict[str, Any]]) -> tuple[bool, int | None]:
    """(un lien est-il présent, l'emplacement qu'il désigne)."""
    trouve, cible = False, None
    for b in corps:
        if isinstance(b, dict) and b.get("purpose") == "linking":
            m = _RE_LIEN_EMPLACEMENT.search(_source_id(b))
            if m:
                trouve, cible = True, int(m.group(1))
    return trouve, cible


def _personnes_de(emplacements: list[Emplacement]) -> list[Personne]:
    return [p.personne for e in emplacements for p in e.piece.participations]


def corps_a_stocker(
    corps: list[dict[str, Any]], emplacements: list[Emplacement]
) -> list[dict[str, Any]]:
    """Les corps reçus moins le lien vers un emplacement et moins les
    identifications que l'index calcule (renvoyées telles quelles)."""
    personnes = _personnes_de(emplacements)
    garde = []
    for b in corps:
        if not isinstance(b, dict):
            garde.append(b)
            continue
        if b.get("purpose") == "linking" and _RE_LIEN_EMPLACEMENT.search(_source_id(b)):
            continue
        if b.get("purpose") == "identifying" and any(
            _correspond(_source_id(b), p) for p in personnes
        ):
            continue
        garde.append(b)
    return garde


def appliquer_corps(
    db: Session, zone: AnnotationRegion, corps: list[dict[str, Any]]
) -> None:
    """Écrit les corps reçus d'une annotation (créée ou modifiée dans la
    visionneuse) : le lien vers un emplacement va sur l'emplacement, son
    absence délie la zone ; le reste se stocke."""
    anciens = list(zone.emplacements)
    lien, emplacement_id = emplacement_du_lien(corps)
    nouvel = db.get(Emplacement, emplacement_id) if emplacement_id else None
    if lien and nouvel is None:
        raise ZoneInvalide("Pièce introuvable : recharger la page.")
    zone.corps = corps_a_stocker(corps, anciens + ([nouvel] if nouvel else []))
    if nouvel is not None:
        lier_zone(db, zone, nouvel)
    elif anciens:
        delier_zone(db, zone)


# ---------------------------------------------------------------------------
# Les pièces d'une image (widget de la visionneuse)
# ---------------------------------------------------------------------------


def emplacements_du_fichier(
    db: Session, fichier_id: int, page: int = 1
) -> list[dict[str, Any]]:
    """Les emplacements de l'index sur cette image (ou cette page de PDF),
    pour rattacher une zone."""
    types = libelles(db, VOCAB_TYPES)
    emplacements = db.scalars(
        select(Emplacement)
        .where(Emplacement.fichier_id == fichier_id, Emplacement.page == page)
        .options(
            selectinload(Emplacement.piece)
            .selectinload(Piece.participations)
            .selectinload(Participation.personne)
        )
        .order_by(Emplacement.id)
    )
    return [
        {
            "id": e.id,
            "uri": f"/api/emplacements/{e.id}",
            "libelle": designation_piece(e.piece, types),
            "zone": e.annotation_id,
        }
        for e in emplacements
    ]


# ---------------------------------------------------------------------------
# Export W3C `identifying`
# ---------------------------------------------------------------------------


def _cible(zone: AnnotationRegion, base_url: str) -> dict[str, Any]:
    from archives_tool.api.services.annotations import selecteur_w3c, source_w3c

    return {
        "source": source_w3c(zone, base_url=base_url),
        "selector": selecteur_w3c(zone),
    }


def annotations_identifying(
    db: Session,
    *,
    fonds_id: int | None = None,
    collection_id: int | None = None,
    filtre: FiltreIndex | None = None,
    base_url: str = "",
) -> list[dict[str, Any]]:
    """Une annotation W3C `identifying` par participation et par zone : sa
    cible est la zone, ses corps la personne et le rôle."""
    roles = libelles(db, VOCAB_ROLES)
    requete = filtrer(
        select(Participation, Emplacement)
        .join(Piece, Piece.id == Participation.piece_id)
        .join(Emplacement, Emplacement.piece_id == Piece.id)
        .where(
            Emplacement.annotation_id.is_not(None),
            Piece.item_id.in_(_items_du(fonds_id, collection_id)),
        ),
        filtre,
    ).order_by(Emplacement.annotation_id, Participation.id)
    sortie = []
    for p, e in db.execute(requete):
        zone = e.annotation
        sortie.append(
            {
                "@context": "http://www.w3.org/ns/anno.jsonld",
                "id": f"{base_url}/api/annotations/{zone.id}#participation-{p.id}",
                "type": "Annotation",
                "motivation": "identifying",
                "target": _cible(zone, base_url),
                "body": [
                    corps_identifying(p.personne, base_url),
                    {
                        "type": "TextualBody",
                        "purpose": "tagging",
                        "value": roles.get(p.role, p.role),
                    },
                ],
            }
        )
    return sortie


def collection_identifying(
    db: Session,
    *,
    nom: str,
    fonds_id: int | None = None,
    collection_id: int | None = None,
    filtre: FiltreIndex | None = None,
    base_url: str = "",
) -> dict[str, Any]:
    """L'export d'un périmètre : une AnnotationCollection W3C."""
    items = annotations_identifying(
        db,
        fonds_id=fonds_id,
        collection_id=collection_id,
        filtre=filtre,
        base_url=base_url,
    )
    return {
        "@context": "http://www.w3.org/ns/anno.jsonld",
        "type": "AnnotationCollection",
        "label": nom,
        "total": len(items),
        "first": {"type": "AnnotationPage", "items": items},
    }
