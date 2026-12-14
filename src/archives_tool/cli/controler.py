"""Commande `controler` : contrôles de cohérence base/disque (lecture seule)."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    lire_collection_par_cote,
)
from archives_tool.config import charger_config
from archives_tool.qa import (
    composer_perimetre,
    executer_controles,
    formatter_rapport_json,
    formatter_rapport_text,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _ouvrir_session_existante,
    _resoudre_fonds_ou_sortie,
    _DB_PATH_OPTION,
    _FormatRapport,
)


@app.command("controler")
def cmd_controler(
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds à contrôler (sinon : base entière).",
    ),
    collection: str | None = typer.Option(
        None,
        "--collection",
        "-c",
        help="Cote de la collection à contrôler (sinon : base entière).",
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie.",
    ),
    strict: bool = typer.Option(
        False,
        "--strict",
        help="Exit 1 dès qu'il y a un problème (avertissement compris).",
    ),
    max_exemples: int = typer.Option(
        5,
        "--max-exemples",
        help="Nombre maximum d'exemples affichés par contrôle (text).",
    ),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(
        Path("config_local.yaml"),
        "--config",
        help=(
            "Config locale (racines). Optionnelle : sans elle, "
            "FILE-MISSING signale les racines comme non configurées."
        ),
    ),
) -> None:
    """Contrôler la cohérence d'une base archives-tool (lecture seule)."""
    if fonds and collection:
        typer.echo(
            "Erreur : --fonds et --collection sont mutuellement exclusifs.",
            err=True,
        )
        raise typer.Exit(2)

    racines: dict[str, Path] = {}
    try:
        config = charger_config(config_path)
        racines = dict(config.racines)
    except FileNotFoundError:
        if format_sortie is _FormatRapport.TEXT:
            typer.echo(
                f"Config absente ({config_path}) : "
                "FILE-MISSING signalera les racines non configurées.",
                err=True,
            )
    except Exception as e:
        typer.echo(f"Config invalide : {e}", err=True)
        raise typer.Exit(2) from None

    with _ouvrir_session_existante(db_path) as session:
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        fonds_id = fonds_obj.id if fonds_obj else None
        collection_id: int | None = None
        if collection:
            try:
                col = lire_collection_par_cote(session, collection, fonds_id=fonds_id)
            except CollectionIntrouvable:
                typer.echo(
                    f"Erreur : collection {collection!r} introuvable.",
                    err=True,
                )
                raise typer.Exit(1) from None
            collection_id = col.id
            fonds_id = None  # collection prend le pas

        perimetre = composer_perimetre(
            session, fonds_id=fonds_id, collection_id=collection_id
        )
        rapport = executer_controles(session, perimetre, racines=racines)

    if format_sortie is _FormatRapport.JSON:
        typer.echo(formatter_rapport_json(rapport))
    else:
        typer.echo(formatter_rapport_text(rapport, max_exemples=max_exemples))

    if rapport.nb_erreurs > 0:
        raise typer.Exit(1)
    if strict and (rapport.nb_avertissements > 0 or rapport.nb_infos > 0):
        raise typer.Exit(1)
