"""Pièces et participations de l'index (TRA-1, lot Index ; cadrage § 6).

Saisie à la main (sans zone : un emplacement désigne une image entière ou une
page de PDF) et complément d'une pièce (une personne, une image de plus, son
type, son titre, la pièce dont elle fait partie), index d'un item (en arbre),
index d'un fonds ou d'une collection (calculé en remontant les collections,
filtrable par rôle et par type), export en tableur, retrait d'un lot
d'import, créateurs Nakala proposés. Les rôles et les types de pièce sont des
valeurs de vocabulaires créées au fil du travail (principe 9). La page d'une
personne et la liseuse : `index_parcours`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import quote

from sqlalchemy import Select, delete, func, select
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services._erreurs import EntiteIntrouvable, FormulaireInvalide
from archives_tool.api.services.arbre_collections import filtre_perimetre
from archives_tool.api.services.conflits import ConflitVersion
from archives_tool.api.services.index_personnes import (
    BilanAnnulation,
    PersonneInvalide,
    creer_personne,
    rapprocher,
)
from archives_tool.api.services.sources_image import resoudre_source_image
from archives_tool.models import (
    LIBELLES_CERTITUDE,
    Certitude,
    Emplacement,
    Fichier,
    Item,
    LienPersonne,
    LotIndex,
    Participation,
    Personne,
    Piece,
    ValeurControlee,
    VariantePersonne,
    Vocabulaire,
    fichiers_pour_liseuse,
)
from archives_tool.profils.generateur import _slugifier

#: Vocabulaires de l'index (globaux, créés au premier usage).
VOCAB_ROLES = "role_participation"
VOCAB_TYPES = "type_piece"
_LIBELLES_VOCAB = {
    VOCAB_ROLES: "Rôles dans l'index de personnes",
    VOCAB_TYPES: "Types de pièce de l'index de personnes",
}

#: Type de pièce d'une participation au niveau de l'item, sans emplacement
#: (créateur déclaré sur Nakala, saisie sans image).
TYPE_ITEM_ENTIER = "Item entier"


class ParticipationInvalide(FormulaireInvalide):
    """Une saisie de l'index refusée, avec son message (montré tel quel)."""

    def __init__(self, message: str) -> None:
        super().__init__({"saisie": message})
        self.args = (message,)


# ---------------------------------------------------------------------------
# Vocabulaires
# ---------------------------------------------------------------------------


def vocabulaire_index(db: Session, code: str) -> Vocabulaire:
    vocab = db.scalar(select(Vocabulaire).where(Vocabulaire.code == code))
    if vocab is None:
        vocab = Vocabulaire(code=code, libelle=_LIBELLES_VOCAB[code])
        db.add(vocab)
        db.flush()
    return vocab


def valeur_index(db: Session, code_vocab: str, libelle: str) -> ValeurControlee:
    """La valeur de ce libellé (ou de ce code) ; créée si elle manque : un
    rôle déclaré par un profil ou saisi n'est pas inventé."""
    libelle = " ".join(libelle.split())
    if not libelle:
        raise ParticipationInvalide(
            "Un rôle ou un type de pièce ne peut pas être vide."
        )
    vocab = vocabulaire_index(db, code_vocab)
    code = _slugifier(libelle)
    for valeur in vocab.valeurs:
        if valeur.code == code or valeur.libelle.casefold() == libelle.casefold():
            return valeur
    valeur = ValeurControlee(vocabulaire_id=vocab.id, code=code, libelle=libelle)
    vocab.valeurs.append(valeur)
    db.flush()
    return valeur


def libelles(db: Session, code_vocab: str) -> dict[str, str]:
    """Code → libellé des valeurs d'un vocabulaire de l'index."""
    vocab = db.scalar(select(Vocabulaire).where(Vocabulaire.code == code_vocab))
    return {v.code: v.libelle for v in vocab.valeurs} if vocab else {}


# ---------------------------------------------------------------------------
# Saisie à la main
# ---------------------------------------------------------------------------


