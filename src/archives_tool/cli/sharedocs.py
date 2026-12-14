"""Sous-groupe `sharedocs` (WebDAV Huma-Num) : parcourir, importer."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.api.services.items import (
    ItemIntrouvable,
    lire_item_par_cote,
)

from archives_tool.api.services.sharedocs import (
    RacineCibleInconnue,
    importer_depuis_sharedocs,
)
from archives_tool.external.sharedocs import (
    ErreurShareDocs,
    ShareDocsAuthRefusee,
    ShareDocsCheminInvalide,
    ShareDocsInjoignable,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
    _resoudre_fonds_ou_sortie,
    _DB_PATH_OPTION,
    _FormatRapport,
)
from archives_tool.cli._clients import (
    _client_sharedocs_ou_sortie,
)

sharedocs_app = typer.Typer(
    help="ShareDocs (WebDAV) : parcourir un partage, importer des fichiers.",
    no_args_is_help=True,
)
app.add_typer(sharedocs_app, name="sharedocs")


_CONFIG_OPTION_SHAREDOCS = typer.Option(
    Path("config_local.yaml"),
    "--config",
    help="Config locale (section `sharedocs:` : base_url + hôtes autorisés).",
)


@sharedocs_app.command("lister")
def cmd_sharedocs_lister(
    chemin: str = typer.Argument("", help="Chemin du dossier distant (vide = racine)."),
    base_url: str = typer.Option(
        None, "--base-url", help="Surcharge la base_url de la config."
    ),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    config_path: Path = _CONFIG_OPTION_SHAREDOCS,
) -> None:
    """Liste un dossier ShareDocs (lecture seule, aucune écriture)."""
    config = _charger_config_ou_sortie(config_path)
    with _client_sharedocs_ou_sortie(config, base_url) as client:
        try:
            entrees = client.lister(chemin)
        except ShareDocsCheminInvalide as e:  # saisie → 2 (avant ErreurShareDocs)
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(2) from None
        except ShareDocsAuthRefusee:
            typer.echo("Erreur : identifiants ShareDocs refusés (401/403).", err=True)
            raise typer.Exit(1) from None
        except ShareDocsInjoignable as e:
            typer.echo(f"Erreur : ShareDocs injoignable ({e}).", err=True)
            raise typer.Exit(1) from None
        except ErreurShareDocs as e:
            typer.echo(f"Erreur ShareDocs : {e}", err=True)
            raise typer.Exit(1) from None
    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                [
                    {
                        "nom": e.nom,
                        "chemin": e.chemin,
                        "est_dossier": e.est_dossier,
                        "taille": e.taille,
                        "modifie_le": e.modifie_le,
                    }
                    for e in entrees
                ],
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    if not entrees:
        typer.echo("(dossier vide)")
        return
    for e in entrees:
        marque = "[D]" if e.est_dossier else "   "
        taille = "" if e.taille is None else f"{e.taille:>12} o"
        typer.echo(f"{marque} {e.chemin:<50} {taille}")


@sharedocs_app.command("importer")
def cmd_sharedocs_importer(
    cote: str = typer.Argument(..., help="Cote de l'item cible."),
    chemins: list[str] = typer.Argument(..., help="Chemins distants à importer."),
    fonds: str = typer.Option(..., "--fonds", "-f", help="Cote du fonds de l'item."),
    racine: str = typer.Option(
        ..., "--racine", help="Racine logique cible (config_local.yaml)."
    ),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Appliquer (sinon : aperçu sans écriture)."
    ),
    base_url: str = typer.Option(None, "--base-url"),
    utilisateur: str = typer.Option(None, "--utilisateur"),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    config_path: Path = _CONFIG_OPTION_SHAREDOCS,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Importe des fichiers ShareDocs en `Fichier` rattachés à un item.

    Dry-run par défaut (aperçu fidèle). `--no-dry-run` télécharge et crée
    les `Fichier` sous `<racine>/<cote>/<nom>`.
    """
    config = _charger_config_ou_sortie(config_path)
    racines = dict(config.racines)
    with (
        _client_sharedocs_ou_sortie(config, base_url) as client,
        _ouvrir_session_existante(db_path) as session,
    ):
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        assert fonds_obj is not None
        try:
            item = lire_item_par_cote(session, cote, fonds_id=fonds_obj.id)
        except ItemIntrouvable:
            typer.echo(f"Erreur : item {cote!r} introuvable.", err=True)
            raise typer.Exit(1) from None
        try:
            rapport = importer_depuis_sharedocs(
                session,
                client,
                chemins,
                item,
                racine_cible=racine,
                racines=racines,
                dry_run=not no_dry_run,
                importe_par=utilisateur,
            )
        except RacineCibleInconnue as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(2) from None

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "cote_item": rapport.cote_item,
                    "racine_cible": rapport.racine_cible,
                    "dry_run": rapport.dry_run,
                    "nb_retenus": rapport.nb_retenus,
                    "nb_sautes": rapport.nb_sautes,
                    "fichiers": [
                        {
                            "chemin_distant": f.chemin_distant,
                            "nom_fichier": f.nom_fichier,
                            "chemin_relatif": f.chemin_relatif,
                            "retenu": f.retenu,
                            "raison": f.raison,
                            "taille": f.taille,
                        }
                        for f in rapport.fichiers
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        mode = "DRY-RUN" if rapport.dry_run else "APPLIQUÉ"
        typer.echo(
            f"Item {rapport.cote_item} ← ShareDocs [{mode}] : "
            f"{rapport.nb_retenus} retenu(s), {rapport.nb_sautes} sauté(s)"
        )
        for f in rapport.fichiers:
            etiq = (
                ("✓" + (f" ({f.raison})" if f.raison else ""))
                if f.retenu
                else f"— {f.raison}"
            )
            typer.echo(f"  {etiq:<26} {f.chemin_relatif}")
        if rapport.dry_run and rapport.nb_retenus:
            typer.echo("  Relancer avec --no-dry-run pour appliquer.")

    # Échec TOTAL en réel (rien retenu + au moins un échec réseau/disque) →
    # exit 1 pour le scripting. Un succès partiel reste 0 ; un no-op
    # idempotent (sautés = deja_en_base) reste 0.
    if (
        not rapport.dry_run
        and rapport.nb_retenus == 0
        and any(
            f.raison in ("echec_telechargement", "echec_ecriture")
            for f in rapport.fichiers
        )
    ):
        raise typer.Exit(1)
