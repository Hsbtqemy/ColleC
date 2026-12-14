"""Outils partagés par les commandes : config, session, fonds et collection
à résoudre, périmètre, formats de sortie, refus d'écrasement."""

from __future__ import annotations

import enum
from pathlib import Path

import typer

from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    lire_collection_par_cote,
)
from archives_tool.api.services.fonds import (
    FondsIntrouvable,
    lire_fonds_par_cote,
)
from archives_tool.config import ConfigLocale, charger_config
from archives_tool.db import (
    creer_engine,
    creer_session_factory,
)
from archives_tool.models import (
    Collection,
    Fonds,
)
from archives_tool.renamer import (
    Perimetre,
)


def _charger_config_ou_sortie(chemin: Path) -> ConfigLocale:
    try:
        return charger_config(chemin)
    except FileNotFoundError as e:
        typer.echo(f"Erreur : config introuvable ({chemin}) : {e}", err=True)
        raise typer.Exit(2) from None
    except Exception as e:
        typer.echo(f"Erreur config : {e}", err=True)
        raise typer.Exit(2) from None


# ---------------------------------------------------------------------------
# Helpers partagés par les sous-groupes `exporter` et `collections`.
# Hissés ici pour être disponibles avant la déclaration des commandes
# (les `typer.Option(default=_DB_PATH_OPTION)` sont évalués à la
# définition, pas à l'appel).
# ---------------------------------------------------------------------------


def _ouvrir_session_existante(db_path: Path):
    """Ouvre une session sur une base SQLite **existante** (Exit 2 si
    le fichier est absent). À utiliser pour les commandes lecture/
    export ou mutations qui supposent que la base existe — différent
    de `archives-tool importer` qui peut créer la base à la volée."""
    if not db_path.is_file():
        typer.echo(f"Erreur : base introuvable ({db_path}).", err=True)
        raise typer.Exit(2)
    engine = creer_engine(db_path)
    factory = creer_session_factory(engine)
    return factory()


def _resoudre_fonds_ou_sortie(session, cote: str | None) -> Fonds | None:
    """Résout `--fonds COTE` en `Fonds` (ou None si cote absente).
    Sortie code 1 + message stderr si la cote est inconnue."""
    if cote is None:
        return None
    try:
        return lire_fonds_par_cote(session, cote)
    except FondsIntrouvable:
        typer.echo(f"Erreur : fonds {cote!r} introuvable.", err=True)
        raise typer.Exit(1) from None


_DB_PATH_OPTION = typer.Option(
    Path("data/archives.db"), "--db-path", help="Chemin de la base SQLite."
)


class _FormatRapport(str, enum.Enum):
    """Formats de sortie partagés par `controler` et `montrer`. Typer
    reconnaît les `Enum(str, ...)` et génère un Choice automatiquement."""

    TEXT = "text"
    JSON = "json"


def _resoudre_collection_pour_export(
    session, cote: str, fonds_cote: str | None
) -> Collection:
    """Charge une collection par cote, avec désambiguïsation `--fonds COTE`.
    Sortie code 1 + message stderr si la collection est inconnue ou
    ambiguë."""
    fonds_obj = _resoudre_fonds_ou_sortie(session, fonds_cote)
    fonds_id = fonds_obj.id if fonds_obj else None
    try:
        return lire_collection_par_cote(session, cote, fonds_id=fonds_id)
    except CollectionIntrouvable:
        typer.echo(f"Erreur : collection {cote!r} introuvable.", err=True)
        raise typer.Exit(1) from None


def _construire_perimetre_cli(
    fonds: str | None,
    collection: str | None,
    item: str | None,
    fichier_id: list[int] | None,
) -> Perimetre:
    """Construit un `Perimetre` à partir des 4 options CLI mutuellement
    exclusives partagées par `archives-tool renommer` et `deriver`.
    Sortie code 2 si la combinaison est invalide.

    Convention : --fonds (seul) cible tous les fichiers d'un fonds ;
    --fonds combiné à --collection ou --item désambiguïse une cote
    partagée entre fonds.
    """
    fonds_seul = (
        fonds if collection is None and item is None and not fichier_id else None
    )
    try:
        return Perimetre(
            fonds_cote=fonds_seul,
            collection_cote=collection,
            collection_fonds_cote=fonds if collection is not None else None,
            item_cote=item,
            item_fonds_cote=fonds if item is not None else None,
            fichier_ids=tuple(fichier_id) if fichier_id else (),
        )
    except ValueError as e:
        typer.echo(f"Erreur : {e}", err=True)
        raise typer.Exit(2) from None


def _refuser_ecrasement(chemin: Path, force: bool) -> None:
    """Quitte avec un code 1 si `chemin` existe et que `force` est faux."""
    if chemin.exists() and not force:
        typer.echo(
            f"Erreur : {chemin} existe déjà. Utilisez --force pour écraser.",
            err=True,
        )
        raise typer.Exit(1)
