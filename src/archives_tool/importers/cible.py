"""Cible d'un import : le fonds et, facultative, la collection (ORG-1).

Un import crée un nouveau fonds (`fonds:`) ou vise un fonds existant
(`fonds_existant:`). Il peut en plus ranger ses items dans une collection
du fonds (`collection_cible:`), créée si sa cote n'existe pas encore.

La résolution ne fait que lire la base : elle sert au dry-run, à l'import
réel avant toute écriture et au formulaire de l'assistant. Une cote
d'item déjà prise dans un fonds existant fait refuser l'import avant
d'écrire : l'import crée, il ne met pas à jour (décidé le 2026-12-16).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from archives_tool.api.services._erreurs import valider_cote_titre
from archives_tool.models import Collection, Fonds, Item
from archives_tool.profils.schema import CollectionCibleProfil, Profil

# Au-delà, la liste des cotes déjà prises est abrégée dans le message.
_COTES_AFFICHEES = 10
_TAILLE_PAQUET = 500


@dataclass(frozen=True)
class ErreurCible:
    """Une erreur de cible et le champ qu'elle concerne : `fonds`,
    `collection` (sa cote), `titre` ou `parent` — l'assistant la place
    sous le bon champ du formulaire."""

    champ: str
    message: str


@dataclass
class CibleImport:
    """Où vont les items. `fonds` None : fonds à créer ; `collection`
    None alors que `collection_cote` est rempli : collection à créer."""

    fonds_cote: str
    fonds: Fonds | None = None
    collection_cote: str | None = None
    collection: Collection | None = None
    collection_titre: str | None = None
    collection_description: str | None = None
    parent: Collection | None = None

    @property
    def fonds_a_creer(self) -> bool:
        return self.fonds is None

    @property
    def collection_a_creer(self) -> bool:
        return self.collection_cote is not None and self.collection is None


def collection_du_fonds(db: Session, fonds: Fonds, cote: str) -> Collection | None:
    return db.scalar(
        select(Collection).where(
            Collection.fonds_id == fonds.id, Collection.cote == cote
        )
    )


def resoudre_cible(
    db: Session,
    *,
    fonds_nouveau: str | None,
    fonds_existant: str | None,
    collection: CollectionCibleProfil | None,
) -> tuple[CibleImport, list[ErreurCible]]:
    """Résout la cible et retourne `(cible, erreurs)`. Rien n'est écrit.

    `fonds_nouveau` : cote du fonds à créer ; `fonds_existant` : cote
    d'un fonds en base. L'un des deux exactement (le schéma du profil le
    garantit déjà).
    """
    erreurs: list[ErreurCible] = []
    cote_fonds = fonds_existant if fonds_existant is not None else fonds_nouveau
    assert cote_fonds is not None
    fonds = db.scalar(select(Fonds).where(Fonds.cote == cote_fonds))
    cible = CibleImport(fonds_cote=cote_fonds)

    if fonds_existant is not None:
        if fonds is None:
            erreurs.append(ErreurCible("fonds", f"Fonds {fonds_existant} introuvable."))
            return cible, erreurs
        cible.fonds = fonds
    elif fonds is not None:
        erreurs.append(
            ErreurCible(
                "fonds",
                f"Le fonds {cote_fonds} existe déjà : pour y importer, viser ce "
                f"fonds existant (`fonds_existant: {cote_fonds}`).",
            )
        )
        return cible, erreurs

    if collection is not None:
        erreurs.extend(_resoudre_collection(db, cible, collection))
    return cible, erreurs


def _resoudre_collection(
    db: Session, cible: CibleImport, demande: CollectionCibleProfil
) -> list[ErreurCible]:
    cible.collection_cote = demande.cote
    if cible.fonds is not None:
        existante = collection_du_fonds(db, cible.fonds, demande.cote)
        if existante is not None:
            # L'import ne modifie pas une collection existante.
            cible.collection = existante
            return []
    elif demande.cote == cible.fonds_cote:
        return [
            ErreurCible(
                "collection",
                f"{demande.cote} est la cote de la miroir du nouveau fonds : "
                "ses items y vont déjà.",
            )
        ]

    cible.collection_titre = demande.titre
    cible.collection_description = demande.description
    erreurs: list[ErreurCible] = []
    if not demande.titre or not demande.titre.strip():
        erreurs.append(
            ErreurCible(
                "titre",
                f"La collection {demande.cote} n'existe pas dans le fonds "
                f"{cible.fonds_cote} : un titre est requis pour la créer.",
            )
        )
    else:
        erreurs.extend(
            ErreurCible(
                "collection" if champ == "cote" else champ,
                f"Collection {demande.cote} : {msg}",
            )
            for champ, msg in valider_cote_titre(demande.cote, demande.titre).items()
        )
    if demande.parent:
        erreurs.extend(_resoudre_parent(db, cible, demande.parent))
    return erreurs


def _resoudre_parent(
    db: Session, cible: CibleImport, cote_parent: str
) -> list[ErreurCible]:
    if cible.fonds is None:
        motif = "le fonds est nouveau, la collection est créée directement sous lui."
        return [ErreurCible("parent", f"Parent {cote_parent} : {motif}")]
    parent = collection_du_fonds(db, cible.fonds, cote_parent)
    if parent is None:
        motif = f"aucune collection de cette cote dans le fonds {cible.fonds_cote}."
        return [ErreurCible("parent", f"Parent {cote_parent} : {motif}")]
    if parent.est_miroir:
        motif = (
            "la miroir ne sert pas de parent ; sans parent, la collection est "
            "directement sous son fonds."
        )
        return [ErreurCible("parent", f"Parent {cote_parent} : {motif}")]
    cible.parent = parent
    return []


def resoudre_cible_profil(db: Session, profil: Profil) -> tuple[CibleImport, list[str]]:
    """La cible d'un profil ; les erreurs en messages seuls."""
    cible, erreurs = resoudre_cible(
        db,
        fonds_nouveau=profil.fonds.cote if profil.fonds is not None else None,
        fonds_existant=profil.fonds_existant,
        collection=profil.collection_cible,
    )
    return cible, [e.message for e in erreurs]


def cotes_deja_prises(db: Session, fonds: Fonds, cotes: Iterable[str]) -> list[str]:
    """Les cotes d'items de `cotes` qui existent déjà dans `fonds`, triées."""
    demandees = sorted({c for c in cotes if c})
    prises: set[str] = set()
    # Par paquets : SQLite borne le nombre de paramètres d'une requête.
    for debut in range(0, len(demandees), _TAILLE_PAQUET):
        paquet = demandees[debut : debut + _TAILLE_PAQUET]
        prises.update(
            db.scalars(
                select(Item.cote).where(
                    Item.fonds_id == fonds.id, Item.cote.in_(paquet)
                )
            ).all()
        )
    return sorted(prises)


def message_cotes_prises(fonds_cote: str, prises: list[str]) -> str:
    montrees = ", ".join(prises[:_COTES_AFFICHEES])
    reste = len(prises) - _COTES_AFFICHEES
    suite = f" (et {reste} autres)" if reste > 0 else ""
    return (
        f"{len(prises)} cote(s) déjà présente(s) dans le fonds {fonds_cote} : "
        f"{montrees}{suite}. L'import crée des items, il ne les met pas à "
        "jour : retirer ces lignes du tableur ou changer leur cote."
    )
