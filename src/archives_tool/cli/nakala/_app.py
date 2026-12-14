"""Sous-groupe `nakala`. Ses commandes vivent dans `lecture`, `depot` et
`fichiers`."""

from __future__ import annotations

import typer

from archives_tool.cli._app import app

nakala_app = typer.Typer(
    help="Pull Nakala : inspecter, rapatrier, rafraîchir des dépôts.",
    no_args_is_help=True,
)
app.add_typer(nakala_app, name="nakala")