@dataclass
class SaisieParticipation:
    """Une participation saisie : une personne (par son nom, rapprochée ou
    créée), un rôle, un type de pièce, une image facultative."""

    nom: str
    role: str
    type_piece: str = TYPE_ITEM_ENTIER
    certitude: Certitude = Certitude.ATTRIBUEE
    fichier_id: int | None = None
    page: int = 1
    page_imprimee: str | None = None
    titre: str | None = None
    personne_id: int | None = None
    #: La pièce de l'item dont la nouvelle pièce fait partie.
    partie_de_id: int | None = None


def ajouter_participation(
    db: Session,
    item: Item,
    saisie: SaisieParticipation,
    *,
    utilisateur: str | None = None,
) -> Participation:
    """Crée une pièce (avec son emplacement si une image est donnée) et la
    participation. Un nom qui ne désigne personne crée une personne ; un nom
    ambigu est refusé (choisir la personne)."""
    personne, variante = _personne_de(db, saisie)
    fichier = None
    if saisie.fichier_id is not None:
        fichier = db.get(Fichier, saisie.fichier_id)
        if fichier is None or fichier.item_id != item.id:
            raise ParticipationInvalide("Cette image n'appartient pas à l'item.")
    role = valeur_index(db, VOCAB_ROLES, saisie.role)
    type_piece = valeur_index(db, VOCAB_TYPES, saisie.type_piece)
    parent = _parent_valide(db, item.id, None, saisie.partie_de_id)
    piece = Piece(
        item_id=item.id,
        type=type_piece.code,
        titre=(saisie.titre or "").strip() or None,
        partie_de_id=parent.id if parent else None,
        cree_par=utilisateur,
    )
    db.add(piece)
    db.flush()
    if fichier is not None:
        db.add(
            Emplacement(
                piece_id=piece.id,
                fichier_id=fichier.id,
                page=max(saisie.page, 1),
                page_imprimee=(saisie.page_imprimee or "").strip() or None,
            )
        )
    participation = Participation(
        piece_id=piece.id,
        personne_id=personne.id,
        variante_id=variante.id if variante else None,
        role=role.code,
        certitude=Certitude(saisie.certitude).value,
        cree_par=utilisateur,
    )
    db.add(participation)
    db.flush()
    return participation


def _personne_de(
    db: Session, saisie: SaisieParticipation
) -> tuple[Personne, VariantePersonne | None]:
    if saisie.personne_id is not None:
        personne = db.get(Personne, saisie.personne_id)
        if personne is None:
            raise ParticipationInvalide("Personne introuvable.")
        return personne, None
    rapprochement = rapprocher(db, saisie.nom)
    if rapprochement.ambigus:
        noms = ", ".join(p.forme_retenue for p in rapprochement.ambigus)
        raise ParticipationInvalide(
            f"« {saisie.nom} » est ambigu ({noms}) : fusionner ou préciser."
        )
    if rapprochement.personne is not None:
        return rapprochement.personne, rapprochement.variante
    try:
        return creer_personne(db, saisie.nom), None
    except PersonneInvalide as exc:
        raise ParticipationInvalide(str(exc)) from exc


# ---------------------------------------------------------------------------
# Compléter une pièce
# ---------------------------------------------------------------------------


def piece_de_item(db: Session, item: Item, piece_id: int) -> Piece:
    piece = db.get(Piece, piece_id)
    if piece is None or piece.item_id != item.id:
        raise EntiteIntrouvable(f"Pièce {piece_id} introuvable dans cet item.")
    return piece


