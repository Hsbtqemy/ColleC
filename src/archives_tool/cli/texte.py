"""Sous-groupe `texte` : texte des pages (TRA-1, lot Texte)."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.api.services.collections import CollectionIntrouvable
from archives_tool.api.services.fonds import FondsIntrouvable
from archives_tool.api.services.items import ItemIntrouvable
from archives_tool.api.services.pages_pdf import dossier_cache
from archives_tool.api.services.texte_extraction import (
    AccesBinaires,
    PlanTexteItem,
    appliquer_plan,
    items_a_traiter,
    planifier_texte_item,
)
from archives_tool.api.services.texte_pages import (
    LIBELLES_ECRITURE,
    LIBELLES_PREVISION,
    Ecriture,
)
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _DB_PATH_OPTION,
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
)
from archives_tool.config import ConfigLocale

texte = typer.Typer(
    help="Texte des pages : couche texte des PDF, description Nakala des images.",
    no_args_is_help=True,
)
app.add_typer(texte, name="texte")


def acces_binaires(config: ConfigLocale, db_path: Path) -> AccesBinaires:
    """Racines locales puis Nakala (sans clé pour une donnée publique) ; un
    PDF téléchargé se garde dans le cache de l'instance (lot 3 bis). Point de
    remplacement pour les tests."""
    return AccesBinaires(
        racines=dict(config.racines),
        nakala=config.nakala,
        cache=dossier_cache(config, db_path),
    )


@texte.command("extraire")
def cmd_texte_extraire(
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds : seul, tout le fonds ; avec --collection ou --item, "
        "désambiguïse la cote.",
    ),
    collection: str | None = typer.Option(
        None, "--collection", "-c", help="Collection (sous-collections comprises)."
    ),
    item: str | None = typer.Option(None, "--item", "-i", help="Cote de l'item."),
    remplacer_machine: bool = typer.Option(
        False,
        "--remplacer-machine",
        help="Remplacer aussi le texte machine non retouché (jamais une saisie).",
    ),
    dry_run: bool = typer.Option(
        True,
        "--dry-run/--no-dry-run",
        help="Simulation par défaut : montre ce qui serait écrit.",
    ),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Lire le texte des pages d'un fonds, d'une collection ou d'un item.

    Couche texte des PDF (appariée aux images des mêmes pages quand nombres
    et noms concordent) et description Nakala des images. Un PDF absent du
    disque se télécharge de Nakala une fois, dans le cache de l'instance
    (`archives-tool cache`). Une page verrouillée ou retouchée à la main n'est jamais
    réécrite. Rien n'est envoyé vers Nakala.
    """
    config = _charger_config_ou_sortie(config_path)
    acces = acces_binaires(config, db_path)
    totaux: dict[Ecriture, int] = {}
    nb_erreurs = 0
    with _ouvrir_session_existante(db_path) as session:
        try:
            items = items_a_traiter(
                session, fonds_cote=fonds, collection_cote=collection, item_cote=item
            )
        except ValueError as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(2) from None
        except (FondsIntrouvable, CollectionIntrouvable, ItemIntrouvable) as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        for it in items:
            plan = planifier_texte_item(
                session, it, acces, remplacer_machine=remplacer_machine
            )
            if not dry_run:
                appliquer_plan(
                    session,
                    plan,
                    remplacer_machine=remplacer_machine,
                    utilisateur=config.utilisateur,
                )
                session.commit()
            _afficher_plan(plan, dry_run)
            nb_erreurs += len(plan.erreurs)
            for p in plan.pages:
                totaux[p.verdict] = totaux.get(p.verdict, 0) + 1
    _afficher_totaux(len(items), totaux, nb_erreurs, dry_run)


def _afficher_plan(plan: PlanTexteItem, dry_run: bool) -> None:
    libelles = LIBELLES_PREVISION if dry_run else LIBELLES_ECRITURE
    compte = ", ".join(f"{n} {libelles[v]}" for v in Ecriture if (n := plan.nombre(v)))
    typer.echo(f"{plan.item.cote} : {compte or 'aucune source de texte'}")
    for a in plan.appariements:
        if a.accepte:
            typer.echo(f"  apparié : {a.pdf.nom_fichier} ↔ {len(a.images)} images")
            for note in a.notes:
                typer.echo(f"    à vérifier : {note}")
        else:
            typer.echo(f"  non apparié : {a.pdf.nom_fichier} — {a.refus}")
    for n in plan.notes:
        typer.echo(f"  note : {n}")
    for e in plan.erreurs:
        typer.echo(f"  erreur : {e}")


def _afficher_totaux(
    nb_items: int, totaux: dict[Ecriture, int], nb_erreurs: int, dry_run: bool
) -> None:
    ecrit = totaux.get(Ecriture.ECRIT, 0)
    verbe = "à écrire" if dry_run else "écrite(s)"
    typer.echo(
        f"\n{nb_items} item(s), {ecrit} page(s) {verbe}"
        + (f", {nb_erreurs} fichier(s) illisible(s)" if nb_erreurs else "")
        + "."
    )
    if dry_run and ecrit:
        typer.echo("Simulation : relancer avec --no-dry-run pour écrire.")
