"""Page d'un fichier et son texte (TRA-1, lot Texte).

Une ligne par page qui porte quelque chose (texte aujourd'hui ; zones et
emplacements aux lots suivants) : on ne crée pas les pages d'avance. Page 1
pour une image ; la page *n* d'un PDF sinon. Couche ColleC : jamais poussée
vers Nakala, `Fichier.description_externe` reste la description du fichier
sur Nakala (note de cadrage `texte-index-annotation-cadrage.md` §§ 3-4).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TracabiliteMixin

if TYPE_CHECKING:
    from .fichier import Fichier


class PageFichier(Base, TracabiliteMixin):
    __tablename__ = "page_fichier"

    id: Mapped[int] = mapped_column(primary_key=True)
    fichier_id: Mapped[int] = mapped_column(
        ForeignKey("fichier.id", ondelete="CASCADE"), nullable=False
    )
    numero: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    #: Espace de référence des coordonnées (cadrage § 3) : les pixels de
    #: l'image, ou la page de PDF rendue à 300 dpi. Vide tant qu'aucune zone
    #: n'en a besoin (lot Annotorious).
    largeur_px: Mapped[int | None] = mapped_column(Integer)
    hauteur_px: Mapped[int | None] = mapped_column(Integer)

    #: Texte de la page, en ordre de lecture, normalisé (NFC, césures
    #: recollées). `None` : pas de texte.
    texte: Mapped[str | None] = mapped_column(Text)
    #: Qui l'a écrit en dernier : `SourceTexte` ou `ocr:<moteur>`.
    texte_source: Mapped[str | None] = mapped_column(String(30))
    #: Extracteur ou moteur et sa version, et la provenance (le PDF et sa
    #: page quand le texte est venu d'un PDF apparié à des images).
    texte_moteur: Mapped[str | None] = mapped_column(Text)
    #: Vrai dès qu'une personne a saisi ou retouché le texte : aucune passe
    #: automatique ne l'écrase plus.
    texte_touche: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    #: Verrou contre les passes automatiques (la saisie reste permise).
    verrouillee_le: Mapped[datetime | None] = mapped_column(DateTime)
    verrouillee_par: Mapped[str | None] = mapped_column(Text)

    fichier: Mapped[Fichier] = relationship(back_populates="pages")

    __mapper_args__ = {
        "version_id_col": TracabiliteMixin.version,
        "version_id_generator": False,
    }

    __table_args__ = (
        UniqueConstraint("fichier_id", "numero", name="uq_page_fichier_numero"),
        CheckConstraint("numero >= 1", name="ck_page_fichier_numero_positif"),
    )

    @property
    def verrouillee(self) -> bool:
        return self.verrouillee_le is not None
