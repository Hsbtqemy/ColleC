"""Nakala : mettre à jour un fonds (ou une collection) depuis Nakala, à sens
unique (ORG-1, § 6). Dry-run par défaut ; le même plan que la page « Mettre à
jour depuis Nakala »."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from archives_tool.api.services.nakala_mise_a_jour_fichiers import (
    RETIRE,
    ChangementFichier,
)
from archives_tool.api.services.nakala_mise_a_jour import (
    MiseAJourImpossible,
    PlanMiseAJour,
    RapportMiseAJour,
    appliquer_mise_a_jour,
)
from archives_tool.cli._clients import _CONFIG_OPTION_NAKALA, _client_nakala_ou_sortie
from archives_tool.cli._commun import (
    _DB_PATH_OPTION,
    _FormatRapport,
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
    _resoudre_collection_pour_export,
    _resoudre_fonds_ou_sortie,
)
from archives_tool.cli.nakala._app import nakala_app
from archives_tool.external.nakala.client import ErreurNakala


@nakala_app.command("mettre-a-jour")
def cmd_nakala_mettre_a_jour(
    fonds: str = typer.Argument(..., help="Cote du fonds."),
    collection: str | None = typer.Option(
        None,
        "--collection",
        help="Limiter à cette collection et à ses sous-collections.",
    ),
    ecrire: list[str] = typer.Option(
        [],
        "--ecrire",
        help="Cote d'un item modifié sur Nakala à réécrire (répétable). Par "
        "défaut : les items en lecture seule seulement.",
    ),
    ecrire_tout: bool = typer.Option(
        False, "--ecrire-tout", help="Réécrire tous les items modifiés sur Nakala."
    ),
    sans_nouvelle: list[str] = typer.Option(
        [],
        "--sans-nouvelle",
        help="DOI d'une donnée apparue sur Nakala à ne pas rapatrier (répétable).",
    ),
    sans_nouvelles: bool = typer.Option(
        False, "--sans-nouvelles", help="Ne rapatrier aucune donnée apparue."
    ),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Appliquer réellement (sinon : le plan)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Tirer de Nakala ce qui y a changé : métadonnées et fichiers des items,
    données apparues, droits de la clé, titres des collections d'un autre
    déposant.
    Rien n'est envoyé vers Nakala ; la couche ColleC n'est pas touchée."""
    config = _charger_config_ou_sortie(config_path)
    with (
        _client_nakala_ou_sortie(config) as client,
        _ouvrir_session_existante(db_path) as session,
    ):
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        col = (
            _resoudre_collection_pour_export(session, collection, fonds)
            if collection
            else None
        )
        try:
            # Plan d'abord (dry-run) : les options désignent ses lignes.
            apercu = appliquer_mise_a_jour(session, client, fonds_obj, col)
            retenus, a_creer = _choix(
                apercu.plan, ecrire, ecrire_tout, sans_nouvelle, sans_nouvelles
            )
            rapport = apercu
            if no_dry_run:
                rapport = appliquer_mise_a_jour(
                    session,
                    client,
                    fonds_obj,
                    col,
                    ecrire=retenus,
                    creer=a_creer,
                    modifie_par=config.utilisateur,
                    dry_run=False,
                )
        except MiseAJourImpossible as exc:
            typer.echo(f"Erreur : {exc}", err=True)
            raise typer.Exit(1) from None
        except ErreurNakala as exc:
            typer.echo(f"Erreur Nakala : {exc}", err=True)
            raise typer.Exit(1) from None

    if format_sortie is _FormatRapport.JSON:
        typer.echo(json.dumps(_payload_json(rapport), ensure_ascii=False, indent=2))
        return
    _afficher(rapport, set(retenus), set(a_creer))


def _choix(
    plan: PlanMiseAJour,
    ecrire: list[str],
    ecrire_tout: bool,
    sans_nouvelle: list[str],
    sans_nouvelles: bool,
) -> tuple[list[str], list[str]]:
    """Cotes à réécrire et DOI à rapatrier, d'après les options ; sortie (1)
    si une option désigne une ligne absente du plan."""
    cotes = {i.cle for i in plan.items}
    dois = {n.cle for n in plan.nouvelles}
    inconnues = (set(ecrire) - cotes) | (set(sans_nouvelle) - dois)
    if inconnues:
        typer.echo(
            f"Erreur : absent(s) du plan : {', '.join(sorted(inconnues))}.", err=True
        )
        raise typer.Exit(1)
    if ecrire_tout:
        retenus = [i.cle for i in plan.items]
    elif ecrire:
        retenus = list(ecrire)
    else:
        retenus = [i.cle for i in plan.items if i.coche_par_defaut]
    a_creer = (
        []
        if sans_nouvelles
        else [n.cle for n in plan.nouvelles if n.cle not in set(sans_nouvelle)]
    )
    return retenus, a_creer


def _diffs(diffs) -> list[dict]:
    return [{"champ": d.champ, "avant": d.avant, "apres": d.apres} for d in diffs]


def _fichier(c: ChangementFichier) -> dict:
    return {
        "genre": c.genre,
        "nom": c.nom,
        "champs": c.champs,
        "ancien_nom": c.ancien_nom,
    }


