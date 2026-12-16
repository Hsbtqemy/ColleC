"""Commandes `importer` (profil YAML) et `reindexer` (recherche plein texte)."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.db import (
    creer_engine,
    creer_session_factory,
)
from archives_tool.importers.ecrivain import RapportImport, importer as importer_profil
from archives_tool.profils import (
    ProfilInvalide,
    ProfilObsoleteV1,
    charger_profil,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _charger_config_ou_sortie,
    _DB_PATH_OPTION,
)


def _afficher_rapport(rapport: RapportImport, verbose: bool) -> None:
    mode = "DRY-RUN" if rapport.dry_run else "RÉEL"
    typer.echo(f"Import {mode} — durée {rapport.duree_secondes:.2f}s")
    if rapport.fonds_cote:
        verbe = "créé" if rapport.fonds_cree else "existant"
        suffixe = " + miroir personnalisée" if rapport.miroir_personnalisee else ""
        typer.echo(f"  Fonds {rapport.fonds_cote} ({verbe}){suffixe}")
    if rapport.collection_cote:
        verbe = "créée" if rapport.collection_creee else "existante"
        typer.echo(f"  Collection {rapport.collection_cote} ({verbe})")
    typer.echo(f"  Items créés : {rapport.items_crees}")
    typer.echo(f"  Fichiers ajoutés : {rapport.fichiers_ajoutes}")
    if rapport.batch_id:
        typer.echo(f"  batch_id : {rapport.batch_id}")

    if rapport.erreurs:
        typer.echo("\nErreurs :", err=True)
        for e in rapport.erreurs:
            typer.echo(f"  - {e}", err=True)

    # Affichage agrégé des divergences (V0.9.2-import T6) — toujours
    # visible (même sans --verbose), c'est un signal utile pour
    # corriger le mapping. La flat list `warnings` reste réservée au
    # mode verbose pour les autres avertissements.
    if rapport.divergences_aggregees:
        typer.echo(
            f"\n{len(rapport.divergences_aggregees)} colonne(s) à reclasser "
            "(valeurs ignorées à la fusion par cote) :"
        )
        for d in rapport.divergences_aggregees:
            prefixe = "metadonnees." if d.niveau == "metadonnees" else ""
            exemples = ", ".join(d.exemples_valeurs[:3])
            typer.echo(
                f"  - {prefixe}{d.champ} : {d.nb_cotes_affectees} cote(s) "
                f"affectée(s), {d.nb_divergences} valeur(s) ignorée(s)"
                f"{' (ex. ' + exemples + ')' if exemples else ''}"
            )

    if verbose:
        # Warnings non-divergences (fichiers orphelins, ordre_depuis_nom
        # qui ne matche pas, etc.). Filtrer les divergences déjà
        # résumées au-dessus pour éviter le bruit. Marqueur partagé
        # avec le producteur dans `importers.ecrivain`.
        from archives_tool.importers.ecrivain import (
            MARQUEUR_WARNING_DIVERGENCE,
        )

        autres = [w for w in rapport.warnings if MARQUEUR_WARNING_DIVERGENCE not in w]
        if autres:
            typer.echo("\nWarnings :")
            for w in autres:
                typer.echo(f"  - {w}")
        if rapport.lignes_ignorees:
            typer.echo("\nLignes ignorées :")
            for n, raison in rapport.lignes_ignorees:
                typer.echo(f"  - ligne {n}: {raison}")
        if rapport.fichiers_orphelins:
            typer.echo("\nFichiers orphelins (sur disque, pas référencés) :")
            for f in rapport.fichiers_orphelins:
                typer.echo(f"  - {f}")


@app.command("importer")
def cmd_importer(
    chemin_profil: Path = typer.Argument(
        ...,
        exists=True,
        dir_okay=False,
        readable=True,
        help="Chemin du profil YAML à importer.",
    ),
    dry_run: bool = typer.Option(
        True,
        "--dry-run/--no-dry-run",
        help="Dry-run par défaut : aucune écriture, rapport simulé.",
    ),
    utilisateur: str = typer.Option(
        None,
        "--utilisateur",
        help="Nom à inscrire en cree_par. Sinon lu dans la config locale.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose/--quiet",
        help="Affiche warnings, lignes ignorées et fichiers orphelins.",
    ),
    db_path: Path = typer.Option(
        Path("data/archives.db"),
        "--db-path",
        help="Chemin de la base SQLite.",
    ),
    config_path: Path = typer.Option(
        Path("config_local.yaml"),
        "--config",
        help="Chemin de la config locale (racines + identité).",
    ),
) -> None:
    """Importer un profil YAML v2 en base (dry-run par défaut).

    Les profils v1 (avec section `collection:` racine) sont rejetés
    avec un message de migration vers v2 et exit code 2.
    """
    config = _charger_config_ou_sortie(config_path)

    try:
        profil = charger_profil(chemin_profil)
    except ProfilObsoleteV1 as e:
        # Exit code 2 distinct pour signaler explicitement le format
        # obsolète (vs. erreur de validation v2 qui exit aussi avec 2).
        typer.echo(str(e), err=True)
        raise typer.Exit(2) from None
    except ProfilInvalide as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(2) from None

    nom = utilisateur if utilisateur is not None else config.utilisateur

    engine = creer_engine(db_path)
    factory = creer_session_factory(engine)
    with factory() as session:
        rapport = importer_profil(
            profil,
            chemin_profil,
            session,
            config,
            dry_run=dry_run,
            cree_par=nom,
        )

    _afficher_rapport(rapport, verbose)
    raise typer.Exit(1 if rapport.erreurs else 0)


# ---------------------------------------------------------------------------
# Commande `reindexer` : rebuild des tables FTS5 de recherche
# ---------------------------------------------------------------------------


@app.command("reindexer")
def cmd_reindexer(
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Reconstruit les tables FTS5 (`item_fts`, `fonds_fts`, `collection_fts`).

    Utile principalement pour :
    - Une base ancienne (pré-V0.9.3) qui n'avait pas encore l'index FTS.
    - Une base restaurée depuis une sauvegarde sans les tables FTS.
    - Diagnostic d'un index potentiellement désynchronisé.

    Idempotent : peut être relancé sans risque (vide puis repeuple).
    Le coût est ~1 seconde pour ~10 000 items. L'index est ensuite
    maintenu automatiquement par les triggers SQL — pas besoin de
    relancer après chaque modification.
    """
    from archives_tool.db import assurer_tables_fts, reindexer_fts

    if not db_path.is_file():
        typer.echo(f"Erreur : base introuvable ({db_path}).", err=True)
        raise typer.Exit(2)
    engine = creer_engine(db_path)
    assurer_tables_fts(engine)  # crée si absentes
    counts = reindexer_fts(engine)
    engine.dispose()
    typer.echo(
        f"Réindexation terminée : "
        f"{counts.get('item', 0)} items, "
        f"{counts.get('fonds', 0)} fonds, "
        f"{counts.get('collection', 0)} collections."
    )
