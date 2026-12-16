"""Modèle Collection — un classement publiable.

Distinct du Fonds : la Collection est ce qui sera publié sur Nakala
(une sélection d'items pour une présentation, un thème, un export).

Deux types :
- MIROIR : créée automatiquement avec un Fonds, regroupe par défaut
  tous les items du fonds. Toujours rattachée à un fonds.
- LIBRE : créée manuellement. Peut être rattachée à un fonds ou
  rester transversale (`fonds_id IS NULL`).

Une Collection peut contenir des items provenant de plusieurs fonds
si elle est libre — la liaison N-N passe par `item_collection`.

Une collection libre peut avoir une collection **parente** (`parent_id`,
facultatif) : séries, sous-séries, titres d'un fonds de presse
(docs/developpeurs/structure-projet.md § 3). Seule l'appartenance directe
d'un item est enregistrée ; l'appartenance aux ancêtres se calcule.

Invariants (la couche service les garantit) :
- Une cote est unique au sein d'un fonds donné, mais peut se répéter
  entre fonds (deux fonds peuvent avoir une collection « OEUVRES »).
- La cote du fonds et celle de sa miroir sont volontairement
  identiques (fonds HK ↔ collection miroir HK).
- Le parent appartient au même fonds (ou est transversal comme
  l'enfant) ; pas de cycle ; la miroir n'est ni parent ni enfant ; une
  collection qui a des enfants ne se supprime pas.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TracabiliteMixin
from .enums import PhaseChantier, TypeCollection

if TYPE_CHECKING:
    from .collaborateur import CollaborateurCollection
    from .fonds import Fonds
    from .item import Item
    from .profil import ChampPersonnalise


class Collection(Base, TracabiliteMixin):
    __tablename__ = "collection"

    # Verrou optimiste fort (cf. Item).
    __mapper_args__ = {
        "version_id_col": TracabiliteMixin.version,
        "version_id_generator": False,
    }

    id: Mapped[int] = mapped_column(primary_key=True)
    cote: Mapped[str] = mapped_column(String(64), nullable=False)
    titre: Mapped[str] = mapped_column(String(500), nullable=False)
    # Titre envoyé à Nakala. Vide : calculé depuis l'arbre à chaque dépôt
    # (`arbre_collections.titre_nakala_effectif`) ; rempli : envoyé tel quel.
    titre_nakala: Mapped[str | None] = mapped_column(String(500))

    description: Mapped[str | None] = mapped_column(Text)
    description_publique: Mapped[str | None] = mapped_column(Text)
    description_interne: Mapped[str | None] = mapped_column(Text)

    type_collection: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=TypeCollection.LIBRE.value,
    )

    # ON DELETE SET NULL : les collections libres rattachées au fonds
    # supprimé deviennent transversales. La miroir, qui ne peut pas
    # avoir fonds_id NULL (CHECK), doit être supprimée explicitement
    # par le service avant le fonds.
    fonds_id: Mapped[int | None] = mapped_column(
        ForeignKey("fonds.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Collection parente (facultative). RESTRICT : une collection qui a
    # des enfants ne se supprime pas ; le service le dit avant, en
    # nommant les enfants (structure-projet.md § 3).
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("collection.id", ondelete="RESTRICT"),
        nullable=True,
    )

    phase: Mapped[str] = mapped_column(
        String(20), nullable=False, default=PhaseChantier.CATALOGAGE.value
    )

    doi_nakala: Mapped[str | None] = mapped_column(Text)
    # Droits de la clé Nakala sur la collection (ORG-1) : False = on ne peut
    # ni corriger son titre ni y ranger ou retirer des données ; None = pas
    # liée ou inconnu, traitée comme modifiable.
    nakala_modifiable: Mapped[bool | None] = mapped_column(Boolean)

    personnalite_associee: Mapped[str | None] = mapped_column(String(255))
    responsable_archives: Mapped[str | None] = mapped_column(String(255))

    fonds: Mapped[Fonds | None] = relationship(back_populates="collections")
    parent: Mapped[Collection | None] = relationship(
        remote_side="Collection.id", back_populates="enfants"
    )
    enfants: Mapped[list[Collection]] = relationship(
        back_populates="parent",
        order_by="Collection.titre",
        passive_deletes=True,
    )
    items: Mapped[list[Item]] = relationship(
        secondary="item_collection",
        back_populates="collections",
    )
    champs_personnalises: Mapped[list[ChampPersonnalise]] = relationship(
        back_populates="collection", cascade="all, delete-orphan"
    )
    collaborateurs: Mapped[list[CollaborateurCollection]] = relationship(
        back_populates="collection",
        cascade="all, delete-orphan",
        order_by="CollaborateurCollection.cree_le",
    )

    __table_args__ = (
        # Cote unique par fonds (les collections transversales partagent
        # un slot `fonds_id IS NULL` — SQLite traite NULL comme distinct,
        # donc l'unicité ne se déclenche pas pour les transversales).
        Index("ix_collection_fonds_cote", "fonds_id", "cote", unique=True),
        Index("ix_collection_cote", "cote"),
        Index("ix_collection_titre", "titre"),
        Index("ix_collection_fonds_id", "fonds_id"),
        Index("ix_collection_parent_id", "parent_id"),
        UniqueConstraint("doi_nakala", name="uq_collection_doi_nakala"),
        Index("ix_collection_doi_nakala", "doi_nakala"),
        # Une miroir doit toujours pointer vers son fonds.
        CheckConstraint(
            "(type_collection = 'libre') OR (fonds_id IS NOT NULL)",
            name="ck_collection_miroir_a_fonds",
        ),
        CheckConstraint(
            "parent_id IS NULL OR parent_id <> id",
            name="ck_collection_parent_pas_soi",
        ),
    )

    # Helpers de typage : évitent la duplication
    # `c.type_collection == TypeCollection.MIROIR.value` dans les
    # consommateurs (services, rendus, contrôles qa). Définis ici une
    # fois pour rester cohérents avec le CHECK + l'invariant 1.
    @property
    def nakala_en_lecture_seule(self) -> bool:
        """La clé Nakala n'a pas le droit de modifier la collection (celle
        d'un autre déposant) : ColleC n'y écrit rien (ORG-1)."""
        return self.nakala_modifiable is False

    @property
    def est_miroir(self) -> bool:
        return self.type_collection == TypeCollection.MIROIR.value

    @property
    def est_transversale(self) -> bool:
        return self.fonds_id is None and not self.est_miroir

    @property
    def est_libre_rattachee(self) -> bool:
        return not self.est_miroir and self.fonds_id is not None
