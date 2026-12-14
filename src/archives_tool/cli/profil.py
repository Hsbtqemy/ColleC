"""Sous-groupe `profil` : amorcer un profil d'import YAML."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.profils import (
    analyser_tableur,
    generer_squelette,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _refuser_ecrasement,
)

profil_app = typer.Typer(
    help="Créer ou analyser un profil d'import YAML.",
    no_args_is_help=True,
)
app.add_typer(profil_app, name="profil")


def _ecrire_profil(contenu: str, sortie: Path, force: bool, vers_stdout: bool) -> None:
    if vers_stdout:
        typer.echo(contenu, nl=False)
        return
    _refuser_ecrasement(sortie, force)
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(contenu, encoding="utf-8")


@profil_app.command("init")
def cmd_profil_init(
    cote: str = typer.Option(..., "--cote", help="Cote de la collection."),
    titre: str = typer.Option(..., "--titre", help="Titre de la collection."),
    tableur: str = typer.Option(
        ...,
        "--tableur",
        help="Chemin du tableur (relatif au futur profil ou absolu).",
    ),
    granularite: str = typer.Option(
        "item", "--granularite", help="'item' ou 'fichier'."
    ),
    sortie: Path = typer.Option(
        Path("profil.yaml"),
        "--sortie",
        help="Chemin du profil à générer.",
    ),
    force: bool = typer.Option(
        False, "--force", help="Écraser le fichier sortie s'il existe."
    ),
    stdout: bool = typer.Option(
        False, "--stdout", help="Écrire sur la sortie standard au lieu du fichier."
    ),
) -> None:
    """Générer un squelette de profil YAML à compléter manuellement."""
    if granularite not in ("item", "fichier"):
        typer.echo(
            f"Erreur : --granularite doit valoir 'item' ou 'fichier' (reçu : {granularite!r}).",
            err=True,
        )
        raise typer.Exit(2)
    contenu = generer_squelette(
        cote_collection=cote,
        titre_collection=titre,
        chemin_tableur=tableur,
        granularite=granularite,  # type: ignore[arg-type]
    )
    _ecrire_profil(contenu, sortie, force, stdout)
    if not stdout:
        typer.echo(f"✓ Profil créé : {sortie}")
        typer.echo("Prochaines étapes :")
        typer.echo(
            f"  1. Éditez {sortie} pour compléter le mapping (placeholder "
            '"A_REMPLACER" → nom réel de la colonne cote).'
        )
        typer.echo("  2. Lancez un import en dry-run pour vérifier :")
        typer.echo(f"     archives-tool importer {sortie}")


@profil_app.command("analyser")
def cmd_profil_analyser(
    chemin_tableur: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Chemin du tableur à analyser.",
    ),
    feuille: str = typer.Option(
        None,
        "--feuille",
        help="Feuille Excel à lire (défaut : première feuille).",
    ),
    cote: str = typer.Option(
        None,
        "--cote",
        help="Cote de la collection (défaut : 'A_COMPLETER').",
    ),
    titre: str = typer.Option(
        None,
        "--titre",
        help="Titre de la collection (défaut : 'À compléter').",
    ),
    sortie: Path = typer.Option(
        Path("profil.yaml"),
        "--sortie",
        help="Chemin du profil à générer.",
    ),
    force: bool = typer.Option(
        False, "--force", help="Écraser le fichier sortie s'il existe."
    ),
    stdout: bool = typer.Option(
        False, "--stdout", help="Écrire sur la sortie standard au lieu du fichier."
    ),
) -> None:
    """Analyser un tableur et générer un profil pré-rempli."""
    try:
        contenu = analyser_tableur(
            chemin_tableur,
            feuille=feuille,
            cote_collection=cote,
            titre_collection=titre,
        )
    except FileNotFoundError as e:
        typer.echo(f"Erreur : {e}", err=True)
        raise typer.Exit(2) from None
    except ValueError as e:
        typer.echo(f"Erreur : {e}", err=True)
        raise typer.Exit(2) from None

    # Compteurs pour le résumé.
    nb_detectes = contenu.count("  # détecté")
    nb_meta = contenu.count("\n  metadonnees.")
    nb_total = nb_detectes + nb_meta

    _ecrire_profil(contenu, sortie, force, stdout)
    if not stdout:
        typer.echo(f"✓ Tableur analysé : {chemin_tableur}")
        typer.echo(f"  {nb_total} colonnes détectées")
        typer.echo(f"  {nb_detectes} mappées automatiquement vers des champs dédiés")
        typer.echo(f"  {nb_meta} mappées vers metadonnees.<slug>")
        typer.echo(f"✓ Profil créé : {sortie}")
        typer.echo("Prochaines étapes :")
        typer.echo(f"  1. Ouvrez {sortie} dans votre éditeur.")
        typer.echo(
            '  2. Vérifiez les mappings signalés "# détecté" — corrigez '
            "si l'heuristique a fait une erreur."
        )
        typer.echo(
            "  3. Ajustez les colonnes metadonnees (séparateurs multivaleurs, "
            "agrégations, suppression des colonnes inutiles)."
        )
        typer.echo("  4. Complétez les métadonnées de la collection.")
        typer.echo("  5. Lancez un import en dry-run :")
        typer.echo(f"     archives-tool importer {sortie}")
