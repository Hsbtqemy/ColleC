"""Parcourir l'index (TRA-1, lot 2 bis ; cadrage § 10).

- La page d'une personne : un mur de vignettes, une carte par pièce (sa
  première image), dans l'ordre de parution (date de l'item, puis cote) ; les
  pièces sans image (un ours, un créateur sur l'item entier) à part, en
  texte, sans la couverture de l'item. Chaque carte nomme les autres
  participants et la pièce dont elle fait partie.
- La liseuse ouverte depuis une personne : sa pièce précédente et suivante.
- La liseuse : les pièces de l'image affichée et leurs personnes.

Lecture seule ; filtrable par rôle et par type de pièce (`FiltreIndex`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import quote, urlencode

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services.index_pieces import (
    VOCAB_ROLES,
    VOCAB_TYPES,
    FiltreIndex,
    PieceIndex,
    filtrer,
    index_de_item,
    libelles,
    lien_liseuse,
)
from archives_tool.api.services.sources_image import resoudre_source_image
from archives_tool.models import (
    Emplacement,
    Item,
    Participation,
    Personne,
    Piece,
)

#: Autres participants nommés sur une carte ; au-delà, « et n autres ».
AVEC_MAX = 3


def cle_item(item: Item) -> tuple[bool, str, str]:
    """Ordre de parution : les items datés d'abord, par date, puis par cote."""
    return (item.date is None, item.date or "", item.cote)


@dataclass
class CartePiece:
    piece: Piece
    item: Item
    type: str
    #: Les rôles de la personne sur la pièce.
    roles: list[str]
    #: Les autres participants (triés), sans la personne.
    avec: list[Personne]
    emplacements: list[Emplacement]
    #: « Type : titre » de la pièce dont celle-ci fait partie.
    partie_de: str | None = None
    vignette_url: str | None = None
    lien: str = ""

    @property
    def avec_nommes(self) -> list[Personne]:
        return self.avec[:AVEC_MAX]

    @property
    def nb_autres(self) -> int:
        return max(0, len(self.avec) - AVEC_MAX)


@dataclass
class MurDePersonne:
    #: Les pièces qui ont une image, une carte chacune.
    cartes: list[CartePiece] = field(default_factory=list)
    #: Les pièces sans image, listées en texte.
    sans_image: list[CartePiece] = field(default_factory=list)

    @property
    def nb_pieces(self) -> int:
        return len(self.cartes) + len(self.sans_image)


def _designation(piece: Piece | None, types: dict[str, str]) -> str | None:
    if piece is None:
        return None
    libelle = types.get(piece.type, piece.type)
    return f"{libelle} : {piece.titre}" if piece.titre else libelle


def _cartes(
    db: Session, personne: Personne, filtre: FiltreIndex | None
) -> list[CartePiece]:
    """Une carte par pièce où la personne participe (ses rôles réunis),
    dans l'ordre de parution puis des pages, sans vignette ni lien."""
    roles, types = libelles(db, VOCAB_ROLES), libelles(db, VOCAB_TYPES)
    requete = filtrer(
        select(Participation)
        .join(Piece, Piece.id == Participation.piece_id)
        .where(Participation.personne_id == personne.id),
        filtre,
    ).options(
        selectinload(Participation.piece)
        .selectinload(Piece.item)
        .selectinload(Item.fonds),
        selectinload(Participation.piece)
        .selectinload(Piece.emplacements)
        .selectinload(Emplacement.fichier),
        selectinload(Participation.piece)
        .selectinload(Piece.participations)
        .selectinload(Participation.personne),
        selectinload(Participation.piece).selectinload(Piece.partie_de),
    )
    par_piece: dict[int, CartePiece] = {}
    for p in db.scalars(requete):
        carte = par_piece.get(p.piece_id)
        if carte is None:
            piece = p.piece
            autres = {
                q.personne.id: q.personne
                for q in piece.participations
                if q.personne_id != personne.id
            }
            carte = par_piece[p.piece_id] = CartePiece(
                piece=piece,
                item=piece.item,
                type=types.get(piece.type, piece.type),
                roles=[],
                avec=sorted(autres.values(), key=lambda x: x.cle),
                emplacements=list(piece.emplacements),
                partie_de=_designation(piece.partie_de, types),
            )
        libelle = roles.get(p.role, p.role)
        if libelle not in carte.roles:
            carte.roles.append(libelle)
    for carte in par_piece.values():
        carte.roles.sort()
    return sorted(par_piece.values(), key=_ordre_carte)


def _ordre_carte(c: CartePiece) -> tuple:
    page = c.emplacements[0].fichier.ordre if c.emplacements else 0
    return (*cle_item(c.item), page, c.piece.id)


def _avec_personne(lien: str, personne: Personne, filtre: FiltreIndex | None) -> str:
    params = {"personne": str(personne.id), **(filtre.params() if filtre else {})}
    return f"{lien}{'&' if '?' in lien else '?'}{urlencode(params)}"


def _lien_carte(
    carte: CartePiece, personne: Personne, filtre: FiltreIndex | None
) -> str:
    e = carte.emplacements[0]
    return _avec_personne(lien_liseuse(carte.item, e.fichier, e.page), personne, filtre)