def ajouter_participation_a_piece(
    db: Session,
    piece: Piece,
    saisie: SaisieParticipation,
    *,
    utilisateur: str | None = None,
) -> Participation:
    """Une personne de plus sur une pièce existante (un co-auteur), ou la
    même avec un autre rôle (un article texte et dessins d'une personne)."""
    personne, variante = _personne_de(db, saisie)
    role = valeur_index(db, VOCAB_ROLES, saisie.role)
    deja = db.scalar(
        select(Participation.id).where(
            Participation.piece_id == piece.id,
            Participation.personne_id == personne.id,
            Participation.role == role.code,
        )
    )
    if deja is not None:
        raise ParticipationInvalide(
            f"« {personne.forme_retenue} » a déjà ce rôle sur cette pièce."
        )
    participation = Participation(
        piece_id=piece.id,
        personne_id=personne.id,
        variante_id=variante.id if variante else None,
        role=role.code,
        certitude=Certitude(saisie.certitude).value,
        cree_par=utilisateur,
    )
    db.add(participation)
    db.flush()
    return participation


def ajouter_emplacement(
    db: Session,
    piece: Piece,
    fichier_id: int,
    *,
    page: int = 1,
    page_imprimee: str | None = None,
) -> Emplacement:
    """Une image de plus pour la pièce (un article sur plusieurs pages), à
    la suite des autres."""
    fichier = db.get(Fichier, fichier_id)
    if fichier is None or fichier.item_id != piece.item_id:
        raise ParticipationInvalide("Cette image n'appartient pas à l'item.")
    page = max(page, 1)
    if any(e.fichier_id == fichier.id and e.page == page for e in piece.emplacements):
        raise ParticipationInvalide("Cette image est déjà un emplacement de la pièce.")
    emplacement = Emplacement(
        piece_id=piece.id,
        fichier_id=fichier.id,
        page=page,
        ordre=max((e.ordre for e in piece.emplacements), default=0) + 1,
        page_imprimee=(page_imprimee or "").strip() or None,
    )
    db.add(emplacement)
    db.flush()
    db.refresh(piece)
    return emplacement


def retirer_emplacement(db: Session, piece: Piece, emplacement_id: int) -> None:
    emplacement = db.get(Emplacement, emplacement_id)
    if emplacement is None or emplacement.piece_id != piece.id:
        raise EntiteIntrouvable(f"Emplacement {emplacement_id} introuvable.")
    from archives_tool.api.services.index_zones import retirer_zone

    retirer_zone(db, emplacement)  # sa zone tracée depuis l'index part avec lui
    db.delete(emplacement)
    db.flush()
    db.refresh(piece)


@dataclass
class SaisiePiece:
    type_piece: str
    titre: str | None = None
    partie_de_id: int | None = None


def modifier_piece(
    db: Session,
    piece: Piece,
    saisie: SaisiePiece,
    *,
    version_attendue: int,
    utilisateur: str | None = None,
) -> None:
    """Type, titre et pièce parente (dans le même item, sans boucle)."""
    if piece.version != version_attendue:
        raise ConflitVersion(
            version_attendue=version_attendue, version_actuelle=piece.version
        )
    parent = _parent_valide(db, piece.item_id, piece.id, saisie.partie_de_id)
    piece.type = valeur_index(db, VOCAB_TYPES, saisie.type_piece).code
    piece.titre = (saisie.titre or "").strip() or None
    piece.partie_de_id = parent.id if parent else None
    piece.version += 1
    piece.modifie_le, piece.modifie_par = datetime.now(), utilisateur
    db.flush()


def _parent_valide(
    db: Session, item_id: int, piece_id: int | None, parent_id: int | None
) -> Piece | None:
    """La pièce parente demandée, si elle est du même item et n'est ni la
    pièce elle-même ni l'une de ses parties (pas de boucle)."""
    if parent_id is None:
        return None
    parent = db.get(Piece, parent_id)
    if parent is None or parent.item_id != item_id:
        raise ParticipationInvalide("La pièce parente n'est pas dans cet item.")
    ancetre: Piece | None = parent
    while ancetre is not None:
        if ancetre.id == piece_id:
            raise ParticipationInvalide(
                "Une pièce ne peut pas faire partie d'elle-même ni de ses parties."
            )
        ancetre = ancetre.partie_de
    return parent