def _payload_json(rapport: RapportMiseAJour) -> dict:
    plan = rapport.plan
    return {
        "fonds_cote": plan.fonds_cote,
        "collection_cote": plan.collection_cote,
        "dry_run": rapport.dry_run,
        "collections": [{"cote": c, "doi": d} for c, d in plan.collections],
        "items": [
            {
                "cote": i.cote,
                "doi": i.doi,
                "lecture_seule": i.lecture_seule,
                "coche_par_defaut": i.coche_par_defaut,
                "champs": _diffs(i.diffs + i.metas),
                "fichiers": [_fichier(c) for c in i.fichiers.a_ecrire],
                "ordre_fichiers": i.fichiers.ordre_change,
            }
            for i in plan.items
        ],
        "nb_inchanges": plan.nb_inchanges,
        "nouvelles": [
            {
                "doi": n.doi,
                "titre": n.titre,
                "cote": n.cote,
                "collection_cote": n.collection_cote,
            }
            for n in plan.nouvelles
        ],
        "fichiers_signales": [
            {"cote": s.cote, **_fichier(s.changement)} for s in plan.fichiers_signales
        ],
        "retirees": [
            {"cote": r.cote, "doi": r.doi, "collection_cote": r.collection_cote}
            for r in plan.retirees
        ],
        "droits": [
            {"cote": d.cote, "avant": d.avant, "apres": d.apres} for d in plan.droits
        ],
        "collections_tierces": [
            {"cote": c.cote, "doi": c.doi, "champs": _diffs(c.diffs)}
            for c in plan.collections_tierces
        ],
        "erreurs_lecture": [{"cote": c, "detail": e} for c, e in plan.erreurs],
        "items_ecrits": rapport.items_ecrits,
        "creees": rapport.creees,
        "droits_poses": rapport.droits_poses,
        "collections_ecrites": rapport.collections_ecrites,
        "erreurs": [{"cote": c, "detail": e} for c, e in rapport.erreurs],
    }


def _afficher(rapport: RapportMiseAJour, retenus: set[str], a_creer: set[str]) -> None:
    plan = rapport.plan
    mode = "DRY-RUN" if rapport.dry_run else "RÉEL"
    cible = f"collection {plan.collection_cote}" if plan.collection_cote else "fonds"
    typer.echo(f"[{mode}] Mise à jour depuis Nakala, {cible} {plan.fonds_cote}")
    typer.echo("  Relu : " + ", ".join(f"{c} ({d})" for c, d in plan.collections) + ".")
    for i in plan.items:
        marque = "~" if i.cle in retenus else "·"
        etat = "lecture seule" if i.lecture_seule else "modifiable"
        champs = [d.champ for d in i.diffs + i.metas]
        champs += [f"fichier {c.genre} {c.nom}" for c in i.fichiers.a_ecrire]
        if i.fichiers.ordre_change:
            champs.append("ordre des fichiers")
        typer.echo(
            f"  {marque} {i.cote} ({etat}) : {', '.join(champs)} [--ecrire {i.cle}]"
        )
    if plan.nb_inchanges:
        typer.echo(f"  {plan.nb_inchanges} item(s) inchangé(s)")
    for n in plan.nouvelles:
        marque = "+" if n.cle in a_creer else "·"
        typer.echo(
            f"  {marque} nouvelle {n.cote} « {n.titre or n.doi} » → "
            f"{n.collection_cote} [--sans-nouvelle {n.doi}]"
        )
    for d in plan.droits:
        sens = "devient modifiable" if d.apres else "passe en lecture seule"
        typer.echo(f"  ⇄ {d.cote} {sens}")
    for c in plan.collections_tierces:
        champs = ", ".join(d.champ for d in c.diffs)
        typer.echo(f"  ~ collection {c.cote} : {champs}")
    for s in plan.fichiers_signales:
        quoi = (
            "retiré de Nakala, gardé"
            if s.changement.genre == RETIRE
            else "contenu différent sur Nakala, binaire local gardé"
        )
        typer.echo(f"  ! {s.cote} : fichier {s.changement.nom} {quoi}")
    for r in plan.retirees:
        typer.echo(
            f"  ! {r.cote} ({r.doi}) n'est plus dans {r.collection_cote} sur "
            "Nakala ; jamais supprimé par ColleC"
        )
    for c, e in plan.erreurs:
        typer.echo(f"  ✗ {c} illisible : {e}", err=True)
    if rapport.dry_run:
        if plan.a_faire:
            typer.echo("Relancer avec --no-dry-run pour appliquer.")
        else:
            typer.echo("Rien à mettre à jour.")
        return
    typer.echo(
        f"{len(rapport.items_ecrits)} item(s) réécrit(s), "
        f"{len(rapport.creees)} donnée(s) ajoutée(s), "
        f"{rapport.droits_poses} droit(s) mis à jour, "
        f"{len(rapport.collections_ecrites)} collection(s) mise(s) à jour, "
        f"{len(rapport.erreurs)} erreur(s)."
    )
    for c, e in rapport.erreurs:
        typer.echo(f"  ✗ {c} : {e}", err=True)
