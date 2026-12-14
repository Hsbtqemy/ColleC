"""Sous-groupe `demo` : base de démonstration."""

from __future__ import annotations

from pathlib import Path

import typer

import archives_tool.affichage.console as console_mod

from archives_tool.demo import peupler_base
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _refuser_ecrasement,
)

demo = typer.Typer(
    help="Outils autour de la base de démonstration.",
    no_args_is_help=True,
)
app.add_typer(demo, name="demo")


@demo.command("init")
def cmd_demo_init(
    sortie: Path = typer.Option(
        Path("data/demo.db"),
        "--sortie",
        help="Chemin du fichier .db à créer.",
    ),
    force: bool = typer.Option(False, "--force", help="Écraser un fichier existant."),
) -> None:
    """Créer une base SQLite peuplée pour explorer l'interface."""
    _refuser_ecrasement(sortie, force)
    if sortie.exists():
        sortie.unlink()

    rapport = peupler_base(sortie)
    console_mod.console.print(
        f"[succes]✓[/succes] Base de démonstration créée : "
        f"[valeur]{rapport.chemin_db}[/valeur]"
    )
    console_mod.console.print(f"  {rapport.nb_fonds} fonds")
    console_mod.console.print(
        f"  {rapport.nb_collections} collections (miroirs + libres + transversale)"
    )
    console_mod.console.print(f"  {rapport.nb_items} items rattachés")
    console_mod.console.print(f"  {rapport.nb_fichiers} fichiers référencés")
    if rapport.chemin_derives:
        console_mod.console.print(
            f"  Placeholders JPEG : [valeur]{rapport.chemin_derives}[/valeur]"
        )
    if rapport.chemin_config:
        console_mod.console.print(
            f"  Config locale démo : [valeur]{rapport.chemin_config}[/valeur]"
        )
    console_mod.console.print(
        "\nPour lancer l'interface sur cette base :\n"
        f"  ARCHIVES_DB={rapport.chemin_db} "
        f"ARCHIVES_CONFIG={rapport.chemin_config} "
        "uv run uvicorn archives_tool.api.main:app --reload"
    )
