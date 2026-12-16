"""Modèle Fichier (scan rattaché à un item)."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import TYPE_CHECKING

from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .enums import EtatFichier, RoleFichier, TypePage

if TYPE_CHECKING:
    from .annotation import AnnotationRegion
    from .item import Item
    from .journal import OperationFichier
    from .page_fichier import PageFichier


def normaliser_transcription(valeur: str | None) -> str | None:
    """Normalise une transcription par fichier (`description_externe`, S7) :
    None ou espaces seuls → None. Une transcription blanche n'existe pas.

    Source **unique** de cette invariante métier, partagée par la route
    d'édition (à l'écriture) et le service de push (comparaison locale ↔
    distante) — pour éviter qu'un strip→None diverge entre les deux et
    masque (ou invente) une divergence de transcription.
    """
    if valeur is None:
        return None
    valeur = valeur.strip()
    return valeur or None


def deduire_role(nom_fichier: str | None) -> str:
    """Rôle d'un fichier déduit de son nom (TRA-1, cadrage § 3) : une image
    est une `page`, un PDF un `document`, le reste une `annexe` (tableur,
    JSON, texte…). Sans extension : `page`, comme le bénéfice du doute de
    `est_extension_image_iiif`. Le rôle reste modifiable ensuite."""
    from archives_tool.files.nakala import est_extension_image_iiif

    if est_extension_image_iiif(nom_fichier):
        return RoleFichier.PAGE.value
    if (nom_fichier or "").lower().endswith(".pdf"):
        return RoleFichier.DOCUMENT.value
    return RoleFichier.ANNEXE.value


def fichiers_pour_liseuse(fichiers: Iterable[Fichier]) -> list[Fichier]:
    """Fichiers que la liseuse montre, dans l'ordre : les pages ; à défaut
    (un item fait d'un seul PDF), les documents ; à défaut, tout. Les autres
    fichiers s'offrent au téléchargement (TRA-1, cadrage § 3)."""
    tries = sorted(fichiers, key=lambda f: f.ordre)
    for role in (RoleFichier.PAGE.value, RoleFichier.DOCUMENT.value):
        retenus = [f for f in tries if f.role == role]
        if retenus:
            return retenus
    return tries


def _role_par_defaut(context) -> str:  # noqa: ANN001 — contexte SQLAlchemy
    """Défaut de `Fichier.role` à l'insertion, déduit du nom : couvre d'un coup
    le rapatriement, l'import, ShareDocs et la démo."""
    return deduire_role(context.get_current_parameters().get("nom_fichier"))


class Fichier(Base):
    __tablename__ = "fichier"

    id: Mapped[int] = mapped_column(primary_key=True)
    # ON DELETE CASCADE en parité avec les FK sœurs (Item.fonds_id,
    # item_collection, annotation_region.fichier_id) : défense en profondeur
    # SQL si un futur delete() Core/bulk contourne la cascade ORM
    # `Item.fichiers` (cascade="all, delete-orphan").
    item_id: Mapped[int] = mapped_column(
        ForeignKey("item.id", ondelete="CASCADE"), nullable=False
    )

    # Le fichier original peut être local (racine + chemin_relatif),
    # exclusivement sur Nakala (iiif_url_nakala) ou les deux. Au moins
    # une source doit être renseignée — voir CHECK ci-dessous.
    racine: Mapped[str | None] = mapped_column(String(100))
    chemin_relatif: Mapped[str | None] = mapped_column(Text)
    nom_fichier: Mapped[str] = mapped_column(String(500), nullable=False)

    # Sources d'images résolues à l'affichage. Aperçu/vignette
    # remplis par derivatives ; iiif_url_nakala renseigné lors d'un
    # dépôt ou d'un import depuis Nakala.
    apercu_chemin: Mapped[str | None] = mapped_column(Text)
    vignette_chemin: Mapped[str | None] = mapped_column(Text)
    iiif_url_nakala: Mapped[str | None] = mapped_column(Text)

    hash_sha256: Mapped[str | None] = mapped_column(String(64))
    #: SHA-1 calculé par Nakala à l'upload (`POST /datas/uploads`) ou
    #: lu sur un fichier matérialisé via `rapatrier`. C'est l'identité
    #: du fichier côté Nakala — sert au versioning fichiers (P3+ du
    #: backlog `nakala-depot-future.md` difficulté #4) : on réconcilie
    #: `Fichier` ColleC ↔ entrée `files[i]` Nakala par cette colonne.
    #:
    #: **Distinct de `hash_sha256`** : algorithmes différents (SHA-1 vs
    #: SHA-256), sémantiques distinctes — ne pas comparer l'un à l'autre.
    #: `hash_sha256` reste la source de vérité ColleC pour l'intégrité
    #: disque ; `sha1_nakala` est purement l'identifiant Nakala.
    #:
    #: `None` pour les fichiers jamais déposés ni pullés depuis Nakala
    #: (cas normal d'un fichier purement local).
    sha1_nakala: Mapped[str | None] = mapped_column(String(40))
    taille_octets: Mapped[int | None] = mapped_column(Integer)
    format: Mapped[str | None] = mapped_column(String(20))
    largeur_px: Mapped[int | None] = mapped_column(Integer)
    hauteur_px: Mapped[int | None] = mapped_column(Integer)

    ordre: Mapped[int] = mapped_column(Integer, nullable=False)
    type_page: Mapped[str] = mapped_column(
        String(30), nullable=False, default=TypePage.PAGE.value
    )
    folio: Mapped[str | None] = mapped_column(String(20))
    #: Rôle dans l'item (`RoleFichier`), couche ColleC : déduit du nom à la
    #: création, modifiable. La liseuse ne montre que les pages.
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=_role_par_defaut,
        server_default=RoleFichier.PAGE.value,
    )

    etat: Mapped[str] = mapped_column(
        String(20), nullable=False, default=EtatFichier.ACTIF.value
    )
    derive_genere: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes_techniques: Mapped[str | None] = mapped_column(Text)
    #: Transcription / description **publique** du fichier (S7), destinée à
    #: accompagner le scan côté Nakala (champ `description` par fichier) et à
    #: l'indexation textuelle future. Round-trip **API** validé (sondes H11 +
    #: périmètre 2026-06-15) ; côté ColleC, **capture au pull faite**, **push
    #: à venir** (intégration S7 différée, cf. backlog). Texte libre : Nakala
    #: n'accepte AUCUNE
    #: métadonnée structurée par fichier au-delà de `description` +
    #: `embargoed` (cf. nakala-savoir-api §4). **Distinct** de
    #: `notes_techniques` (interne, jamais exporté) et de `Item.description`
    #: (niveau donnée). `None` = pas de transcription.
    description_externe: Mapped[str | None] = mapped_column(Text)
    # Métadonnées libres par-fichier — pendant de `Item.metadonnees`.
    # Sert aux champs propres à un scan (URLs Nakala data/embed/preview/thumb,
    # hash dupliqués, infos techniques import) qui ne rentrent pas dans
    # les colonnes dédiées. En granularité fichier, chaque ligne du
    # tableur peut porter ses propres valeurs sans déclencher de
    # warning de divergence à la fusion (cf. `_grouper_par_cote`).
    metadonnees: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    ajoute_le: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    ajoute_par: Mapped[str | None] = mapped_column(Text)
    modifie_le: Mapped[datetime | None] = mapped_column(DateTime)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    item: Mapped[Item] = relationship(back_populates="fichiers")
    operations: Mapped[list[OperationFichier]] = relationship(back_populates="fichier")
    annotations: Mapped[list["AnnotationRegion"]] = relationship(
        back_populates="fichier",
        cascade="all, delete-orphan",
        order_by="AnnotationRegion.cree_le",
    )
    pages: Mapped[list["PageFichier"]] = relationship(
        back_populates="fichier",
        cascade="all, delete-orphan",
        order_by="PageFichier.numero",
    )

    __table_args__ = (
        UniqueConstraint("racine", "chemin_relatif", name="uq_fichier_chemin"),
        UniqueConstraint("item_id", "ordre", name="uq_fichier_item_ordre"),
        # Au moins une source originale doit exister. apercu_chemin
        # et vignette_chemin sont des dérivés régénérables, ils ne
        # comptent pas comme source primaire.
        CheckConstraint(
            "chemin_relatif IS NOT NULL OR iiif_url_nakala IS NOT NULL",
            name="ck_fichier_source_au_moins_une",
        ),
        Index("ix_fichier_item", "item_id"),
        Index("ix_fichier_hash", "hash_sha256"),
        Index("ix_fichier_sha1_nakala", "sha1_nakala"),
        Index("ix_fichier_nom", "nom_fichier"),
        Index("ix_fichier_etat", "etat"),
    )
