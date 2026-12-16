"""Nakala, écriture des métadonnées : déposer, pousser, publier (dépôt ou
collection). Dry-run par défaut."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.api.services.items import (
    ItemIntrouvable,
    lire_item_par_cote,
)

from archives_tool.api.services.nakala_depot import (
    DepotImpossible,
    LectureSeuleNakala,
    deposer_collection,
    deposer_item,
    pousser_collection,
    pousser_item,
    publier_collection,
    publier_item,
)
from archives_tool.external.nakala.depot_mapper import MetaInvalide
from archives_tool.external.nakala.client import (
    ErreurNakala,
    NakalaAccesInterdit,
    NakalaAuthRefusee,
    NakalaInjoignable,
)
from archives_tool.cli._commun import (
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
    _resoudre_fonds_ou_sortie,
    _DB_PATH_OPTION,
    _FormatRapport,
    _resoudre_collection_pour_export,
)
from archives_tool.cli._clients import (
    _CONFIG_OPTION_NAKALA,
    _client_nakala_ou_sortie,
    _client_ecriture_nakala_ou_sortie,
)
from archives_tool.cli.nakala._app import afficher_lecture_seule, nakala_app


def _sortie_erreur_nakala_ecriture(exc: ErreurNakala) -> None:
    """Traduit une exception Nakala écriture en message stderr + Exit(1)."""
    if isinstance(exc, NakalaAuthRefusee):
        typer.echo("Erreur : clé API Nakala manquante/invalide (401).", err=True)
    elif isinstance(exc, NakalaAccesInterdit):
        typer.echo(
            "Erreur : la clé n'a pas le droit de dépôt sur cette ressource (403).",
            err=True,
        )
    elif isinstance(exc, NakalaInjoignable):
        typer.echo(f"Erreur : Nakala injoignable ({exc}).", err=True)
    else:  # NakalaSoumissionInvalide (422/4xx) + ErreurNakala (5xx)
        typer.echo(f"Erreur Nakala : {exc}", err=True)
    raise typer.Exit(1) from None


@nakala_app.command("deposer")
def cmd_nakala_deposer(
    cote: str = typer.Argument(..., help="Cote de l'item ColleC à déposer."),
    fonds: str = typer.Option(..., "--fonds", "-f", help="Cote du fonds de l'item."),
    statut: str = typer.Option(
        "pending", "--statut", help="pending (défaut, réversible) ou published."
    ),
    collection: str | None = typer.Option(
        None, "--collection", help="DOI d'une collection Nakala où rattacher."
    ),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Déposer réellement (sinon : aperçu)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Déposer un item ColleC comme nouveau dépôt Nakala (dry-run par défaut).

    Seuls les fichiers locaux de l'item sont téléversés. `pending` (défaut)
    crée un dépôt supprimable sans DOI minté.
    """
    config = _charger_config_ou_sortie(config_path)
    racines = dict(config.racines)
    with _client_ecriture_nakala_ou_sortie(config) as client:
        with _ouvrir_session_existante(db_path) as session:
            fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
            assert fonds_obj is not None
            try:
                item = lire_item_par_cote(session, cote, fonds_id=fonds_obj.id)
            except ItemIntrouvable:
                typer.echo(f"Erreur : item {cote!r} introuvable.", err=True)
                raise typer.Exit(1) from None
            try:
                rapport = deposer_item(
                    session,
                    client,
                    item,
                    racines=racines,
                    statut=statut,
                    collection_doi=collection,
                    cree_par=config.utilisateur,
                    dry_run=not no_dry_run,
                )
            except DepotImpossible as e:
                typer.echo(f"Erreur : {e}", err=True)
                raise typer.Exit(1) from None
            except MetaInvalide as e:
                typer.echo(f"Erreur : métadonnées insuffisantes — {e}", err=True)
                raise typer.Exit(1) from None
            except ErreurNakala as e:
                _sortie_erreur_nakala_ecriture(e)

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "cote": rapport.cote,
                    "dry_run": rapport.dry_run,
                    "deja_depose": rapport.deja_depose,
                    "doi": rapport.doi,
                    "statut": statut,
                    "nb_fichiers": rapport.nb_fichiers,
                    "fichiers": list(rapport.fichiers),
                    "avertissements": list(rapport.avertissements),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if rapport.deja_depose:
        typer.echo(f"Item {rapport.cote!r} déjà déposé → {rapport.doi}.")
    elif no_dry_run:
        typer.echo(
            f"✓ Item {rapport.cote!r} déposé → {rapport.doi} "
            f"({rapport.nb_fichiers} fichier(s), statut {statut})."
        )
    else:
        typer.echo(
            f"[DRY-RUN] Déposerait l'item {rapport.cote!r} : "
            f"{rapport.nb_fichiers} fichier(s), {len(rapport.metas)} métadonnée(s), "
            f"statut {statut}."
        )
    for avert in rapport.avertissements:
        typer.echo(f"  ⚠ {avert}")
    if not no_dry_run and not rapport.deja_depose:
        typer.echo("Relancer avec --no-dry-run pour déposer réellement.")


