"""Sous-groupe `cache` : le cache de l'instance (TRA-1, lot 3 bis).

Le cache garde les PDF téléchargés de Nakala (`binaires/`) et les pages de PDF
rendues en image (`pages/`). Il vit à côté de la base (`<base>.cache/`) ou là
où le dit la clé `cache` de la configuration ; tout s'y reconstruit à la
demande.
"""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.api.services.pages_pdf import (
    EtatCache,
    Mesure,
    dossier_cache,
    etat_cache,
    vider_cache,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import _DB_PATH_OPTION, _charger_config_ou_sortie

cache = typer.Typer(
    help="Cache de l'instance : PDF téléchargés de Nakala, pages rendues.",
    no_args_is_help=True,
)
app.add_typer(cache, name="cache")

_LIBELLES = {"binaires": "PDF téléchargés", "pages": "pages rendues"}


def _taille(octets: int) -> str:
    for unite in ("octets", "Ko", "Mo", "Go"):
        if octets < 1024 or unite == "Go":
            return f"{octets} {unite}" if unite == "octets" else f"{octets:.1f} {unite}"
        octets /= 1024  # type: ignore[assignment]
    return ""  # pragma: no cover


def _ligne(libelle: str, mesure: Mesure) -> str:
    return f"  {libelle} : {mesure.fichiers} fichier(s), {_taille(mesure.octets)}"


def _afficher(etat: EtatCache) -> None:
    for nom, mesure in etat.parties.items():
        typer.echo(_ligne(_LIBELLES.get(nom, nom), mesure))
    typer.echo(_ligne("total", etat.total))


def _dossier(config_path: Path, db_path: Path) -> Path:
    return dossier_cache(_charger_config_ou_sortie(config_path), db_path)


@cache.command("etat")
def cmd_cache_etat(
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Où est le cache et ce qu'il pèse."""
    dossier = _dossier(config_path, db_path)
    typer.echo(f"Cache : {dossier}")
    _afficher(etat_cache(dossier))


@cache.command("vider")
def cmd_cache_vider(
    dry_run: bool = typer.Option(
        True,
        "--dry-run/--no-dry-run",
        help="Simulation par défaut : montre ce qui serait effacé.",
    ),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Vider le cache : PDF téléchargés et pages rendues.

    Rien d'autre n'est touché dans le dossier. Tout se reconstruit à la
    demande : un PDF de Nakala se retélécharge, une page se rend de nouveau.
    """
    dossier = _dossier(config_path, db_path)
    etat = vider_cache(dossier, appliquer=not dry_run)
    typer.echo(f"Cache : {dossier}")
    _afficher(etat)
    if dry_run:
        typer.echo("Simulation : rien n'est effacé (--no-dry-run pour vider).")
    else:
        typer.echo("Cache vidé.")
