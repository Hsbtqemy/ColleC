"""Énumérations métier."""

from __future__ import annotations

import enum


class EtatCatalogage(enum.StrEnum):
    BROUILLON = "brouillon"
    A_VERIFIER = "a_verifier"
    VERIFIE = "verifie"
    VALIDE = "valide"
    A_CORRIGER = "a_corriger"


class EtatFichier(enum.StrEnum):
    ACTIF = "actif"
    REMPLACE = "remplace"
    CORBEILLE = "corbeille"


class TypePage(enum.StrEnum):
    COUVERTURE = "couverture"
    DOS_COUVERTURE = "dos_couverture"
    PAGE_TITRE = "page_titre"
    PAGE = "page"
    PLANCHE = "planche"
    SUPPLEMENT = "supplement"
    QUATRIEME = "quatrieme"
    AUTRE = "autre"


class RoleFichier(enum.StrEnum):
    """Rôle d'un fichier dans son item (TRA-1, cadrage § 3), couche ColleC.

    `page` : une image affichée dans la liseuse ; `document` : une autre
    représentation des pages (le PDF complet), source de texte ; `annexe` :
    des données jointes (tableur, JSON, texte)."""

    PAGE = "page"
    DOCUMENT = "document"
    ANNEXE = "annexe"


class SourceTexte(enum.StrEnum):
    """Qui a écrit en dernier le texte d'une page (TRA-1, cadrage § 4).

    Une passe de reconnaissance écrit `ocr:<moteur>` (lot 5 bis), hors de
    cette énumération fermée. `zones` : le texte se recompose depuis les zones
    de transcription de la page (lot 5) ; tant qu'elle en a, aucune passe ni
    saisie d'un bloc ne l'écrit."""

    PDF = "pdf"
    NAKALA = "nakala"
    FICHIER = "fichier"
    MANUEL = "manuel"
    ZONES = "zones"


class GenrePersonne(enum.StrEnum):
    """Une personne, ou un collectif (pseudonyme partagé, cadrage § 6)."""

    PERSONNE = "personne"
    COLLECTIF = "collectif"


class GenreVariante(enum.StrEnum):
    """Nature d'une variante du nom d'une personne (TRA-1, cadrage § 6)."""

    GRAPHIE = "graphie"
    SIGNATURE = "signature"
    MONOGRAMME = "monogramme"
    PSEUDONYME = "pseudonyme"
    NOM_CIVIL = "nom_civil"


LIBELLES_GENRE_VARIANTE: dict[str, str] = {
    "graphie": "graphie",
    "signature": "signature",
    "monogramme": "monogramme",
    "pseudonyme": "pseudonyme",
    "nom_civil": "nom civil",
}


class TypeLienPersonne(enum.StrEnum):
    """`pseudonyme_de` : la personne (un collectif) est le pseudonyme de la
    personne liée, l'un de ses membres."""

    PSEUDONYME_DE = "pseudonyme_de"


class Certitude(enum.StrEnum):
    """Ce qui fonde une participation : une signature lue, une attribution
    (un index, une source), un doute."""

    SIGNEE = "signee"
    ATTRIBUEE = "attribuee"
    DOUTEUSE = "douteuse"


LIBELLES_CERTITUDE: dict[str, str] = {
    "signee": "signée",
    "attribuee": "attribuée",
    "douteuse": "douteuse",
}


class FormeLot(enum.StrEnum):
    """Ce qu'un lot de l'index a fait : un import (index tabulaire, ours,
    tableau de personnes), des suggestions écrites depuis la couche texte,
    une fusion de personnes ou la suppression d'une personne avec ses
    participations."""

    TABLEAU = "tableau"
    OURS = "ours"
    PERSONNES = "personnes"
    TEXTE = "texte"
    FUSION = "fusion"
    SUPPRESSION = "suppression"


class TypeOperationFichier(enum.StrEnum):
    RENAME = "rename"
    MOVE = "move"
    DELETE = "delete"
    RESTORE = "restore"
    REPLACE = "replace"


class StatutOperation(enum.StrEnum):
    SIMULEE = "simulee"
    REUSSIE = "reussie"
    ECHOUEE = "echouee"
    ANNULEE = "annulee"


class TypeChamp(enum.StrEnum):
    TEXTE = "texte"
    TEXTE_LONG = "texte_long"
    DATE_EDTF = "date_edtf"
    LISTE = "liste"
    LISTE_MULTIPLE = "liste_multiple"
    REFERENCE = "reference"
    NOMBRE = "nombre"


class PhaseChantier(enum.StrEnum):
    NUMERISATION = "numerisation"
    CATALOGAGE = "catalogage"
    REVISION = "revision"
    FINALISATION = "finalisation"
    ARCHIVEE = "archivee"
    EN_PAUSE = "en_pause"

    @property
    def libelle(self) -> str:
        return LIBELLES_PHASE[self.value]


LIBELLES_PHASE: dict[str, str] = {
    "numerisation": "numérisation",
    "catalogage": "catalogage",
    "revision": "révision",
    "finalisation": "finalisation",
    "archivee": "archivée",
    "en_pause": "en pause",
}


class TypeRelationExterne(enum.StrEnum):
    MEME_RESSOURCE = "meme_ressource"
    PARTIE_DE = "partie_de"
    SUPPLEMENT_DE = "supplement_de"
    EVOQUE = "evoque"


class RoleCollaborateur(enum.StrEnum):
    NUMERISATION = "numerisation"
    TRANSCRIPTION = "transcription"
    INDEXATION = "indexation"
    CATALOGAGE = "catalogage"


class TypeCollection(enum.StrEnum):
    """Distingue collection miroir d'un fonds (créée auto, regroupe
    tous les items du fonds par défaut) et collection libre (créée
    manuellement, peut être rattachée à un fonds ou transversale)."""

    MIROIR = "miroir"
    LIBRE = "libre"


LIBELLES_ROLE: dict[str, str] = {
    RoleCollaborateur.NUMERISATION.value: "Numérisation",
    RoleCollaborateur.TRANSCRIPTION.value: "Transcription",
    RoleCollaborateur.INDEXATION.value: "Indexation",
    RoleCollaborateur.CATALOGAGE.value: "Catalogage",
}
