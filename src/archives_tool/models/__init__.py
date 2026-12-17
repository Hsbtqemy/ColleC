"""Modèles SQLAlchemy de l'application.

Découpage par domaine ; les imports ci-dessous enregistrent toutes les
classes sur `Base.metadata` pour Alembic et `create_all`.
"""

from __future__ import annotations

from .annotation import AnnotationRegion
from .base import Base, TracabiliteMixin
from .collaborateur import CollaborateurCollection
from .collaborateur_fonds import CollaborateurFonds
from .collection import Collection
from .enums import (
    LIBELLES_CERTITUDE,
    LIBELLES_GENRE_VARIANTE,
    LIBELLES_PHASE,
    LIBELLES_ROLE,
    Certitude,
    EtatCatalogage,
    EtatFichier,
    FormeLot,
    GenrePersonne,
    GenreVariante,
    PhaseChantier,
    RoleFichier,
    RoleCollaborateur,
    SourceTexte,
    StatutOperation,
    TypeChamp,
    TypeCollection,
    TypeLienPersonne,
    TypeOperationFichier,
    TypePage,
    TypeRelationExterne,
)
from .etiquette import Etiquette, ItemEtiquette
from .externe import LienExterneItem, RessourceExterne, SourceExterne
from .fichier import (
    Fichier,
    deduire_role,
    fichiers_pour_liseuse,
    normaliser_transcription,
)
from .fonds import Fonds
from .index import (
    Emplacement,
    LienPersonne,
    LotIndex,
    Participation,
    Personne,
    Piece,
    VariantePersonne,
)
from .item import Item
from .item_collection import ItemCollection
from .journal import (
    LotOrdre,
    ModificationItem,
    OperationEntite,
    OperationFichier,
    OperationImport,
    OperationPushNakala,
)
from .page_fichier import PageFichier
from .preferences import PreferencesAffichage
from .profil import ChampPersonnalise, ValeurControlee, Vocabulaire
from .session_import import ETAPES_IMPORT, SessionImport
from .utilisateur import Utilisateur

__all__ = [
    "AnnotationRegion",
    "Base",
    "TracabiliteMixin",
    "Fonds",
    "Collection",
    "CollaborateurCollection",
    "CollaborateurFonds",
    "Item",
    "ItemCollection",
    "Etiquette",
    "ItemEtiquette",
    "Fichier",
    "normaliser_transcription",
    "deduire_role",
    "fichiers_pour_liseuse",
    "PageFichier",
    "Personne",
    "VariantePersonne",
    "LienPersonne",
    "Piece",
    "Emplacement",
    "Participation",
    "LotIndex",
    "GenrePersonne",
    "GenreVariante",
    "TypeLienPersonne",
    "Certitude",
    "FormeLot",
    "LIBELLES_CERTITUDE",
    "LIBELLES_GENRE_VARIANTE",
    "RoleFichier",
    "SourceTexte",
    "ChampPersonnalise",
    "Vocabulaire",
    "ValeurControlee",
    "OperationFichier",
    "LotOrdre",
    "OperationEntite",
    "OperationPushNakala",
    "ModificationItem",
    "OperationImport",
    "PreferencesAffichage",
    "SessionImport",
    "ETAPES_IMPORT",
    "Utilisateur",
    "SourceExterne",
    "RessourceExterne",
    "LienExterneItem",
    "EtatCatalogage",
    "EtatFichier",
    "PhaseChantier",
    "RoleCollaborateur",
    "TypeCollection",
    "LIBELLES_PHASE",
    "LIBELLES_ROLE",
    "TypePage",
    "TypeOperationFichier",
    "StatutOperation",
    "TypeChamp",
    "TypeRelationExterne",
]