def supprimer_participation(db: Session, item: Item, participation_id: int) -> None:
    """Retire une participation ; sa pièce part avec elle si elle n'en a
    plus d'autre et n'a pas de parties (ses parties restent, sans parent)."""
    participation = db.get(Participation, participation_id)
    if participation is None or participation.piece.item_id != item.id:
        raise EntiteIntrouvable(f"Participation {participation_id} introuvable.")
    piece = participation.piece
    db.delete(participation)
    db.flush()
    db.refresh(piece)
    if not piece.participations and not piece.parties:
        db.delete(piece)
        db.flush()


# ---------------------------------------------------------------------------
# Lecture : index d'un item, page d'une personne, index d'un périmètre
# ---------------------------------------------------------------------------


@dataclass
class LigneParticipation:
    participation: Participation
    personne: Personne
    forme_lue: str | None
    role: str
    certitude: str


@dataclass
class PieceIndex:
    piece: Piece
    type: str
    participations: list[LigneParticipation]
    emplacements: list[Emplacement]
    vignette_url: str | None = None
    #: La liseuse, ouverte sur la première image de la pièce (ou l'item).
    lien: str | None = None
    #: Rang dans l'arbre des pièces de l'item (0 : pas de parent affiché).
    profondeur: int = 0

    @property
    def roles(self) -> list[str]:
        return sorted({lp.role for lp in self.participations})


def lien_liseuse(item: Item, fichier: Fichier | None = None, page: int = 1) -> str:
    """La liseuse de l'item, sur ce fichier s'il est donné (sa position
    parmi les pages, ou hors séquence) et cette page d'un PDF."""
    base = f"/lire/{quote(item.fonds.cote)}/{quote(item.cote)}"
    if fichier is None:
        return base
    sequence = fichiers_pour_liseuse(item.fichiers)
    cible = (
        f"fichier={sequence.index(fichier) + 1}"
        if fichier in sequence
        else f"autre={fichier.id}"
    )
    return f"{base}?{cible}" + (f"&page={page}" if page > 1 else "")


def _completer(pi: PieceIndex, item: Item) -> None:
    pi.vignette_url = _vignette(pi.piece, item)
    e = pi.emplacements[0] if pi.emplacements else None
    pi.lien = lien_liseuse(item, e.fichier if e else None, e.page if e else 1)


def _vignette(piece: Piece, item: Item) -> str | None:
    """La première image de la pièce, sinon la première page de l'item."""
    if piece.emplacements:
        return resoudre_source_image(piece.emplacements[0].fichier).vignette_url
    pages = fichiers_pour_liseuse(item.fichiers)
    return resoudre_source_image(pages[0]).vignette_url if pages else None


def _ligne(db: Session, p: Participation, roles: dict[str, str]) -> LigneParticipation:
    forme = p.variante.forme if p.variante else None
    return LigneParticipation(
        participation=p,
        personne=p.personne,
        forme_lue=forme,
        role=roles.get(p.role, p.role),
        certitude=LIBELLES_CERTITUDE.get(p.certitude, p.certitude),
    )


def index_de_item(db: Session, item: Item) -> list[PieceIndex]:
    """Les pièces d'un item et leurs participations, dans l'ordre des pages,
    chaque pièce suivie de ses parties ; les pièces sans image (l'ours, un
    créateur sur l'item entier) à la fin."""
    roles, types = libelles(db, VOCAB_ROLES), libelles(db, VOCAB_TYPES)
    pieces = db.scalars(
        select(Piece)
        .where(Piece.item_id == item.id)
        .options(
            selectinload(Piece.emplacements).selectinload(Emplacement.fichier),
            selectinload(Piece.participations).selectinload(Participation.personne),
            selectinload(Piece.participations).selectinload(Participation.variante),
        )
    )
    resultat = [
        PieceIndex(
            piece=pc,
            type=types.get(pc.type, pc.type),
            participations=sorted(
                (_ligne(db, p, roles) for p in pc.participations),
                key=lambda lp: lp.personne.cle,
            ),
            emplacements=list(pc.emplacements),
        )
        for pc in pieces
    ]
    for pi in resultat:
        _completer(pi, item)
    return _en_arbre(resultat)


