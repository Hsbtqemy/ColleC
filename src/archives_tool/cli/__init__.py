"""Interface en ligne de commande `archives-tool`.

Un module par sous-commande ; chacun enregistre ses commandes sur `app`
(`_app.py`) à l'import. L'ordre des imports ci-dessous est l'ordre de
l'aide (`archives-tool --help`) : le garder.
"""

from __future__ import annotations

import typer

from archives_tool.cli._app import app

# Enregistrement des commandes, dans l'ordre de l'aide. Chemin complet
# obligatoire : `from archives_tool.cli import annotations` renverrait le
# `annotations` de `from __future__`, sans importer le module.
import archives_tool.cli.importer  # noqa: F401
import archives_tool.cli.exporter  # noqa: F401
import archives_tool.cli.montrer  # noqa: F401
import archives_tool.cli.controler  # noqa: F401
import archives_tool.cli.deriver  # noqa: F401
import archives_tool.cli.renommer  # noqa: F401
import archives_tool.cli.profil  # noqa: F401
import archives_tool.cli.demo  # noqa: F401
import archives_tool.cli.collections  # noqa: F401
import archives_tool.cli.items  # noqa: F401
import archives_tool.cli.fonds  # noqa: F401
import archives_tool.cli.annotations  # noqa: F401
import archives_tool.cli.texte  # noqa: F401
import archives_tool.cli.cache  # noqa: F401
import archives_tool.cli.index  # noqa: F401
import archives_tool.cli.nakala  # noqa: F401
import archives_tool.cli.sharedocs  # noqa: F401
import archives_tool.cli.utilisateurs  # noqa: F401
from archives_tool.db import SchemaIncompatible

__all__ = ["app", "main"]


def _forcer_utf8_stdout() -> None:
    """Force stdout/stderr en UTF-8 si l'encodage par défaut ne l'est
    pas (cas typique : PowerShell sous Windows qui utilise cp1252).

    Sans ça, `controler` et `montrer` plantent en `UnicodeEncodeError`
    sur les symboles Rich (✓ ⚠ etc.). `errors="replace"` est défensif
    pour les chars qui resteraient inencodables — on n'interrompt
    jamais une commande à cause d'un glyphe.
    """
    import sys

    for stream in (sys.stdout, sys.stderr):
        try:
            enc = (stream.encoding or "").lower()
        except AttributeError:
            continue
        if enc and enc != "utf-8":
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError):
                # Stream redirigé / wrappé : pas de reconfigure dispo.
                pass


def main() -> None:
    _forcer_utf8_stdout()
    try:
        app()
    except SchemaIncompatible as e:
        typer.echo(f"Erreur : {e}", err=True)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
