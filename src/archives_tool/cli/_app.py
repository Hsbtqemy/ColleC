"""Application Typer racine. Chaque module de commandes s'y enregistre à
l'import (voir `cli/__init__.py`, qui fixe l'ordre de l'aide)."""

from __future__ import annotations

import typer

app = typer.Typer(
    help="Outil de gestion de collections numérisées.",
    no_args_is_help=True,
)


@app.callback()
def _callback() -> None:
    """Callback racine (sans option), nécessaire à Typer pour préserver
    l'aide en arborescence et la structure en sous-commandes (`importer`,
    `exporter`, `montrer ...`). Ne pas retirer même quand plusieurs
    commandes coexistent au niveau racine — il garantit que Typer
    rend le help de manière cohérente."""
