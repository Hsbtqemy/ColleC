"""Modèle Item (unité de catalogage).

Un item appartient à exactement un Fonds (le matériel brut dont il
est extrait). Il peut figurer dans plusieurs Collections via la
liaison N-N `item_collection` — typiquement la miroir de son fonds
plus 0..N collections libres.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TracabiliteMixin
from .enums import EtatCatalogage

if TYPE_CHECKING:
    from .collection import Collection
    from .etiquette import Etiquette
    from .externe import LienExterneItem
    from .fichier import Fichier
    from .fonds import Fonds
    from .journal import ModificationItem


class Item(Base, TracabiliteMixin):
    __tablename__ = "item"

    # Verrou optimiste fort : SQLAlchemy ajoute `AND version=?` aux
    # UPDATE et lève `StaleDataError` si 0 ligne matche. Permet de
    # détecter une écriture concurrente cross-process — sans ça, deux
    # uvicorn frappant la même base partagée (WebDAV) pourraient
    # écraser silencieusement les modifications de l'autre.
    # `version_id_generator=False` : on garde l'incrément manuel côté
    # service (cohérent avec le check applicatif sur formulaire.version).
    __mapper_args__ = {
        "version_id_col": TracabiliteMixin.version,
        "version_id_generator": False,
    }

    id: Mapped[int] = mapped_column(primary_key=True)
    fonds_id: Mapped[int] = mapped_column(
        ForeignKey("fonds.id", ondelete="CASCADE"),
        nullable=False,
    )

    cote: Mapped[str] = mapped_column(String(128), nullable=False)
    numero: Mapped[str | None] = mapped_column(String(50))
    numero_tri: Mapped[int | None] = mapped_column(Integer)

    titre: Mapped[str | None] = mapped_column(Text)
    date: Mapped[str | None] = mapped_column(String(50))
    annee: Mapped[int | None] = mapped_column(Integer)

    type_coar: Mapped[str | None] = mapped_column(String(200))
    langue: Mapped[str | None] = mapped_column(String(10))

    # DOI Nakala : unique pour l'item lui-même ; non-unique pour le
    # rattachement à une collection Nakala partagée par plusieurs items.
    doi_nakala: Mapped[str | None] = mapped_column(Text)
    doi_collection_nakala: Mapped[str | None] = mapped_column(Text)
    # Droits de la clé Nakala sur la donnée (ORG-1) : False = couche Nakala
    # en lecture seule ; None = pas lié ou inconnu, traité comme modifiable.
    nakala_modifiable: Mapped[bool | None] = mapped_column(Boolean)
    # Ordre des pages tenu dans ColleC (ORD-1) : posé quand ColleC remet les
    # pages dans l'ordre ; la mise à jour depuis Nakala n'impose plus alors
    # l'ordre de Nakala. Vide : l'ordre suit Nakala.
    ordre_local_le: Mapped[datetime | None] = mapped_column(DateTime)

    description: Mapped[str | None] = mapped_column(Text)
    metadonnees: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    etat_catalogage: Mapped[str] = mapped_column(
        String(30), nullable=False, default=EtatCatalogage.BROUILLON.value
    )
    notes_internes: Mapped[str | None] = mapped_column(Text)

    fonds: Mapped[Fonds] = relationship(back_populates="items")
    collections: Mapped[list[Collection]] = relationship(
        secondary="item_collection",
        back_populates="items",
    )
    fichiers: Mapped[list[Fichier]] = relationship(
        back_populates="item",
        cascade="all, delete-orphan",
        order_by="Fichier.ordre",
    )
    modifications: Mapped[list[ModificationItem]] = relationship(
        back_populates="item", cascade="all, delete-orphan"
    )
    etiquettes: Mapped[list[Etiquette]] = relationship(
        secondary="item_etiquette", back_populates="items", order_by="Etiquette.libelle"
    )
    liens_externes: Mapped[list[LienExterneItem]] = relationship(
        back_populates="item", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("fonds_id", "cote", name="uq_item_fonds_cote"),
        UniqueConstraint("doi_nakala", name="uq_item_doi_nakala"),
        CheckConstraint(
            "etat_catalogage IN "
            "('brouillon', 'a_verifier', 'verifie', 'valide', 'a_corriger')",
            name="ck_item_etat_catalogage",
        ),
        Index("ix_item_fonds_id", "fonds_id"),
        Index("ix_item_annee", "annee"),
        Index("ix_item_etat", "etat_catalogage"),
        Index("ix_item_doi_nakala", "doi_nakala"),
        Index("ix_item_doi_collection_nakala", "doi_collection_nakala"),
    )

    @property
    def nakala_en_lecture_seule(self) -> bool:
        """La clé Nakala n'a pas le droit de modifier la donnée : sa couche
        Nakala (métadonnées, fichiers) ne s'édite pas et ne se pousse pas.
        La ranger dans une collection reste possible : cela dépend des droits
        sur la collection (ORG-1, sonde du 2026-12-16)."""
        return self.nakala_modifiable is False
