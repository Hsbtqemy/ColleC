"""Nakala : synchroniser l'organisation d'un fonds (ORG-1). Dry-run par
défaut ; le même plan que la page « Synchroniser l'organisation »."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from archives_tool.api.services.nakala_depot import DepotImpossible
from archives_tool.api.services.nakala_organisation import (
    RapportOrganisation,
    appliquer_organisation,
)
from archives_tool.cli._clients import (
    _CONFIG_OPTION_NAKALA,
    _client_ecriture_nakala_ou_sortie,
    _client_nakala_ou_sortie,
)
from archives_tool.cli._commun import (
    _DB_PATH_OPTION,
    _FormatRapport,
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
    _resoudre_fonds_ou_sortie,
)
from archives_tool.cli.nakala._app import afficher_lecture_seule, nakala_app
from archives_tool.cli.nakala.depot import _sortie_erreur_nakala_ecriture
from archives_tool.external.nakala.client import ErreurNakala


@nakala_app.command("synchroniser-organisation")
def cmd_nakala_synchroniser_organisation(
    fonds: str = typer.Argument(..., help="Cote du fonds (miroir déposée)."),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Appliquer réellement (sinon : le plan)."
    ),
    sans_creer: list[str] = typer.Option(
        [],
        "--sans-creer",
        help="Cote d'une collection à ne pas créer sur Nakala (répétable). "
        "Par défaut, toutes celles du fonds sans DOI le sont.",
    ),
    detacher: list[str] = typer.Option(
        [],
        "--detacher",
        help="Clé d'un détachement à faire, telle que le plan l'affiche "
        "(répétable). Aucun n'est fait par défaut.",
    ),
    detacher_tout: bool = typer.Option(
        False, "--detacher-tout", help="Faire tous les détachements du plan."
    ),
    statut_collection: str = typer.Option("private", "--statut-collection"),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Créer les collections manquantes, corriger les titres, ranger chaque
    item déposé dans les collections Nakala de son arbre."""
    config = _charger_config_ou_sortie(config_path)
    with (
        _client_nakala_ou_sortie(config) as lecture,
        _client_ecriture_nakala_ou_sortie(config) as ecriture,
        _ouvrir_session_existante(db_path) as session,
    ):
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        try:
            # Plan d'abord (dry-run) : les options désignent ses lignes.
            apercu = appliquer_organisation(session, lecture, ecriture, fonds_obj)
            creer = [
                c.collection_id
                for c in apercu.plan.creations
                if c.cote not in set(sans_creer)
            ]
            cles = (
                [d.cle for d in apercu.plan.detachements]
                if detacher_tout
                else list(detacher)
            )
            inconnues = set(cles) - {d.cle for d in apercu.plan.detachements}
            if inconnues:
                typer.echo(
                    f"Erreur : détachement(s) absent(s) du plan : "
                    f"{', '.join(sorted(inconnues))}.",
                    err=True,
                )
                raise typer.Exit(1)
            rapport = apercu
            if no_dry_run:
                rapport = appliquer_organisation(
                    session,
                    lecture,
                    ecriture,
                    fonds_obj,
                    creer=creer,
                    detacher=cles,
                    statut_collection=statut_collection,
                    dry_run=False,
                )
        except DepotImpossible as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(1) from None
        except ErreurNakala as exc:
            _sortie_erreur_nakala_ecriture(exc)

    if format_sortie is _FormatRapport.JSON:
        typer.echo(json.dumps(_payload_json(rapport), ensure_ascii=False, indent=2))
        return
    _afficher(rapport, set(creer), set(cles))


def _payload_json(rapport: RapportOrganisation) -> dict:
    plan = rapport.plan
    return {
        "fonds_cote": plan.fonds_cote,
        "dry_run": rapport.dry_run,
        "creations": [
            {"cote": c.cote, "titre_nakala": c.titre_nakala, "nb_items": c.nb_items}
            for c in plan.creations
        ],
        "titres": [{"cote": t.cote, "doi": t.doi} for t in plan.titres],
        "rattachements": [
            {"cote": r.cote, "collections": [c.cote for c in r.cibles]}
            for r in plan.rattachements
        ],
        "detachements": [
            {
                "cle": d.cle,
                "item_cote": d.item_cote,
                "collection_cote": d.collection_cote,
            }
            for d in plan.detachements
        ],
        "videes": [{"cote": v.cote, "doi": v.doi} for v in plan.videes],
        "collections_lecture_seule": list(plan.collections_lecture_seule),
        "hors_collec": [{"collection_cote": c, "doi": d} for c, d in plan.hors_collec],
        "erreurs_lecture": [{"cote": c, "detail": e} for c, e in plan.erreurs],
        "creees": [{"cote": c, "doi": d} for c, d in rapport.creees],
        "titres_corriges": rapport.titres_corriges,
        "nb_rattachements": rapport.nb_rattachements,
        "nb_detachements": rapport.nb_detachements,
        "erreurs": [{"cote": c, "detail": e} for c, e in rapport.erreurs],
    }


def _afficher(rapport: RapportOrganisation, creer: set[int], cles: set[str]) -> None:
    plan = rapport.plan
    mode = "DRY-RUN" if rapport.dry_run else "RÉEL"
    typer.echo(f"[{mode}] Organisation du fonds {plan.fonds_cote}")
    for c in plan.creations:
        marque = "+" if c.collection_id in creer else "·"
        typer.echo(
            f"  {marque} créer {c.cote} « {c.titre_nakala} » ({c.nb_items} item(s))"
        )
    for t in plan.titres:
        typer.echo(f"  ~ titre {t.cote} : {len(t.diffs)} champ(s)")
    for r in plan.rattachements:
        cibles = ", ".join(c.cote + ("" if c.doi else " (à créer)") for c in r.cibles)
        typer.echo(f"  ↳ {r.cote} → {cibles}")
    for d in plan.detachements:
        marque = "-" if d.cle in cles else "·"
        typer.echo(
            f"  {marque} détacher {d.item_cote} de {d.collection_cote} "
            f"[--detacher {d.cle}]"
        )
    for v in plan.videes:
        typer.echo(
            f"  ! {v.cote} ({v.doi}) : plus aucun item de ColleC ; "
            "jamais supprimée par ColleC"
        )
    if plan.hors_collec:
        typer.echo(f"  {len(plan.hors_collec)} dépôt(s) inconnu(s) de ColleC laissé(s)")
    afficher_lecture_seule(
        plan.collections_lecture_seule,
        "titre non corrigé, rien n'y est rangé ni retiré",
        quoi="collection(s)",
    )
    for c, e in plan.erreurs:
        typer.echo(f"  ✗ {c} illisible : {e}", err=True)
    if rapport.dry_run:
        if plan.a_faire:
            typer.echo("Relancer avec --no-dry-run pour appliquer.")
        else:
            typer.echo("Rien à faire.")
        return
    typer.echo(
        f"{len(rapport.creees)} collection(s) créée(s), "
        f"{len(rapport.titres_corriges)} titre(s) corrigé(s), "
        f"{rapport.nb_rattachements} rattachement(s), "
        f"{rapport.nb_detachements} détachement(s), "
        f"{len(rapport.erreurs)} erreur(s)."
    )
    for c, e in rapport.erreurs:
        typer.echo(f"  ✗ {c} : {e}", err=True)
