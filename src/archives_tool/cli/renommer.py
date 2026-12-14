"""Sous-groupe `renommer` : renommage transactionnel, annulation, historique."""

from __future__ import annotations

from pathlib import Path

import typer

from rich.table import Table

import archives_tool.affichage.console as console_mod

from archives_tool.api.services.collections import (
    CollectionIntrouvable,
)
from archives_tool.api.services.fonds import (
    FondsIntrouvable,
)
from archives_tool.db import (
    creer_engine,
    creer_session_factory,
)
from archives_tool.renamer import (
    annuler_batch,
    construire_plan,
    executer_plan,
    formatter_annulation_json,
    formatter_execution_json,
    formatter_historique_json,
    formatter_plan_json,
)
from archives_tool.renamer.affichage import (
    afficher_annulation,
    afficher_execution,
    afficher_plan,
)
from archives_tool.renamer.historique import lister_batchs
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
    _DB_PATH_OPTION,
    _FormatRapport,
    _construire_perimetre_cli,
)

renommer = typer.Typer(
    help="Renommer des fichiers, annuler un batch, voir l'historique.",
    no_args_is_help=True,
)
app.add_typer(renommer, name="renommer")


@renommer.command("appliquer")
def cmd_renommer_appliquer(
    template: str = typer.Option(
        ...,
        "--template",
        help='Template au format Python (ex. "{cote}-{ordre:02d}.{ext}").',
    ),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help=(
            "Cote du fonds. Avec --collection ou --item : désambiguïse "
            "la cote partagée. Seul : renomme tous les fichiers du fonds."
        ),
    ),
    collection: str | None = typer.Option(
        None,
        "--collection",
        "-c",
        help="Cote de la collection à cibler.",
    ),
    item: str | None = typer.Option(
        None,
        "--item",
        "-i",
        help="Cote de l'item à cibler.",
    ),
    fichier_id: list[int] = typer.Option(
        None,
        "--fichier-id",
        help="ID(s) de fichier à cibler (option répétable).",
    ),
    dry_run: bool = typer.Option(
        True,
        "--dry-run/--no-dry-run",
        help="Dry-run par défaut : aperçu sans toucher aux fichiers.",
    ),
    utilisateur: str = typer.Option(
        None,
        "--utilisateur",
        help="Nom à inscrire en execute_par. Sinon lu dans la config locale.",
    ),
    limite: int = typer.Option(
        50, "--limite", help="Lignes max affichées (0 = illimité)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie : 'text' (Rich) ou 'json'.",
    ),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Construire un plan de renommage et l'appliquer (dry-run par défaut).

    Périmètre : exactement un de --fonds (seul), --collection,
    --item, ou --fichier-id (multiple). Pour les cotes de collection
    ou d'item partagées entre fonds, --fonds peut accompagner
    --collection ou --item pour désambiguïser.
    """
    perimetre = _construire_perimetre_cli(fonds, collection, item, fichier_id)
    config = _charger_config_ou_sortie(config_path)
    nom = utilisateur if utilisateur is not None else config.utilisateur
    racines = dict(config.racines)

    with _ouvrir_session_existante(db_path) as session:
        try:
            plan = construire_plan(
                session,
                template=template,
                racines=racines,
                perimetre=perimetre,
            )
        except (FondsIntrouvable, CollectionIntrouvable) as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None

        if format_sortie is _FormatRapport.JSON:
            typer.echo(formatter_plan_json(plan))
        else:
            afficher_plan(plan, limite=limite)
        if not plan.applicable:
            raise typer.Exit(1)
        if plan.nb_renommages == 0:
            raise typer.Exit(0)

        rap = executer_plan(
            session,
            plan,
            racines=racines,
            dry_run=dry_run,
            execute_par=nom,
        )
        if format_sortie is _FormatRapport.JSON:
            typer.echo(formatter_execution_json(rap))
        else:
            afficher_execution(rap)
        raise typer.Exit(1 if rap.erreurs else 0)


@renommer.command("annuler")
def cmd_renommer_annuler(
    batch_id: str = typer.Option(..., "--batch-id", help="UUID du batch à annuler."),
    dry_run: bool = typer.Option(True, "--dry-run/--no-dry-run"),
    utilisateur: str = typer.Option(None, "--utilisateur"),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie : 'text' (Rich) ou 'json'.",
    ),
    db_path: Path = typer.Option(Path("data/archives.db"), "--db-path"),
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Annuler un batch de renommage déjà appliqué."""
    config = _charger_config_ou_sortie(config_path)
    nom = utilisateur if utilisateur is not None else config.utilisateur
    racines = dict(config.racines)

    engine = creer_engine(db_path)
    factory = creer_session_factory(engine)
    with factory() as session:
        rap = annuler_batch(
            session, batch_id, racines=racines, dry_run=dry_run, execute_par=nom
        )
    if format_sortie is _FormatRapport.JSON:
        typer.echo(formatter_annulation_json(rap))
    else:
        afficher_annulation(rap)
    raise typer.Exit(1 if rap.erreurs else 0)


@renommer.command("historique")
def cmd_renommer_historique(
    limite: int = typer.Option(50, "--limite", help="Nombre de batchs à afficher."),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie : 'text' (Rich) ou 'json'.",
    ),
    db_path: Path = typer.Option(Path("data/archives.db"), "--db-path"),
) -> None:
    """Afficher les derniers batchs de renommage."""
    engine = creer_engine(db_path)
    factory = creer_session_factory(engine)
    with factory() as session:
        entrees = lister_batchs(session, limite=limite)

    if format_sortie is _FormatRapport.JSON:
        typer.echo(formatter_historique_json(entrees))
        return

    if not entrees:
        console_mod.console.print(
            "[avertissement]Aucun batch dans l'historique.[/avertissement]"
        )
        return

    table = Table(show_header=True, header_style="sous_titre", expand=False)
    table.add_column("Batch")
    table.add_column("Date")
    table.add_column("Par")
    table.add_column("Ops")
    table.add_column("Types")
    table.add_column("Annulé")
    for e in entrees:
        date_str = (
            e.execute_le_premier.strftime("%Y-%m-%d %H:%M")
            if e.execute_le_premier
            else "—"
        )
        annule = (
            f"[avertissement]oui ({e.annule_par_batch_id[:8]}…)[/avertissement]"
            if e.annule and e.annule_par_batch_id
            else ""
        )
        table.add_row(
            e.batch_id,
            date_str,
            e.execute_par or "—",
            str(e.nb_operations),
            ", ".join(e.types_operations),
            annule,
        )
    console_mod.console.print(table)
