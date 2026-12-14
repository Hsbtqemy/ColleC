"""Sous-groupe `montrer` : visualisation en lecture seule."""

from __future__ import annotations

from pathlib import Path

import typer

from rich.table import Table

import archives_tool.affichage.console as console_mod
from archives_tool.affichage.montrer import (
    rendu_json_collection_detail,
    rendu_json_collection_liste,
    rendu_json_fichier_detail,
    rendu_json_fonds_detail,
    rendu_json_fonds_liste,
    rendu_json_item_detail,
    rendu_text_collection_detail,
    rendu_text_collection_liste,
    rendu_text_fichier_detail,
    rendu_text_fonds_detail,
    rendu_text_fonds_liste,
    rendu_text_item_detail,
)
from archives_tool.api.services.pages.collection import composer_page_collection
from archives_tool.api.services.pages.fonds import composer_page_fonds
from archives_tool.api.services.pages.item import composer_page_item
from archives_tool.api.services.fonds import lister_fonds
from archives_tool.api.services.items import (
    ItemIntrouvable,
)
from sqlalchemy import select as sa_select
from sqlalchemy.orm import selectinload

from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    lire_collection_par_cote,
    lister_collections,
)
from archives_tool.api.services.fonds import (
    FondsIntrouvable,
)
from archives_tool.api.services.operations_entite import lister_suppressions
from archives_tool.api.services.operations_push_nakala import lister_push_nakala
from archives_tool.models import (
    Fichier,
    Item,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _ouvrir_session_existante,
    _resoudre_fonds_ou_sortie,
    _DB_PATH_OPTION,
    _FormatRapport,
)

montrer = typer.Typer(
    help="Visualiser collections, items et fichiers en base.",
    no_args_is_help=True,
)
app.add_typer(montrer, name="montrer")


