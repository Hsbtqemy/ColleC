"""Sous-groupe `exporter` : Dublin Core, Nakala, xlsx, annotations."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.exporters.dublin_core import exporter_dublin_core
from archives_tool.exporters.excel import exporter_excel
from archives_tool.exporters.nakala import exporter_nakala_csv
from archives_tool.exporters.rapport import RapportExport
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _ouvrir_session_existante,
    _DB_PATH_OPTION,
    _resoudre_collection_pour_export,
)

exporter_app = typer.Typer(
    help="Exporter une collection vers un format externe.",
    no_args_is_help=True,
)
app.add_typer(exporter_app, name="exporter")


def _afficher_rapport_export(rapport: RapportExport, verbose: bool) -> None:
    """Affiche le résumé d'un export sur stdout (incomplets sur stderr).
    `verbose=True` détaille les items incomplets ligne par ligne."""
    typer.echo(
        f"Export {rapport.format} — {rapport.nb_items_selectionnes} items, "
        f"{rapport.nb_fichiers_selectionnes} fichiers — "
        f"{rapport.duree_secondes:.2f}s"
    )
    if rapport.chemin_sortie:
        typer.echo(f"  Sortie : {rapport.chemin_sortie}")
    if rapport.items_incomplets:
        typer.echo(f"  ⚠ Items incomplets : {len(rapport.items_incomplets)}", err=True)
        if verbose:
            for cote, manques in rapport.items_incomplets:
                typer.echo(f"    - {cote} : manque {', '.join(manques)}", err=True)
    if rapport.valeurs_non_mappees:
        # Dédupliqué : une même valeur fautive (ex. licence) répétée sur N
        # items ne s'affiche qu'une fois. Couvre type_coar / langue / licence.
        uniques = list(dict.fromkeys(rapport.valeurs_non_mappees))
        typer.echo(f"  ⚠ Valeurs non canoniques : {len(uniques)}", err=True)
        if verbose:
            for champ, valeur in uniques:
                typer.echo(f"    - {champ} : {valeur!r}", err=True)


@exporter_app.command("dublin-core")
def cmd_exporter_dublin_core(
    cote: str = typer.Argument(..., help="Cote de la collection à exporter."),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds parent (pour désambiguïser une cote partagée).",
    ),
    sortie: Path | None = typer.Option(
        None,
        "--sortie",
        "-o",
        help="Chemin du fichier XML (défaut : <cote>_dc.xml dans le cwd).",
    ),
    verbose: bool = typer.Option(False, "--verbose/--quiet"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Exporte une collection en Dublin Core XML (un fichier agrégé)."""
    chemin = sortie or Path.cwd() / f"{cote}_dc.xml"
    with _ouvrir_session_existante(db_path) as session:
        collection = _resoudre_collection_pour_export(session, cote, fonds)
        rapport = exporter_dublin_core(session, collection, chemin)
    _afficher_rapport_export(rapport, verbose)


@exporter_app.command("nakala")
def cmd_exporter_nakala(
    cote: str = typer.Argument(..., help="Cote de la collection à exporter."),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds parent (pour désambiguïser une cote partagée).",
    ),
    sortie: Path | None = typer.Option(
        None,
        "--sortie",
        "-o",
        help="Chemin du fichier CSV (défaut : <cote>_nakala.csv dans le cwd).",
    ),
    licence: str = typer.Option(
        "CC-BY-NC-ND-4.0", "--licence", help="Licence par défaut."
    ),
    statut: str = typer.Option("pending", "--statut", help="Statut par défaut."),
    verbose: bool = typer.Option(False, "--verbose/--quiet"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Exporte une collection en CSV de dépôt bulk Nakala."""
    chemin = sortie or Path.cwd() / f"{cote}_nakala.csv"
    with _ouvrir_session_existante(db_path) as session:
        collection = _resoudre_collection_pour_export(session, cote, fonds)
        rapport = exporter_nakala_csv(
            session,
            collection,
            chemin,
            licence_defaut=licence,
            statut_defaut=statut,
        )
    _afficher_rapport_export(rapport, verbose)


@exporter_app.command("xlsx")
def cmd_exporter_xlsx(
    cote: str = typer.Argument(..., help="Cote de la collection à exporter."),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds parent (pour désambiguïser une cote partagée).",
    ),
    sortie: Path | None = typer.Option(
        None,
        "--sortie",
        "-o",
        help="Chemin du fichier xlsx (défaut : <cote>.xlsx dans le cwd).",
    ),
    verbose: bool = typer.Option(False, "--verbose/--quiet"),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Exporte une collection en xlsx pour catalogage manuel."""
    chemin = sortie or Path.cwd() / f"{cote}.xlsx"
    with _ouvrir_session_existante(db_path) as session:
        collection = _resoudre_collection_pour_export(session, cote, fonds)
        rapport = exporter_excel(session, collection, chemin)
    _afficher_rapport_export(rapport, verbose)


@exporter_app.command("annotations")
def cmd_exporter_annotations(
    cote: str = typer.Argument(..., help="Cote de la collection à exporter."),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds parent (pour désambiguïser une cote partagée).",
    ),
    sortie: Path | None = typer.Option(
        None,
        "--sortie",
        "-o",
        help=(
            "Chemin du fichier JSON-LD W3C (défaut : "
            "<cote>_annotations.json dans le cwd)."
        ),
    ),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Exporte les annotations IIIF d'une collection en W3C
    AnnotationCollection JSON-LD (V0.9.7 δ).

    Format conforme à la spec W3C Web Annotation Data Model et à
    IIIF Presentation API 3. Fichier à déposer à côté des images
    sur Nakala et à référencer dans le manifeste IIIF de l'item /
    collection. Réversible vers Mirador, Recogito ou tout autre
    viewer standard.

    Un seul AnnotationPage (acceptable jusqu'à qq milliers
    d'annotations). Au-delà, paginer par canvas (lot futur).
    """
    import json

    from archives_tool.api.services.annotations import (
        lister_annotations_collection,
        serialiser_annotation_collection_w3c,
    )

    chemin = sortie or Path.cwd() / f"{cote}_annotations.json"
    with _ouvrir_session_existante(db_path) as session:
        collection = _resoudre_collection_pour_export(session, cote, fonds)
        annotations = lister_annotations_collection(session, collection.id)
        # URI canonique : DOI Nakala si publié, sinon URI relative locale.
        # Une fois Nakala dépôt fait, on peut re-générer le JSON avec
        # le vrai DOI à la place — le fichier d'export reflète la
        # réalité au moment de l'export.
        collection_id_uri = (
            collection.doi_nakala
            if collection.doi_nakala
            else f"/api/collections/{collection.cote}/annotations"
        )
        payload = serialiser_annotation_collection_w3c(
            list(annotations),
            label=f"Annotations de {collection.titre}",
            collection_id_uri=collection_id_uri,
        )
    chemin.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    typer.echo(f"✓ {len(annotations)} annotation(s) exportée(s) vers {chemin}")
