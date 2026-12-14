"""Sous-groupe `deriver` : génération et nettoyage des vignettes et aperçus."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.api.services.collections import (
    CollectionIntrouvable,
)
from archives_tool.api.services.fonds import (
    FondsIntrouvable,
)
from archives_tool.derivatives import (
    RACINE_CIBLE_DEFAUT,
    generer_derives,
    nettoyer_derives,
)
from archives_tool.derivatives.affichage import (
    afficher_rapport as afficher_rapport_derives,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
    _DB_PATH_OPTION,
    _construire_perimetre_cli,
)

deriver = typer.Typer(
    help="Générer ou nettoyer les dérivés (vignettes, aperçus).",
    no_args_is_help=True,
)
app.add_typer(deriver, name="deriver")


@deriver.command("appliquer")
def cmd_deriver_appliquer(
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help=(
            "Cote du fonds. Avec --collection ou --item : désambiguïse "
            "la cote partagée. Seul : couvre tous les fichiers du fonds."
        ),
    ),
    collection: str | None = typer.Option(
        None, "--collection", "-c", help="Cote de la collection à cibler."
    ),
    item: str | None = typer.Option(
        None, "--item", "-i", help="Cote de l'item à cibler."
    ),
    fichier_id: list[int] = typer.Option(
        None, "--fichier-id", help="ID(s) de fichier à cibler (option répétable)."
    ),
    force: bool = typer.Option(
        False, "--force", help="Régénérer même si derive_genere est déjà True."
    ),
    dry_run: bool = typer.Option(False, "--dry-run/--no-dry-run"),
    racine_cible: str = typer.Option(
        RACINE_CIBLE_DEFAUT,
        "--racine-cible",
        help="Racine logique où écrire les dérivés.",
    ),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Générer les dérivés des fichiers ciblés.

    Périmètre : exactement un de --fonds (seul), --collection, --item
    ou --fichier-id (multiple).
    """
    perimetre = _construire_perimetre_cli(fonds, collection, item, fichier_id)
    config = _charger_config_ou_sortie(config_path)

    with _ouvrir_session_existante(db_path) as session:
        try:
            rapport = generer_derives(
                session,
                perimetre=perimetre,
                racines=dict(config.racines),
                racine_cible=racine_cible,
                force=force,
                dry_run=dry_run,
            )
        except (FondsIntrouvable, CollectionIntrouvable) as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None

    afficher_rapport_derives(rapport)
    raise typer.Exit(1 if rapport.nb_erreurs else 0)


@deriver.command("nettoyer")
def cmd_deriver_nettoyer(
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help=(
            "Cote du fonds. Avec --collection ou --item : désambiguïse "
            "la cote partagée. Seul : couvre tous les fichiers du fonds."
        ),
    ),
    collection: str | None = typer.Option(
        None, "--collection", "-c", help="Cote de la collection à cibler."
    ),
    item: str | None = typer.Option(
        None, "--item", "-i", help="Cote de l'item à cibler."
    ),
    fichier_id: list[int] = typer.Option(
        None, "--fichier-id", help="ID(s) de fichier à cibler (option répétable)."
    ),
    dry_run: bool = typer.Option(False, "--dry-run/--no-dry-run"),
    racine_cible: str = typer.Option(RACINE_CIBLE_DEFAUT, "--racine-cible"),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Supprimer les dérivés des fichiers ciblés.

    Périmètre : exactement un de --fonds (seul), --collection, --item
    ou --fichier-id (multiple).
    """
    perimetre = _construire_perimetre_cli(fonds, collection, item, fichier_id)
    config = _charger_config_ou_sortie(config_path)

    with _ouvrir_session_existante(db_path) as session:
        try:
            rapport = nettoyer_derives(
                session,
                perimetre=perimetre,
                racines=dict(config.racines),
                racine_cible=racine_cible,
                dry_run=dry_run,
            )
        except (FondsIntrouvable, CollectionIntrouvable) as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None

    afficher_rapport_derives(rapport)
