"""Sous-groupe `fonds` : suppression."""

from __future__ import annotations

from pathlib import Path

import typer

from sqlalchemy import func as sa_func, select as sa_select

from archives_tool.api.services.fonds import (
    FondsIntrouvable,
    lire_fonds_par_cote,
    supprimer_fonds,
)
from archives_tool.models import (
    Fichier,
    Item,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _ouvrir_session_existante,
    _DB_PATH_OPTION,
)

fonds_app = typer.Typer(
    help="Gestion des fonds (suppression, …).",
    no_args_is_help=True,
)
app.add_typer(fonds_app, name="fonds")


@fonds_app.command("supprimer")
def cmd_fonds_supprimer(
    cote: str = typer.Argument(..., help="Cote du fonds à supprimer."),
    confirme: bool = typer.Option(
        False, "--yes", "-y", help="Sauter la confirmation interactive."
    ),
    utilisateur: str | None = typer.Option(
        None, "--utilisateur", "-u", help="Nom journalisé dans la traçabilité."
    ),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Supprimer un fonds et toute sa descendance (items + miroir +
    collaborateurs). Les collections libres rattachées deviennent
    transversales (FK ON DELETE SET NULL). Cascade irréversible."""
    with _ouvrir_session_existante(db_path) as session:
        try:
            fonds_obj = lire_fonds_par_cote(session, cote)
        except FondsIntrouvable as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None

        # Compteurs pour le récap : un seul SELECT COUNT par dimension
        # pour éviter le N+1 sur `fonds.items` × `item.fichiers` (visible
        # sur les gros fonds : PF = 173 items × 38 fichiers = 174 requêtes).
        nb_items = session.scalar(
            sa_select(sa_func.count(Item.id)).where(Item.fonds_id == fonds_obj.id)
        )
        nb_fichiers = session.scalar(
            sa_select(sa_func.count(Fichier.id))
            .join(Item, Fichier.item_id == Item.id)
            .where(Item.fonds_id == fonds_obj.id)
        )
        # Collections : miroir + libres rattachées. Les libres deviendront
        # transversales, on les compte séparément pour le récap.
        miroir = fonds_obj.collection_miroir
        libres = [c for c in fonds_obj.collections if c is not miroir]

        if not confirme:
            typer.echo(
                f"Supprimer le fonds {fonds_obj.cote} — "
                f"{fonds_obj.titre or '(sans titre)'} ?"
            )
            typer.echo(
                f"  {nb_items} item(s) + {nb_fichiers} fichier(s) + "
                f"annotations seront supprimés."
            )
            if miroir is not None:
                typer.echo(f"  La miroir {miroir.cote!r} sera supprimée.")
            if libres:
                typer.echo(
                    f"  {len(libres)} collection(s) libre(s) rattachée(s) "
                    f"deviendront transversales (préservées) : "
                    f"{', '.join(c.cote for c in libres)}"
                )
            if not typer.confirm("Confirmer ?", default=False):
                raise typer.Abort()

        supprimer_fonds(session, fonds_obj.id, execute_par=utilisateur)
        typer.echo(f"✓ Fonds {cote} supprimé.")
