"""Index de personnes (TRA-1, lot Index ; note de cadrage § 6).

- `Personne` : une forme retenue, ses variantes (graphies, signatures,
  pseudonymes, nom civil), ses dates, ses liens d'autorité et ses liens web.
- `LienPersonne` : un pseudonyme collectif (personne de genre `collectif`)
  lié à chacun de ses membres.
- `Piece` : ce qu'on repère dans un item (un dessin, un article, l'ours…) ;
  `Emplacement` : où elle se trouve (une image, une page de PDF), de 0 à n ;
  `Participation` : qui y a contribué, avec quel rôle et quelle certitude.
- `LotIndex` : un import, une fusion ou une suppression de personne,
  annulable en bloc (principe 4).

Les rôles et les types de pièce sont des valeurs de vocabulaires contrôlés
(`role_participation`, `type_piece`), créées au fil du travail (principe 9) :
on stocke leur code. Les échelles (revue, fonds) se calculent en remontant
l'item, jamais saisies. Couche ColleC : rien n'est poussé vers Nakala.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TracabiliteMixin

if TYPE_CHECKING:
    from .annotation import AnnotationRegion
    from .fichier import Fichier
    from .item import Item

#: Longueur des clés de rapprochement (forme sans accents ni casse).
LONGUEUR_CLE = 300


class Personne(Base, TracabiliteMixin):
    __tablename__ = "personne"

    id: Mapped[int] = mapped_column(primary_key=True)
    forme_retenue: Mapped[str] = mapped_column(Text, nullable=False)
    #: `cle_nom(forme_retenue)` : sert au rapprochement et au tri.
    cle: Mapped[str] = mapped_column(String(LONGUEUR_CLE), nullable=False, index=True)
    #: `GenrePersonne` : une personne, ou un collectif (pseudonyme partagé).
    genre: Mapped[str] = mapped_column(String(20), nullable=False, default="personne")
    #: Dates en texte libre (« 1927 », « vers 1930 »).
    naissance: Mapped[str | None] = mapped_column(String(30))
    mort: Mapped[str | None] = mapped_column(String(30))
    notes: Mapped[str | None] = mapped_column(Text)
    uri_idref: Mapped[str | None] = mapped_column(Text)
    uri_bnf: Mapped[str | None] = mapped_column(Text)
    uri_viaf: Mapped[str | None] = mapped_column(Text)
    uri_wikidata: Mapped[str | None] = mapped_column(Text)
    #: Autres liens web (encyclopédie, site d'auteur), une URL par entrée.
    liens: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)
    #: Lot d'import qui l'a créée (son annulation la retire si elle est
    #: restée sans participation).
    lot_id: Mapped[str | None] = mapped_column(String(36), index=True)

    variantes: Mapped[list[VariantePersonne]] = relationship(
        back_populates="personne",
        cascade="all, delete-orphan",
        order_by="VariantePersonne.cle",
    )
    participations: Mapped[list[Participation]] = relationship(
        back_populates="personne", cascade="all, delete-orphan"
    )

    __mapper_args__ = {
        "version_id_col": TracabiliteMixin.version,
        "version_id_generator": False,
    }


class VariantePersonne(Base):
    __tablename__ = "variante_personne"

    id: Mapped[int] = mapped_column(primary_key=True)
    personne_id: Mapped[int] = mapped_column(
        ForeignKey("personne.id", ondelete="CASCADE"), nullable=False, index=True
    )
    forme: Mapped[str] = mapped_column(Text, nullable=False)
    cle: Mapped[str] = mapped_column(String(LONGUEUR_CLE), nullable=False, index=True)
    #: `GenreVariante` : graphie, signature, monogramme, pseudonyme, nom civil.
    genre: Mapped[str] = mapped_column(String(20), nullable=False, default="graphie")
    lot_id: Mapped[str | None] = mapped_column(String(36), index=True)
    cree_le: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    personne: Mapped[Personne] = relationship(back_populates="variantes")

    __table_args__ = (
        UniqueConstraint("personne_id", "cle", name="uq_variante_personne_cle"),
    )


class LienPersonne(Base):
    """`personne` est le pseudonyme (collectif) de `liee` (`pseudonyme_de`)."""

    __tablename__ = "lien_personne"

    id: Mapped[int] = mapped_column(primary_key=True)
    personne_id: Mapped[int] = mapped_column(
        ForeignKey("personne.id", ondelete="CASCADE"), nullable=False, index=True
    )
    liee_id: Mapped[int] = mapped_column(
        ForeignKey("personne.id", ondelete="CASCADE"), nullable=False, index=True
    )
    type: Mapped[str] = mapped_column(
        String(30), nullable=False, default="pseudonyme_de"
    )
    cree_le: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )

    personne: Mapped[Personne] = relationship(foreign_keys=[personne_id])
    liee: Mapped[Personne] = relationship(foreign_keys=[liee_id])

    __table_args__ = (
        UniqueConstraint("personne_id", "liee_id", "type", name="uq_lien_personne"),
        CheckConstraint("personne_id <> liee_id", name="ck_lien_personne_distinct"),
    )


class Piece(Base, TracabiliteMixin):
    __tablename__ = "piece"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(
        ForeignKey("item.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Code d'une valeur du vocabulaire `type_piece`.
    type: Mapped[str] = mapped_column(String(120), nullable=False)
    titre: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    lot_id: Mapped[str | None] = mapped_column(String(36), index=True)
    #: Ligne d'origine d'une pièce importée (« fichier#ligne ») : relancer
    #: l'import ne la recrée pas.
    origine: Mapped[str | None] = mapped_column(Text)
    #: La pièce dont celle-ci fait partie (un dessin dans un article, les
    #: photos d'un entretien), dans le même item ; les participations restent
    #: sur chaque pièce (lot 2 bis, cadrage § 11).
    partie_de_id: Mapped[int | None] = mapped_column(
        ForeignKey("piece.id", ondelete="SET NULL"), index=True
    )

    item: Mapped[Item] = relationship()
    partie_de: Mapped[Piece | None] = relationship(
        remote_side="Piece.id", back_populates="parties"
    )
    parties: Mapped[list[Piece]] = relationship(
        back_populates="partie_de", passive_deletes=True
    )
    emplacements: Mapped[list[Emplacement]] = relationship(
        back_populates="piece",
        cascade="all, delete-orphan",
        order_by="Emplacement.ordre",
    )
    participations: Mapped[list[Participation]] = relationship(
        back_populates="piece", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("item_id", "origine", name="uq_piece_origine"),)


class Emplacement(Base):
    __tablename__ = "emplacement"

    id: Mapped[int] = mapped_column(primary_key=True)
    piece_id: Mapped[int] = mapped_column(
        ForeignKey("piece.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Ordre de lecture de la pièce (un article sur trois pages).
    ordre: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    fichier_id: Mapped[int] = mapped_column(
        ForeignKey("fichier.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: Page du fichier : 1 pour une image, *n* pour un PDF.
    page: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    #: Zone facultative (lot Annotorious).
    annotation_id: Mapped[int | None] = mapped_column(
        ForeignKey("annotation_region.id", ondelete="SET NULL")
    )
    #: Numéro de page imprimé, tel qu'on le lit (une étiquette).
    page_imprimee: Mapped[str | None] = mapped_column(String(30))

    piece: Mapped[Piece] = relationship(back_populates="emplacements")
    fichier: Mapped[Fichier] = relationship()
    annotation: Mapped[AnnotationRegion | None] = relationship()

    __table_args__ = (
        CheckConstraint("page >= 1", name="ck_emplacement_page_positive"),
    )


class Participation(Base, TracabiliteMixin):
    __tablename__ = "participation"

    id: Mapped[int] = mapped_column(primary_key=True)
    piece_id: Mapped[int] = mapped_column(
        ForeignKey("piece.id", ondelete="CASCADE"), nullable=False, index=True
    )
    personne_id: Mapped[int] = mapped_column(
        ForeignKey("personne.id", ondelete="CASCADE"), nullable=False, index=True
    )
    #: La forme lue sur la pièce, quand elle diffère de la forme retenue.
    variante_id: Mapped[int | None] = mapped_column(
        ForeignKey("variante_personne.id", ondelete="SET NULL")
    )
    #: Code d'une valeur du vocabulaire `role_participation`.
    role: Mapped[str] = mapped_column(String(120), nullable=False)
    #: `Certitude` : signée, attribuée, douteuse.
    certitude: Mapped[str] = mapped_column(
        String(20), nullable=False, default="attribuee"
    )
    lot_id: Mapped[str | None] = mapped_column(String(36), index=True)

    piece: Mapped[Piece] = relationship(back_populates="participations")
    personne: Mapped[Personne] = relationship(back_populates="participations")
    variante: Mapped[VariantePersonne | None] = relationship()

    __table_args__ = (
        UniqueConstraint("piece_id", "personne_id", "role", name="uq_participation"),
    )


class LotIndex(Base):
    """Un import d'index, une fusion ou une suppression de personne,
    annulable en bloc."""

    __tablename__ = "lot_index"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    #: `FormeLot` : tableau, ours, personnes, fusion, suppression.
    forme: Mapped[str] = mapped_column(String(20), nullable=False)
    #: Ce qui a été lu (profil, fichiers) ou fusionné, en clair.
    source: Mapped[str] = mapped_column(Text, nullable=False)
    #: Ce que le lot a créé (comptes), pour le journal.
    bilan: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    #: De quoi défaire une fusion (la personne absorbée et ce qui l'a suivie)
    #: ou une suppression (la personne et ce qui est parti avec elle).
    donnees: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    cree_le: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    cree_par: Mapped[str | None] = mapped_column(Text)
    annule_le: Mapped[datetime | None] = mapped_column(DateTime)
    annule_par: Mapped[str | None] = mapped_column(Text)

    @property
    def annule(self) -> bool:
        return self.annule_le is not None
