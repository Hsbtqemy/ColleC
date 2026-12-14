"""Sous-groupe `collections` : collections libres (créer, lister, supprimer)."""

from __future__ import annotations

from pathlib import Path

import typer

from sqlalchemy import select as sa_select

from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    CollectionInvalide,
    FormulaireCollection,
    OperationCollectionInterdite,
    creer_collection_libre,
    lire_collection_par_cote,
    supprimer_collection_libre,
)
from archives_tool.models import (
    Collection,
    Fonds,
    PhaseChantier,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _ouvrir_session_existante,
    _resoudre_fonds_ou_sortie,
    _DB_PATH_OPTION,
)

collections_app = typer.Typer(
    help="Gestion des collections libres (création, listage, suppression).",
    no_args_is_help=True,
)
app.add_typer(collections_app, name="collections")


@collections_app.command("creer-libre")
def cmd_collections_creer_libre(
    cote: str = typer.Argument(..., help="Cote de la nouvelle collection."),
    titre: str = typer.Argument(..., help="Titre de la nouvelle collection."),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds parent. Omettre pour une collection transversale.",
    ),
    description: str | None = typer.Option(
        None, "--description", "-d", help="Description courte (libre)."
    ),
    description_publique: str | None = typer.Option(
        None,
        "--description-publique",
        help="Description publique (exports DC / Nakala).",
    ),
    phase: PhaseChantier = typer.Option(
        PhaseChantier.CATALOGAGE,
        "--phase",
        help="Phase de chantier.",
    ),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Créer une collection libre, transversale (sans --fonds) ou
    rattachée (avec --fonds COTE).
    """
    with _ouvrir_session_existante(db_path) as session:
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        fonds_id = fonds_obj.id if fonds_obj else None

        formulaire = FormulaireCollection(
            cote=cote,
            titre=titre,
            description=description or "",
            description_publique=description_publique or "",
            phase=phase.value,
            fonds_id=fonds_id,
        )
        try:
            col = creer_collection_libre(session, formulaire)
        except CollectionInvalide as e:
            typer.echo(f"Erreur : {e.erreurs}", err=True)
            raise typer.Exit(1) from None

        rattachement = (
            f"rattachée au fonds {fonds}"
            if fonds_id is not None
            else "transversale (sans fonds)"
        )
        typer.echo(f"✓ Collection libre créée : {col.cote} — {col.titre}")
        typer.echo(f"  {rattachement}")


@collections_app.command("lister")
def cmd_collections_lister(
    fonds: str | None = typer.Option(
        None, "--fonds", "-f", help="Limiter aux collections du fonds COTE."
    ),
    transversales: bool = typer.Option(
        False,
        "--transversales",
        "-t",
        help="N'afficher que les collections transversales (sans fonds).",
    ),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Lister les collections (toutes, par fonds, ou transversales)."""
    with _ouvrir_session_existante(db_path) as session:
        stmt = sa_select(Collection, Fonds.cote.label("fonds_cote")).join(
            Fonds, Fonds.id == Collection.fonds_id, isouter=True
        )
        if transversales:
            stmt = stmt.where(Collection.fonds_id.is_(None))
        elif fonds:
            fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
            stmt = stmt.where(Collection.fonds_id == fonds_obj.id)
        stmt = stmt.order_by(Collection.cote)

        rows = session.execute(stmt).all()
        if not rows:
            typer.echo("Aucune collection trouvée.")
            return

        for col, fonds_cote in rows:
            type_str = "[miroir]" if col.est_miroir else "[libre]"
            rattachement = f"— {fonds_cote}" if fonds_cote else "— transversale"
            typer.echo(
                f"  {col.cote:20} {col.titre[:40]:40} {type_str:10}{rattachement}"
            )


@collections_app.command("supprimer")
def cmd_collections_supprimer(
    cote: str = typer.Argument(..., help="Cote de la collection à supprimer."),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds (pour désambiguïser une cote partagée).",
    ),
    confirme: bool = typer.Option(
        False, "--yes", "-y", help="Sauter la confirmation interactive."
    ),
    utilisateur: str | None = typer.Option(
        None, "--utilisateur", "-u", help="Nom journalisé dans la traçabilité."
    ),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Supprimer une collection libre. Refuse les miroirs (gérées par
    leur fonds parent — utiliser `archives-tool fonds supprimer`)."""
    with _ouvrir_session_existante(db_path) as session:
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        fonds_id = fonds_obj.id if fonds_obj else None

        try:
            col = lire_collection_par_cote(session, cote, fonds_id=fonds_id)
        except CollectionIntrouvable as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None

        if col.est_miroir:
            typer.echo(
                f"Erreur : la collection {cote} est une miroir, "
                f"elle est gérée par son fonds.",
                err=True,
            )
            raise typer.Exit(1)

        if not confirme:
            typer.echo(f"Supprimer la collection {col.cote} — {col.titre} ?")
            if not typer.confirm("Confirmer ?", default=False):
                raise typer.Abort()

        try:
            supprimer_collection_libre(session, col.id, execute_par=utilisateur)
        except OperationCollectionInterdite as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        typer.echo(f"✓ Collection {cote} supprimée.")