def mur_de_personne(
    db: Session, personne: Personne, filtre: FiltreIndex | None = None
) -> MurDePersonne:
    """Le mur de la page d'une personne : ses pièces à image en vignettes
    (la liseuse s'ouvre sur l'image, avec la navigation par personne), ses
    pièces sans image en texte (lien vers l'index de l'item)."""
    mur = MurDePersonne()
    for carte in _cartes(db, personne, filtre):
        if carte.emplacements:
            carte.vignette_url = resoudre_source_image(
                carte.emplacements[0].fichier
            ).vignette_url
            carte.lien = _lien_carte(carte, personne, filtre)
            mur.cartes.append(carte)
        else:
            carte.lien = (
                f"/item/{quote(carte.item.cote)}/index?"
                f"{urlencode({'fonds': carte.item.fonds.cote})}"
            )
            mur.sans_image.append(carte)
    mur.sans_image.sort(key=lambda c: (*cle_item(c.item), c.piece.id))
    return mur


# ---------------------------------------------------------------------------
# Liseuse
# ---------------------------------------------------------------------------


@dataclass
class NavPersonne:
    """Les pièces à image d'une personne, vues depuis la liseuse."""

    personne: Personne
    total: int
    #: Rang (1-indexé) de la pièce de l'image affichée, None si l'image
    #: n'est pas l'une de ses pièces. Plusieurs de ses pièces sur l'image
    #: (deux dessins d'une page) : de `rang` à `rang_fin`, une seule étape.
    rang: int | None = None
    rang_fin: int | None = None
    precedente: str | None = None
    suivante: str | None = None
    #: Le filtre en clair (« Dessin »), vide sans filtre.
    filtre_libelle: str = ""
    lien_personne: str = ""


def navigation_personne(
    db: Session,
    personne: Personne,
    item: Item,
    fichier_id: int | None,
    filtre: FiltreIndex | None = None,
) -> NavPersonne:
    """La pièce de la personne sur l'image affichée, et ses voisines dans
    l'ordre du mur ; les pièces sans image n'y sont pas. Les pièces de
    l'image forment une étape : précédente et suivante mènent ailleurs."""
    cartes = [c for c in _cartes(db, personne, filtre) if c.emplacements]
    roles, types = libelles(db, VOCAB_ROLES), libelles(db, VOCAB_TYPES)
    libelle = " · ".join(
        x
        for x in (
            roles.get(filtre.role, filtre.role) if filtre and filtre.role else "",
            types.get(filtre.type_piece, filtre.type_piece)
            if filtre and filtre.type_piece
            else "",
        )
        if x
    )
    params = urlencode(filtre.params()) if filtre and filtre.actif else ""
    nav = NavPersonne(
        personne=personne,
        total=len(cartes),
        filtre_libelle=libelle,
        lien_personne=f"/personnes/{personne.id}" + (f"?{params}" if params else ""),
    )
    sur = [
        i
        for i, c in enumerate(cartes)
        if c.item.id == item.id
        and any(e.fichier_id == fichier_id for e in c.emplacements)
    ]
    if not sur:
        return nav
    # Les pièces qui commencent sur l'image se suivent (le mur trie par
    # première image) ; à défaut, la pièce qui la traverse (une double page).
    etape = [i for i in sur if cartes[i].emplacements[0].fichier_id == fichier_id]
    etape = etape or sur[:1]
    nav.rang, nav.rang_fin = etape[0] + 1, etape[-1] + 1
    if etape[0] > 0:
        nav.precedente = _lien_carte(cartes[etape[0] - 1], personne, filtre)
    if etape[-1] + 1 < len(cartes):
        nav.suivante = _lien_carte(cartes[etape[-1] + 1], personne, filtre)
    return nav


@dataclass
class IndexImage:
    """Ce que l'index sait de l'image affichée dans la liseuse."""

    #: Les pièces qui ont cette image (et cette page) pour emplacement.
    pieces: list[PieceIndex] = field(default_factory=list)
    #: Les pièces de l'item sans image (l'ours…), comptées.
    nb_item_entier: int = 0
    #: L'item a au moins une pièce : sinon, rien à montrer.
    a_un_index: bool = False


def index_de_image(
    db: Session, item: Item, fichier_id: int | None, page: int = 1
) -> IndexImage:
    nb = db.scalar(select(func.count(Piece.id)).where(Piece.item_id == item.id))
    if not nb:
        return IndexImage()
    pieces = index_de_item(db, item)
    sur_image = [
        pi
        for pi in pieces
        if any(e.fichier_id == fichier_id and e.page == page for e in pi.emplacements)
    ]
    for pi in sur_image:
        pi.profondeur = 0
    return IndexImage(
        pieces=sur_image,
        nb_item_entier=sum(1 for pi in pieces if not pi.emplacements),
        a_un_index=True,
    )


def roles_et_types_de_personne(
    db: Session, personne: Personne
) -> tuple[dict[str, str], dict[str, str]]:
    """Les rôles et les types de pièce de la personne (code → libellé),
    pour proposer les filtres de sa page."""
    roles, types = libelles(db, VOCAB_ROLES), libelles(db, VOCAB_TYPES)
    lignes = db.execute(
        select(Participation.role, Piece.type)
        .join(Piece, Piece.id == Participation.piece_id)
        .where(Participation.personne_id == personne.id)
        .distinct()
    ).all()
    presents_r = {r: roles.get(r, r) for r, _ in lignes}
    presents_t = {ty: types.get(ty, ty) for _, ty in lignes}
    return (
        dict(sorted(presents_r.items(), key=lambda kv: kv[1].casefold())),
        dict(sorted(presents_t.items(), key=lambda kv: kv[1].casefold())),
    )
