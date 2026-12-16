"""Sous-groupe `nakala`. Ses commandes vivent dans `lecture`, `depot` et
`fichiers`."""

from __future__ import annotations

import typer

from archives_tool.cli._app import app

nakala_app = typer.Typer(
    help="Nakala : inspecter, rapatrier, mettre à jour, déposer, organiser.",
    no_args_is_help=True,
)
app.add_typer(nakala_app, name="nakala")


def afficher_lecture_seule(
    cotes: list[str], consequence: str, quoi: str = "item(s)"
) -> None:
    """Ligne de rapport (ORG-1) : items (ou collections) que la clé Nakala n'a
    pas le droit de modifier, et ce que l'opération en fait."""
    if not cotes:
        return
    apercu = ", ".join(cotes[:10]) + (" …" if len(cotes) > 10 else "")
    typer.echo(
        f"  ⊘ {len(cotes)} {quoi} en lecture seule sur Nakala, {consequence} : {apercu}"
    )