def _en_arbre(pieces: list[PieceIndex]) -> list[PieceIndex]:
    """Chaque pièce suivie de ses parties (récursivement), dans l'ordre des
    pages à chaque niveau."""
    ids = {pi.piece.id for pi in pieces}
    enfants: dict[int | None, list[PieceIndex]] = {}
    for pi in pieces:
        parent = pi.piece.partie_de_id if pi.piece.partie_de_id in ids else None
        enfants.setdefault(parent, []).append(pi)
    ordonnees: list[PieceIndex] = []

    def visiter(parent: int | None, profondeur: int) -> None:
        for pi in sorted(enfants.get(parent, []), key=_ordre_piece):
            pi.profondeur = profondeur
            ordonnees.append(pi)
            visiter(pi.piece.id, profondeur + 1)

    visiter(None, 0)
    return ordonnees


def _ordre_piece(pi: PieceIndex) -> tuple[int, int, int]:
    if not pi.emplacements:
        return (1, 0, pi.piece.id)
    e = pi.emplacements[0]
    return (0, e.fichier.ordre, pi.piece.id)


@dataclass
class EntreeIndex:
    personne: Personne
    nb_pieces: int
    roles: list[str] = field(default_factory=list)


def _items_du(fonds_id: int | None, collection_id: int | None) -> Select:
    requete = select(Item.id)
    if fonds_id is not None:
        requete = requete.where(Item.fonds_id == fonds_id)
    if collection_id is not None:
        requete = requete.where(filtre_perimetre(collection_id))
    return requete


@dataclass(frozen=True)
class FiltreIndex:
    """Un rôle et un type de pièce (codes), facultatifs."""

    role: str | None = None
    type_piece: str | None = None

    @property
    def actif(self) -> bool:
        return bool(self.role or self.type_piece)

    def params(self) -> dict[str, str]:
        """Pour une URL (`role`, `type`)."""
        return {k: v for k, v in (("role", self.role), ("type", self.type_piece)) if v}


def filtrer(requete: Select, filtre: FiltreIndex | None) -> Select:
    """Restreint une requête qui joint `Participation` et `Piece`."""
    if filtre and filtre.role:
        requete = requete.where(Participation.role == filtre.role)
    if filtre and filtre.type_piece:
        requete = requete.where(Piece.type == filtre.type_piece)
    return requete


def roles_et_types(
    db: Session, *, fonds_id: int | None = None, collection_id: int | None = None
) -> tuple[dict[str, str], dict[str, str]]:
    """Les rôles et les types de pièce présents dans le périmètre (code →
    libellé), pour proposer les filtres."""
    roles, types = libelles(db, VOCAB_ROLES), libelles(db, VOCAB_TYPES)
    lignes = db.execute(
        select(Participation.role, Piece.type)
        .join(Piece, Piece.id == Participation.piece_id)
        .where(Piece.item_id.in_(_items_du(fonds_id, collection_id)))
        .distinct()
    ).all()
    presents_r = {r: roles.get(r, r) for r, _ in lignes}
    presents_t = {ty: types.get(ty, ty) for _, ty in lignes}
    return (
        dict(sorted(presents_r.items(), key=lambda kv: kv[1].casefold())),
        dict(sorted(presents_t.items(), key=lambda kv: kv[1].casefold())),
    )


