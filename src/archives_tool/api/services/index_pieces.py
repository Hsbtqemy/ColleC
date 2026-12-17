"""Pièces et participations de l'index (TRA-1, lot Index ; cadrage § 6).

Saisie à la main (sans zone : un emplacement désigne une image entière ou une
page de PDF), page d'une personne (chaque pièce une fois, groupée par fonds
et par item), index d'un fonds ou d'une collection (calculé en remontant les
collections), export en tableur, retrait d'un lot d'import, créateurs Nakala
proposés. Les rôles et les types de pièce sont des valeurs de vocabulaires
créées au fil du travail (principe 9).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from sqlalchemy import Select, delete, func, select
from sqlalchemy.orm import Session, selectinload

from archives_tool.api.services._erreurs import EntiteIntrouvable, FormulaireInvalide
from archives_tool.api.services.arbre_collections import filtre_perimetre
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
    Fonds,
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
    pass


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
    piece = Piece(
        item_id=item.id,
        type=type_piece.code,
        titre=(saisie.titre or "").strip() or None,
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


def supprimer_participation(db: Session, item: Item, participation_id: int) -> None:
    """Retire une participation ; sa pièce part avec elle si elle n'en a
    plus d'autre."""
    participation = db.get(Participation, participation_id)
    if participation is None or participation.piece.item_id != item.id:
        raise EntiteIntrouvable(f"Participation {participation_id} introuvable.")
    piece = participation.piece
    db.delete(participation)
    db.flush()
    db.refresh(piece)
    if not piece.participations:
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
    """Les pièces d'un item et leurs participations, dans l'ordre des pages."""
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
    resultat.sort(key=_ordre_piece)
    return resultat


def _ordre_piece(pi: PieceIndex) -> tuple[int, int, int]:
    if not pi.emplacements:
        return (0, 0, pi.piece.id)
    e = pi.emplacements[0]
    return (1, e.fichier.ordre, pi.piece.id)


@dataclass
class ItemDePersonne:
    item: Item
    pieces: list[PieceIndex]


@dataclass
class FondsDePersonne:
    fonds: Fonds
    items: list[ItemDePersonne]

    @property
    def nb_pieces(self) -> int:
        return sum(len(i.pieces) for i in self.items)


def pieces_de_personne(db: Session, personne: Personne) -> list[FondsDePersonne]:
    """Chaque pièce où la personne participe, **une fois** (ses rôles
    réunis), groupée par fonds puis par item, avec une vignette."""
    roles, types = libelles(db, VOCAB_ROLES), libelles(db, VOCAB_TYPES)
    participations = db.scalars(
        select(Participation)
        .where(Participation.personne_id == personne.id)
        .options(
            selectinload(Participation.piece)
            .selectinload(Piece.item)
            .selectinload(Item.fonds),
            selectinload(Participation.piece)
            .selectinload(Piece.emplacements)
            .selectinload(Emplacement.fichier),
            selectinload(Participation.variante),
        )
    )
    par_piece: dict[int, PieceIndex] = {}
    for p in participations:
        pi = par_piece.get(p.piece_id)
        if pi is None:
            pi = par_piece[p.piece_id] = PieceIndex(
                piece=p.piece,
                type=types.get(p.piece.type, p.piece.type),
                participations=[],
                emplacements=list(p.piece.emplacements),
            )
        pi.participations.append(_ligne(db, p, roles))
    par_item: dict[int, ItemDePersonne] = {}
    for pi in par_piece.values():
        item = pi.piece.item
        _completer(pi, item)
        par_item.setdefault(item.id, ItemDePersonne(item, [])).pieces.append(pi)
    par_fonds: dict[int, FondsDePersonne] = {}
    for ip in sorted(par_item.values(), key=lambda i: i.item.cote):
        ip.pieces.sort(key=_ordre_piece)
        par_fonds.setdefault(
            ip.item.fonds_id, FondsDePersonne(ip.item.fonds, [])
        ).items.append(ip)
    return sorted(par_fonds.values(), key=lambda f: f.fonds.cote)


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


def index_perimetre(
    db: Session,
    *,
    fonds_id: int | None = None,
    collection_id: int | None = None,
    recherche: str | None = None,
) -> list[EntreeIndex]:
    """Les personnes d'un fonds, d'une collection (sous-collections
    comprises) ou de toute la base, avec le nombre de pièces où elles
    participent dans ce périmètre. Rien n'est saisi à ce niveau : on remonte
    des items. Sans périmètre, toute personne de l'index y est, même sans
    pièce (venue d'un tableau de personnes)."""
    roles = libelles(db, VOCAB_ROLES)
    requete = (
        select(
            Participation.personne_id,
            func.count(func.distinct(Participation.piece_id)),
            func.group_concat(func.distinct(Participation.role)),
        )
        .join(Piece, Piece.id == Participation.piece_id)
        .where(Piece.item_id.in_(_items_du(fonds_id, collection_id)))
        .group_by(Participation.personne_id)
    )
    comptes = {pid: (n, (r or "").split(",")) for pid, n, r in db.execute(requete)}
    toute_la_base = fonds_id is None and collection_id is None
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
    "fonds",
    "item",
    "titre de l'item",
    "fichier",
    "page",
    "page imprimée",
]


def lignes_export(
    db: Session, *, fonds_id: int | None = None, collection_id: int | None = None
) -> list[dict[str, Any]]:
    """Une ligne par participation et par emplacement (une ligne sans
    fichier pour une pièce sans emplacement)."""
    roles, types = libelles(db, VOCAB_ROLES), libelles(db, VOCAB_TYPES)
    participations = db.scalars(
        select(Participation)
        .join(Piece, Piece.id == Participation.piece_id)
        .where(Piece.item_id.in_(_items_du(fonds_id, collection_id)))
        .options(
            selectinload(Participation.personne),
            selectinload(Participation.variante),
            selectinload(Participation.piece)
            .selectinload(Piece.item)
            .selectinload(Item.fonds),
            selectinload(Participation.piece)
            .selectinload(Piece.emplacements)
            .selectinload(Emplacement.fichier),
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


# ---------------------------------------------------------------------------
# Retrait d'un lot d'import
# ---------------------------------------------------------------------------


def retirer_lot_import(db: Session, lot: LotIndex) -> BilanAnnulation:
    """Retire ce qu'un import a créé : ses pièces (avec leurs emplacements
    et participations), ses participations sur d'autres pièces, ses
    variantes, et ses personnes restées sans participation ni lien. Une
    personne du lot qui a reçu d'autres participations depuis est gardée."""
    bilan = BilanAnnulation()
    pieces = list(db.scalars(select(Piece).where(Piece.lot_id == lot.id)))
    for piece in pieces:
        db.delete(piece)
    db.flush()
    n_part = db.execute(
        delete(Participation).where(Participation.lot_id == lot.id)
    ).rowcount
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