@montrer.command("fonds")
def cmd_montrer_fonds(
    cote: str | None = typer.Option(
        None, "--cote", "-c", help="Cote du fonds. Sans cote : liste tous les fonds."
    ),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Afficher un fonds (liste sans --cote, détail avec --cote)."""
    with _ouvrir_session_existante(db_path) as session:
        if cote is None:
            fonds_list = lister_fonds(session)
            sortie = (
                rendu_json_fonds_liste(fonds_list)
                if format_sortie is _FormatRapport.JSON
                else rendu_text_fonds_liste(fonds_list)
            )
        else:
            try:
                detail = composer_page_fonds(session, cote)
            except FondsIntrouvable:
                typer.echo(f"Erreur : fonds {cote!r} introuvable.", err=True)
                raise typer.Exit(1) from None
            sortie = (
                rendu_json_fonds_detail(detail)
                if format_sortie is _FormatRapport.JSON
                else rendu_text_fonds_detail(detail)
            )
    typer.echo(sortie)


@montrer.command("collection")
def cmd_montrer_collection(
    cote: str | None = typer.Option(
        None, "--cote", "-c", help="Cote de la collection. Sans cote : liste."
    ),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds (filtre la liste, ou désambiguïse une cote partagée).",
    ),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Afficher les collections (liste ou détail)."""
    with _ouvrir_session_existante(db_path) as session:
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        fonds_id = fonds_obj.id if fonds_obj else None
        if cote is None:
            collections = lister_collections(session, fonds_id=fonds_id)
            sortie = (
                rendu_json_collection_liste(collections)
                if format_sortie is _FormatRapport.JSON
                else rendu_text_collection_liste(collections)
            )
        else:
            try:
                col = lire_collection_par_cote(session, cote, fonds_id=fonds_id)
            except CollectionIntrouvable:
                typer.echo(f"Erreur : collection {cote!r} introuvable.", err=True)
                raise typer.Exit(1) from None
            detail = composer_page_collection(session, col)
            sortie = (
                rendu_json_collection_detail(detail)
                if format_sortie is _FormatRapport.JSON
                else rendu_text_collection_detail(detail)
            )
    typer.echo(sortie)


@montrer.command("item")
def cmd_montrer_item(
    cote_item: str = typer.Argument(..., help="Cote de l'item."),
    fonds: str = typer.Option(
        ...,
        "--fonds",
        "-f",
        help="Cote du fonds (obligatoire — la cote item n'est unique que par fonds).",
    ),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Afficher la fiche détaillée d'un item."""
    with _ouvrir_session_existante(db_path) as session:
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        try:
            detail = composer_page_item(session, cote_item, fonds_obj)
        except ItemIntrouvable:
            typer.echo(
                f"Erreur : item {cote_item!r} introuvable dans le fonds {fonds}.",
                err=True,
            )
            raise typer.Exit(1) from None
        sortie = (
            rendu_json_item_detail(detail)
            if format_sortie is _FormatRapport.JSON
            else rendu_text_item_detail(detail)
        )
    typer.echo(sortie)


@montrer.command("fichier")
def cmd_montrer_fichier(
    fichier_id: int = typer.Argument(..., help="ID numérique du fichier."),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Afficher la fiche détaillée d'un fichier (par id global)."""
    with _ouvrir_session_existante(db_path) as session:
        # Eager loading explicite : le rendu lit `fichier.item.fonds`
        # et `fichier.operations`. Sans ces options, 3 SELECT lazy
        # supplémentaires seraient émis pendant le rendu.
        fichier = session.scalar(
            sa_select(Fichier)
            .options(
                selectinload(Fichier.item).selectinload(Item.fonds),
                selectinload(Fichier.operations),
            )
            .where(Fichier.id == fichier_id)
        )
        if fichier is None:
            typer.echo(f"Erreur : fichier id={fichier_id} introuvable.", err=True)
            raise typer.Exit(1)
        sortie = (
            rendu_json_fichier_detail(fichier)
            if format_sortie is _FormatRapport.JSON
            else rendu_text_fichier_detail(fichier)
        )
    typer.echo(sortie)


def _resume_cascade_court(type_entite: str, cascade: dict) -> str:
    """Résumé d'une ligne pour la colonne Cascade du tableau text."""
    if type_entite == "fonds":
        return (
            f"{cascade.get('items', 0)} items, "
            f"{cascade.get('fichiers', 0)} fic., "
            f"{cascade.get('collections_detachees', 0)} libre(s) détachée(s)"
        )
    if type_entite == "collection":
        return f"{cascade.get('junctions', 0)} lien(s)"
    if type_entite == "item":
        return (
            f"{cascade.get('fichiers', 0)} fic., {cascade.get('annotations', 0)} annot."
        )
    return ""


@montrer.command("suppressions")
def cmd_montrer_suppressions(
    type_entite: str | None = typer.Option(
        None,
        "--type",
        "-t",
        help="Filtrer : fonds | collection | item (sinon : tout).",
    ),
    limite: int = typer.Option(100, "--limite", "-n", help="Nombre maximum de lignes."),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Lister les suppressions d'entités journalisées (les plus récentes
    d'abord). Lecture seule."""
    import json

    valides = {"fonds", "collection", "item"}
    if type_entite is not None and type_entite not in valides:
        typer.echo(
            f"Erreur : --type doit valoir {', '.join(sorted(valides))}.", err=True
        )
        raise typer.Exit(2)

    with _ouvrir_session_existante(db_path) as session:
        ops = lister_suppressions(session, type_entite=type_entite, limite=limite)

        if format_sortie is _FormatRapport.JSON:
            charge = [
                {
                    "id": o.id,
                    "type_entite": o.type_entite,
                    "entite_id": o.entite_id,
                    "cote": o.cote,
                    "fonds_cote": o.fonds_cote,
                    "titre": o.titre,
                    "execute_le": o.execute_le.isoformat() if o.execute_le else None,
                    "execute_par": o.execute_par,
                    "cascade": json.loads(o.cascade_resume)
                    if o.cascade_resume
                    else None,
                }
                for o in ops
            ]
            typer.echo(json.dumps(charge, ensure_ascii=False, indent=2))
            return

        if not ops:
            typer.echo("Aucune suppression journalisée.")
            return

        table = Table(title="Suppressions journalisées")
        table.add_column("Date")
        table.add_column("Type")
        table.add_column("Cote")
        table.add_column("Fonds")
        table.add_column("Par")
        table.add_column("Cascade")
        for o in ops:
            cascade = json.loads(o.cascade_resume) if o.cascade_resume else {}
            table.add_row(
                o.execute_le.strftime("%Y-%m-%d %H:%M") if o.execute_le else "—",
                o.type_entite,
                o.cote or "—",
                o.fonds_cote or "—",
                o.execute_par or "—",
                _resume_cascade_court(o.type_entite, cascade),
            )
        console_mod.console.print(table)


@montrer.command("push-nakala")
def cmd_montrer_push_nakala(
    doi: str | None = typer.Option(
        None, "--doi", help="Filtrer par DOI distant (10.34847/nkl.…)."
    ),
    cote_item: str | None = typer.Option(
        None, "--cote", help="Filtrer par cote d'item ColleC."
    ),
    limite: int = typer.Option(50, "--limite", "-n", help="Nombre maximum de lignes."),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Lister les push fichiers Nakala journalisés (les plus récents
    d'abord).

    Source : table `operation_push_nakala` (passe 24). Audit
    post-mortem de tout `PUT /datas/{id}` qui a uploadé ou retiré
    des fichiers côté Nakala. Snapshot avant/après PUT préservé
    pour reconstitution.
    """
    import json

    with _ouvrir_session_existante(db_path) as session:
        ops = lister_push_nakala(
            session,
            doi=doi,
            cote_item=cote_item,
            limite=limite,
        )

        if format_sortie is _FormatRapport.JSON:
            charge = [
                {
                    "id": o.id,
                    "batch_id": o.batch_id,
                    "type_operation": o.type_operation,
                    "cote_item": o.cote_item,
                    "fonds_cote": o.fonds_cote,
                    "doi": o.doi,
                    "execute_le": o.execute_le.isoformat() if o.execute_le else None,
                    "execute_par": o.execute_par,
                    "snapshot_avant": json.loads(o.snapshot_avant)
                    if o.snapshot_avant
                    else None,
                    "snapshot_apres": json.loads(o.snapshot_apres)
                    if o.snapshot_apres
                    else None,
                    "sha1s_uploades": json.loads(o.sha1s_uploades)
                    if o.sha1s_uploades
                    else [],
                    "sha1s_retires": json.loads(o.sha1s_retires)
                    if o.sha1s_retires
                    else [],
                }
                for o in ops
            ]
            typer.echo(json.dumps(charge, ensure_ascii=False, indent=2))
            return

        if not ops:
            typer.echo("Aucun push fichiers Nakala journalisé.")
            return

        table = Table(title="Push fichiers Nakala journalisés")
        table.add_column("Date")
        table.add_column("Cote")
        table.add_column("Fonds")
        table.add_column("DOI", overflow="fold")
        table.add_column("↑ uploads", justify="right")
        table.add_column("↓ retraits", justify="right")
        table.add_column("Par")
        for o in ops:
            uploades = json.loads(o.sha1s_uploades) if o.sha1s_uploades else []
            retires = json.loads(o.sha1s_retires) if o.sha1s_retires else []
            table.add_row(
                o.execute_le.strftime("%Y-%m-%d %H:%M") if o.execute_le else "—",
                o.cote_item,
                o.fonds_cote or "—",
                o.doi,
                str(len(uploades)),
                str(len(retires)),
                o.execute_par or "—",
            )
        console_mod.console.print(table)