def index_perimetre(
    db: Session,
    *,
    fonds_id: int | None = None,
    collection_id: int | None = None,
    recherche: str | None = None,
    filtre: FiltreIndex | None = None,
) -> list[EntreeIndex]:
    """Les personnes d'un fonds, d'une collection (sous-collections
    comprises) ou de toute la base, avec le nombre de pièces où elles
    participent dans ce périmètre (et, si filtré, avec ce rôle, dans ce type
    de pièce). Rien n'est saisi à ce niveau : on remonte des items. Sans
    périmètre ni filtre, toute personne de l'index y est, même sans pièce
    (venue d'un tableau de personnes)."""
    roles = libelles(db, VOCAB_ROLES)
    requete = filtrer(
        select(
            Participation.personne_id,
            func.count(func.distinct(Participation.piece_id)),
            func.group_concat(func.distinct(Participation.role)),
        )
        .join(Piece, Piece.id == Participation.piece_id)
        .where(Piece.item_id.in_(_items_du(fonds_id, collection_id)))
        .group_by(Participation.personne_id),
        filtre,
    )
    comptes = {pid: (n, (r or "").split(",")) for pid, n, r in db.execute(requete)}
    toute_la_base = (
        fonds_id is None and collection_id is None and not (filtre and filtre.actif)
    )
    if toute_la_base:
        personnes = db.scalars(select(Personne))
    else:
        personnes = db.scalars(select(Personne).where(Personne.id.in_(comptes)))
    entrees = [
        EntreeIndex(
            personne=p,
            nb_pieces=comptes.get(p.id, (0, []))[0],
            roles=sorted({roles.get(r, r) for r in comptes.get(p.id, (0, []))[1] if r}),
        )
        for p in personnes
    ]
    if recherche:
        from archives_tool.api.services.index_personnes import cle_nom

        cle = cle_nom(recherche)
        entrees = [
            e
            for e in entrees
            if cle in e.personne.cle or any(cle in v.cle for v in e.personne.variantes)
        ]
    return sorted(entrees, key=lambda e: e.personne.cle)


# ---------------------------------------------------------------------------
# Export en tableur
# ---------------------------------------------------------------------------

COLONNES_EXPORT = [
    "personne",
    "forme lue",
    "naissance",
    "mort",
    "rôle",
    "certitude",
    "type de pièce",
    "titre de la pièce",
    "partie de",
    "fonds",
    "item",
    "titre de l'item",
    "fichier",
    "page",
    "page imprimée",
    "zone",
]


def lignes_export(
    db: Session,
    *,
    fonds_id: int | None = None,
    collection_id: int | None = None,
    filtre: FiltreIndex | None = None,
) -> list[dict[str, Any]]:
    """Une ligne par participation et par emplacement (une ligne sans
    fichier pour une pièce sans emplacement), restreintes par le filtre."""
    roles, types = libelles(db, VOCAB_ROLES), libelles(db, VOCAB_TYPES)
    requete = filtrer(
        select(Participation)
        .join(Piece, Piece.id == Participation.piece_id)
        .where(Piece.item_id.in_(_items_du(fonds_id, collection_id))),
        filtre,
    )
    participations = db.scalars(
        requete.options(
            selectinload(Participation.personne),
            selectinload(Participation.variante),
            selectinload(Participation.piece)
            .selectinload(Piece.item)
            .selectinload(Item.fonds),
            selectinload(Participation.piece)
            .selectinload(Piece.emplacements)
            .selectinload(Emplacement.fichier),
            selectinload(Participation.piece)
            .selectinload(Piece.emplacements)
            .selectinload(Emplacement.annotation),
        )
    )
    lignes: list[dict[str, Any]] = []
    for p in participations:
        piece, item = p.piece, p.piece.item
        base = {
            "personne": p.personne.forme_retenue,
            "forme lue": p.variante.forme if p.variante else "",
            "naissance": p.personne.naissance or "",
            "mort": p.personne.mort or "",
            "rôle": roles.get(p.role, p.role),
            "certitude": LIBELLES_CERTITUDE.get(p.certitude, p.certitude),
            "type de pièce": types.get(piece.type, piece.type),
            "titre de la pièce": piece.titre or "",
            "partie de": _designation(piece.partie_de, types),
            "fonds": item.fonds.cote,
            "item": item.cote,
            "titre de l'item": item.titre or "",
        }
        for e in piece.emplacements or [None]:
            lignes.append(
                {
                    **base,
                    "fichier": e.fichier.nom_fichier if e else "",
                    "page": e.page if e else "",
                    "page imprimée": (e.page_imprimee or "") if e else "",
                    # La zone de l'emplacement, en pixels de référence
                    # (`xywh=pixel:…` ou polygone SVG) ; vide : l'image entière.
                    "zone": e.annotation.selecteur if e and e.annotation else "",
                }
            )
    lignes.sort(
        key=lambda lg: (
            lg["personne"].casefold(),
            lg["fonds"],
            lg["item"],
            str(lg["page"]),
        )
    )
    return lignes