@nakala_app.command("deposer-collection")
def cmd_nakala_deposer_collection(
    cote: str = typer.Argument(..., help="Cote de la collection ColleC."),
    fonds: str | None = typer.Option(
        None, "--fonds", "-f", help="Cote du fonds (désambiguïse une cote partagée)."
    ),
    statut_donnee: str = typer.Option("pending", "--statut-donnee"),
    statut_collection: str = typer.Option("private", "--statut-collection"),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Déposer réellement (sinon : aperçu)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Créer la collection Nakala + y déposer ses items (dry-run par défaut)."""
    config = _charger_config_ou_sortie(config_path)
    racines = dict(config.racines)
    with _client_ecriture_nakala_ou_sortie(config) as client:
        with _ouvrir_session_existante(db_path) as session:
            collection = _resoudre_collection_pour_export(session, cote, fonds)
            try:
                rapport = deposer_collection(
                    session,
                    client,
                    collection,
                    racines=racines,
                    statut_donnee=statut_donnee,
                    statut_collection=statut_collection,
                    cree_par=config.utilisateur,
                    dry_run=not no_dry_run,
                )
            except LectureSeuleNakala as e:
                typer.echo(f"Erreur : {e}", err=True)
                raise typer.Exit(code=1) from e
            except ErreurNakala as e:
                _sortie_erreur_nakala_ecriture(e)

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "collection_cote": rapport.collection_cote,
                    "dry_run": rapport.dry_run,
                    "collection_doi": rapport.collection_doi,
                    "collection_creee": rapport.collection_creee,
                    "statut_donnee": statut_donnee,
                    "statut_collection": statut_collection,
                    "deposes": [
                        {
                            "cote": r.cote,
                            "doi": r.doi,
                            "nb_fichiers": r.nb_fichiers,
                            "deja_depose": r.deja_depose,
                            "avertissements": list(r.avertissements),
                        }
                        for r in rapport.deposes
                    ],
                    "sautes": list(rapport.sautes),
                    "rattaches": [
                        {
                            "cote": r.cote,
                            "doi": r.doi,
                            "collections": list(r.manquantes),
                            "applique": r.applique,
                        }
                        for r in rapport.rattaches
                    ],
                    "non_deposables": list(rapport.non_deposables),
                    "erreurs": [
                        {"cote": c, "detail": detail} for c, detail in rapport.erreurs
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    mode = "RÉEL" if no_dry_run else "DRY-RUN"
    cible = rapport.collection_doi or "(à créer)"
    if rapport.collection_creee:
        cible += " (créée)"
    typer.echo(
        f"[{mode}] Collection {collection.cote} → {cible} : "
        f"{len(rapport.deposes)} déposé(s), {len(rapport.sautes)} déjà déposé(s), "
        f"{len(rapport.rattaches)} rattaché(s), "
        f"{len(rapport.non_deposables)} sans fichier local, "
        f"{len(rapport.erreurs)} erreur(s)."
    )
    for r in rapport.rattaches:
        typer.echo(f"  ↳ {r.cote} → {', '.join(r.manquantes)}")
    for c, detail in rapport.erreurs:
        typer.echo(f"  ✗ {c} : {detail}", err=True)
    if not no_dry_run:
        typer.echo("Relancer avec --no-dry-run pour déposer réellement.")


# ---------------------------------------------------------------------------
# Round-trip métadonnées — P3
# ---------------------------------------------------------------------------


def _nom_court_propriete(uri: str) -> str:
    """URI propriété → libellé court (`nkl:title`, `dcterms:subject`)."""
    if "#" in uri:
        return "nkl:" + uri.rsplit("#", 1)[-1]
    if "/dc/terms/" in uri:
        return "dcterms:" + uri.rsplit("/", 1)[-1]
    return uri


def _payload_push_json(rapport, no_dry_run: bool) -> dict:
    """Serialise `RapportPush` (pousser / pousser-collection items)
    pour la sortie JSON. Partage la structure entre les commandes
    qui consomment ce dataclass."""
    return {
        "cote": rapport.cote,
        "doi": rapport.doi,
        "dry_run": not no_dry_run,
        "applique": rapport.applique,
        "derive": rapport.derive,
        "a_des_changements": rapport.a_des_changements,
        "diffs": [
            {
                "property_uri": d.property_uri,
                "nom_court": _nom_court_propriete(d.property_uri),
                "avant": list(d.avant),
                "apres": list(d.apres),
            }
            for d in rapport.diffs
        ],
    }


def _afficher_diff_push(rapport, mode: str, no_dry_run: bool) -> None:
    """Sortie commune des commandes de push (diff + dérive)."""
    if rapport.derive:
        typer.echo(
            "⚠ Le dépôt distant a changé depuis le dernier rapatriement "
            "(dérive) — vérifier avant d'écraser.",
            err=True,
        )
    if not rapport.a_des_changements:
        typer.echo(
            f"Item {rapport.cote!r} ({rapport.doi}) : aucun changement à pousser."
        )
        return
    typer.echo(
        f"[{mode}] Item {rapport.cote!r} ({rapport.doi}) — "
        f"{len(rapport.diffs)} champ(s) à modifier :"
    )
    for d in rapport.diffs:
        avant = " | ".join(d.avant) or "∅"
        apres = " | ".join(d.apres) or "∅"
        typer.echo(f"  • {_nom_court_propriete(d.property_uri)} : {avant}  →  {apres}")
    if rapport.applique:
        typer.echo("✓ Métadonnées poussées sur Nakala.")
    elif not no_dry_run:
        typer.echo("Relancer avec --no-dry-run pour pousser.")


@nakala_app.command("pousser")
def cmd_nakala_pousser(
    cote: str = typer.Argument(..., help="Cote de l'item lié à Nakala."),
    fonds: str = typer.Option(..., "--fonds", "-f", help="Cote du fonds de l'item."),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Pousser réellement (sinon : diff)."
    ),
    forcer_publie: bool = typer.Option(
        False,
        "--force-published",
        help="Forcer le push sur un item déjà publié (status=published). "
        "DANGEREUX : modifier les métadonnées d'un item publié change "
        "ce qu'une citation externe reflète (titre, créateurs…). "
        "Sans ce flag, l'item publié est refusé.",
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Pousser les modifications de métadonnées d'un item vers son dépôt Nakala.

    Diff par défaut (dry-run) ; `--no-dry-run` applique le `PUT` (remplace les
    métadonnées). Signale une dérive si le distant a changé depuis le pull.

    **Garde-fou published** (passe 22) : refus par défaut si l'item est
    publié côté Nakala (DOI DataCite minté). Repasser avec
    `--force-published` pour confirmer.
    """
    from archives_tool.api.services.nakala_depot import DepotPublie

    config = _charger_config_ou_sortie(config_path)
    with (
        _client_nakala_ou_sortie(config) as lecture,
        _client_ecriture_nakala_ou_sortie(config) as ecriture,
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
            rapport = pousser_item(
                session,
                lecture,
                ecriture,
                item,
                dry_run=not no_dry_run,
                forcer_publie=forcer_publie,
                modifie_par=config.utilisateur,
            )
        except DepotImpossible as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except DepotPublie as e:
            typer.echo(f"Erreur : {e}", err=True)
            typer.echo(
                "Pour confirmer (DANGEREUX, modifie les citations externes), "
                "repasser avec --force-published.",
                err=True,
            )
            raise typer.Exit(1) from None
        except MetaInvalide as e:
            typer.echo(f"Erreur : métadonnées insuffisantes — {e}", err=True)
            raise typer.Exit(1) from None
        except ErreurNakala as e:
            _sortie_erreur_nakala_ecriture(e)

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                _payload_push_json(rapport, no_dry_run),
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    _afficher_diff_push(rapport, "RÉEL" if no_dry_run else "DRY-RUN", no_dry_run)


@nakala_app.command("publier")
def cmd_nakala_publier(
    cote: str = typer.Argument(..., help="Cote de l'item lié à Nakala."),
    fonds: str = typer.Option(..., "--fonds", "-f", help="Cote du fonds de l'item."),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Publier réellement (IRRÉVERSIBLE)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Publier le dépôt d'un item (`pending → published`).

    **Irréversible** : mint un DOI DataCite définitif. Dry-run par défaut.
    """
    config = _charger_config_ou_sortie(config_path)
    with (
        _client_nakala_ou_sortie(config) as lecture,
        _client_ecriture_nakala_ou_sortie(config) as ecriture,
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
            rapport = publier_item(
                session,
                lecture,
                ecriture,
                item,
                dry_run=not no_dry_run,
                modifie_par=config.utilisateur,
            )
        except DepotImpossible as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except MetaInvalide as e:
            typer.echo(f"Erreur : métadonnées insuffisantes — {e}", err=True)
            raise typer.Exit(1) from None
        except ErreurNakala as e:
            _sortie_erreur_nakala_ecriture(e)

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "cote": rapport.cote,
                    "doi": rapport.doi,
                    "dry_run": not no_dry_run,
                    "applique": rapport.applique,
                    "irreversible": True,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if rapport.applique:
        typer.echo(f"✓ Dépôt {rapport.doi} publié (DOI minté — irréversible).")
    else:
        typer.echo(
            f"[DRY-RUN] Publierait le dépôt {rapport.doi} (item {rapport.cote!r}). "
            "Relancer avec --no-dry-run — IRRÉVERSIBLE."
        )


@nakala_app.command("pousser-collection")
def cmd_nakala_pousser_collection(
    cote: str = typer.Argument(..., help="Cote de la collection ColleC."),
    fonds: str | None = typer.Option(
        None, "--fonds", "-f", help="Cote du fonds (désambiguïse une cote partagée)."
    ),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Pousser réellement (sinon : diff)."
    ),
    forcer_publie: bool = typer.Option(
        False,
        "--force-published",
        help="Forcer le push même sur les items déjà publiés. "
        "DANGEREUX : modifier les métadonnées d'un item publié change "
        "ce qu'une citation externe reflète. Les items publiés sont "
        "refusés (collectés dans `erreurs`) sans ce flag.",
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Pousser les métadonnées de la collection puis de ses items liés."""
    config = _charger_config_ou_sortie(config_path)
    with (
        _client_nakala_ou_sortie(config) as lecture,
        _client_ecriture_nakala_ou_sortie(config) as ecriture,
        _ouvrir_session_existante(db_path) as session,
    ):
        collection = _resoudre_collection_pour_export(session, cote, fonds)
        try:
            rapport = pousser_collection(
                session,
                lecture,
                ecriture,
                collection,
                dry_run=not no_dry_run,
                forcer_publie=forcer_publie,
                modifie_par=config.utilisateur,
            )
        except ErreurNakala as e:
            _sortie_erreur_nakala_ecriture(e)

    if format_sortie is _FormatRapport.JSON:
        import json

        mc = rapport.meta_collection
        typer.echo(
            json.dumps(
                {
                    "collection_cote": collection.cote,
                    "dry_run": not no_dry_run,
                    "meta_collection": (
                        _payload_push_json(mc, no_dry_run) if mc is not None else None
                    ),
                    "pousses": [
                        _payload_push_json(r, no_dry_run) for r in rapport.pousses
                    ],
                    "inchanges": [r.cote for r in rapport.inchanges],
                    "non_lies": list(rapport.non_lies),
                    "lecture_seule": list(rapport.lecture_seule),
                    "collection_lecture_seule": rapport.collection_lecture_seule,
                    "erreurs": [
                        {"cote": c, "detail": detail} for c, detail in rapport.erreurs
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    mode = "RÉEL" if no_dry_run else "DRY-RUN"
    # Entité collection (titre/description) d'abord.
    mc = rapport.meta_collection
    if rapport.collection_lecture_seule:
        typer.echo(
            f"Collection {collection.cote} : à un autre déposant sur Nakala — "
            "métadonnées de collection non poussées (items uniquement)."
        )
    elif mc is None:
        typer.echo(
            f"Collection {collection.cote} : pas de DOI Nakala — "
            "métadonnées de collection non poussées (items uniquement)."
        )
    elif not mc.a_des_changements:
        typer.echo(f"Métadonnées de collection ({mc.doi}) : aucun changement.")
    else:
        etat = "poussées" if mc.applique else "à pousser"
        typer.echo(
            f"Métadonnées de collection ({mc.doi}) — {len(mc.diffs)} champ(s) {etat} :"
        )
        for d in mc.diffs:
            avant = " | ".join(d.avant) or "∅"
            apres = " | ".join(d.apres) or "∅"
            typer.echo(
                f"  • {_nom_court_propriete(d.property_uri)} : {avant}  →  {apres}"
            )

    # Puis les items.
    verbe = "poussé(s)" if no_dry_run else "à pousser"
    typer.echo(
        f"[{mode}] Items de {collection.cote} : {len(rapport.pousses)} {verbe}, "
        f"{len(rapport.inchanges)} inchangé(s), {len(rapport.non_lies)} non lié(s), "
        f"{len(rapport.erreurs)} erreur(s)."
    )
    for r in rapport.pousses:
        typer.echo(f"  • {r.cote} : {len(r.diffs)} champ(s)")
    afficher_lecture_seule(rapport.lecture_seule, "laissé(s) de côté")
    for c, detail in rapport.erreurs:
        typer.echo(f"  ✗ {c} : {detail}", err=True)
    if not no_dry_run and (rapport.pousses or (mc and mc.a_des_changements)):
        typer.echo("Relancer avec --no-dry-run pour pousser.")


@nakala_app.command("publier-collection")
def cmd_nakala_publier_collection(
    cote: str = typer.Argument(..., help="Cote de la collection ColleC."),
    fonds: str | None = typer.Option(
        None, "--fonds", "-f", help="Cote du fonds (désambiguïse une cote partagée)."
    ),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Publier réellement (IRRÉVERSIBLE)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Publier tous les items liés d'une collection (`pending → published`).

    **Irréversible** : mint un DOI DataCite par item. Dry-run par défaut.
    """
    config = _charger_config_ou_sortie(config_path)
    with (
        _client_nakala_ou_sortie(config) as lecture,
        _client_ecriture_nakala_ou_sortie(config) as ecriture,
        _ouvrir_session_existante(db_path) as session,
    ):
        collection = _resoudre_collection_pour_export(session, cote, fonds)
        try:
            rapport = publier_collection(
                session,
                lecture,
                ecriture,
                collection,
                dry_run=not no_dry_run,
                modifie_par=config.utilisateur,
            )
        except ErreurNakala as e:
            _sortie_erreur_nakala_ecriture(e)

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "collection_cote": collection.cote,
                    "dry_run": not no_dry_run,
                    "irreversible": True,
                    "publies": [
                        {
                            "cote": r.cote,
                            "doi": r.doi,
                            "applique": r.applique,
                        }
                        for r in rapport.publies
                    ],
                    "non_lies": list(rapport.non_lies),
                    "lecture_seule": list(rapport.lecture_seule),
                    "non_publiables": list(rapport.non_publiables),
                    "erreurs": [
                        {"cote": c, "detail": detail} for c, detail in rapport.erreurs
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    mode = "RÉEL" if no_dry_run else "DRY-RUN"
    verbe = "publié(s)" if no_dry_run else "à publier"
    typer.echo(
        f"[{mode}] Collection {collection.cote} : {len(rapport.publies)} {verbe}, "
        f"{len(rapport.non_lies)} non lié(s), {len(rapport.erreurs)} erreur(s)."
    )
    afficher_lecture_seule(rapport.lecture_seule, "laissé(s) de côté")
    if rapport.non_publiables:
        typer.echo(
            f"  ⊘ {len(rapport.non_publiables)} item(s) partagé(s) en édition, "
            "publication réservée au propriétaire : "
            + ", ".join(rapport.non_publiables[:10])
        )
    for c, detail in rapport.erreurs:
        typer.echo(f"  ✗ {c} : {detail}", err=True)
    if not no_dry_run and rapport.publies:
        typer.echo("Relancer avec --no-dry-run pour publier — IRRÉVERSIBLE.")