def _designation(piece: Piece | None, types: dict[str, str]) -> str:
    """« Type : titre » d'une pièce, pour l'export."""
    if piece is None:
        return ""
    libelle = types.get(piece.type, piece.type)
    return f"{libelle} : {piece.titre}" if piece.titre else libelle


# ---------------------------------------------------------------------------
# Retrait d'un lot d'import
# ---------------------------------------------------------------------------


def retirer_lot_import(db: Session, lot: LotIndex) -> BilanAnnulation:
    """Retire ce qu'un import a créé : ses pièces (avec leurs emplacements
    et participations), ses participations sur d'autres pièces, ses
    variantes, et ses personnes restées sans participation ni lien. Une
    personne du lot qui a reçu d'autres participations depuis est gardée."""
    bilan = BilanAnnulation()
    # Compter avant : les participations d'une pièce partent avec elle.
    n_part = db.scalar(
        select(func.count(Participation.id)).where(Participation.lot_id == lot.id)
    )
    pieces = list(db.scalars(select(Piece).where(Piece.lot_id == lot.id)))
    for piece in pieces:
        db.delete(piece)
    db.flush()
    db.execute(delete(Participation).where(Participation.lot_id == lot.id))
    n_var = db.execute(
        delete(VariantePersonne).where(VariantePersonne.lot_id == lot.id)
    ).rowcount
    db.flush()
    db.expire_all()
    personnes = 0
    for personne in db.scalars(select(Personne).where(Personne.lot_id == lot.id)):
        lie = db.scalar(
            select(func.count(LienPersonne.id)).where(
                (LienPersonne.personne_id == personne.id)
                | (LienPersonne.liee_id == personne.id)
            )
        )
        if personne.participations or lie:
            bilan.gardees.append(personne.forme_retenue)
            continue
        db.delete(personne)
        personnes += 1
    db.flush()
    bilan.retires = {
        "pièces": len(pieces),
        "participations": n_part,
        "variantes": n_var,
        "personnes": personnes,
    }
    return bilan


def lister_lots(db: Session, limite: int = 100) -> list[LotIndex]:
    return list(
        db.scalars(select(LotIndex).order_by(LotIndex.cree_le.desc()).limit(limite))
    )


# ---------------------------------------------------------------------------
# Créateurs Nakala proposés
# ---------------------------------------------------------------------------


@dataclass
class CreateurPropose:
    nom: str
    personne: Personne | None
    ambigus: list[Personne]
    #: La personne participe déjà à l'item.
    deja: bool


def createurs_proposes(db: Session, item: Item) -> list[CreateurPropose]:
    """Les créateurs déclarés sur Nakala, rapprochés des personnes de
    l'index ; rien n'est écrit tant qu'on ne valide pas."""
    noms = (item.metadonnees or {}).get("createurs") or []
    presents = set(
        db.scalars(
            select(Participation.personne_id)
            .join(Piece, Piece.id == Participation.piece_id)
            .where(Piece.item_id == item.id)
        )
    )
    proposes = []
    for nom in noms:
        if not isinstance(nom, str) or not nom.strip():
            continue
        r = rapprocher(db, nom)
        proposes.append(
            CreateurPropose(
                nom=nom.strip(),
                personne=r.personne,
                ambigus=r.ambigus,
                deja=r.personne is not None and r.personne.id in presents,
            )
        )
    return proposes
