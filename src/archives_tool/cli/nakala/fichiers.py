"""Nakala, fichiers d'un dépôt : comparer, pousser. Dry-run par défaut."""

from __future__ import annotations

from pathlib import Path

import typer

from archives_tool.api.services.items import (
    ItemIntrouvable,
    lire_item_par_cote,
)

from archives_tool.api.services.nakala_depot import (
    DepotImpossible,
)
from archives_tool.api.services.nakala_fichiers import (
    ComparaisonImpossible,
    BackfillIncomplet,
    ContenuDuplique,
    DepotPublie,
    FichierFantomeDistant,
    IncoherenceFichierORM,
    OrphelinsDetectes,
    PushImpossible,
    ReponseLectureInvalide,
    UploadInvalide,
    comparer_fichiers_item,
    pousser_fichiers_item,
)
from archives_tool.external.nakala.client import (
    ErreurNakala,
)
from archives_tool.cli._commun import (
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
    _resoudre_fonds_ou_sortie,
    _DB_PATH_OPTION,
    _FormatRapport,
)
from archives_tool.cli._clients import (
    _CONFIG_OPTION_NAKALA,
    _client_nakala_ou_sortie,
    _client_ecriture_nakala_ou_sortie,
)
from archives_tool.cli.nakala._app import nakala_app


@nakala_app.command("comparer-fichiers")
def cmd_nakala_comparer_fichiers(
    cote: str = typer.Argument(..., help="Cote de l'item lié à Nakala."),
    fonds: str = typer.Option(..., "--fonds", "-f", help="Cote du fonds de l'item."),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Comparer les fichiers d'un item ColleC vs son dépôt Nakala (P3+b).

    Lecture seule, **aucune écriture**. Recalcule le SHA-1 des binaires
    locaux et confronte aux fichiers distants. Classifie en :

    - **nouveaux** : à uploader au push (binaire local jamais déposé).
    - **modifiés** : à ré-uploader (binaire local changé).
    - **inchangés** : à conserver tels quels.
    - **Nakala-only sans local** : pas de binaire local résolvable — au
      push, **danger** s'ils ne sont pas préservés explicitement.
    - **orphelins distants** : sur Nakala mais plus en local — au push,
      ils seraient supprimés côté Nakala.

    Le palier P3+c (push effectif) refusera par défaut s'il y a des
    orphelins distants ou des Nakala-only sans local. Cette commande
    sert d'aperçu humain avant de décider.
    """
    config = _charger_config_ou_sortie(config_path)
    racines = dict(config.racines)
    with (
        _client_nakala_ou_sortie(config) as lecture,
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
            rapport = comparer_fichiers_item(
                session,
                lecture,
                item,
                racines=racines,
            )
        except ComparaisonImpossible as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except ErreurNakala as e:
            typer.echo(f"Erreur Nakala : {e}", err=True)
            raise typer.Exit(1) from None

    if format_sortie is _FormatRapport.JSON:
        import json

        def _fc(fc):
            return {
                "fichier_id": fc.fichier_id,
                "nom_fichier": fc.nom_fichier,
                "ordre": fc.ordre,
                "sha1_local": fc.sha1_local,
                "sha1_distant": fc.sha1_distant,
            }

        typer.echo(
            json.dumps(
                {
                    "cote_item": rapport.cote_item,
                    "doi": rapport.doi,
                    "aucun_changement": rapport.aucun_changement,
                    "nouveaux": [_fc(fc) for fc in rapport.nouveaux],
                    "modifies": [_fc(fc) for fc in rapport.modifies],
                    "inchanges": [_fc(fc) for fc in rapport.inchanges],
                    "nakala_only_sans_local": [
                        _fc(fc) for fc in rapport.nakala_only_sans_local
                    ],
                    "non_actifs_a_retirer": [
                        _fc(fc) for fc in rapport.non_actifs_a_retirer
                    ],
                    "fichiers_fantomes": [_fc(fc) for fc in rapport.fichiers_fantomes],
                    "descriptions_divergentes": [
                        _fc(fc) for fc in rapport.descriptions_divergentes
                    ],
                    "ordre_divergent": rapport.ordre_divergent,
                    "orphelins_distants": [
                        {"sha1": fo.sha1, "nom_fichier": fo.nom_fichier}
                        for fo in rapport.orphelins_distants
                    ],
                    "mod_date_distant": rapport.mod_date_distant,
                    "statut_distant": rapport.statut_distant,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    typer.echo(f"Item {rapport.cote_item} ↔ dépôt {rapport.doi}")
    if rapport.statut_distant:
        typer.echo(f"  Statut distant : {rapport.statut_distant}")
    typer.echo(
        f"  Inchangés : {len(rapport.inchanges)}"
        f" · Modifiés : {len(rapport.modifies)}"
        f" · Nouveaux : {len(rapport.nouveaux)}"
        f" · Orphelins distants : {len(rapport.orphelins_distants)}"
        f" · Nakala-only sans local : {len(rapport.nakala_only_sans_local)}"
        f" · Non-ACTIF à retirer : {len(rapport.non_actifs_a_retirer)}"
        f" · Fichiers fantômes : {len(rapport.fichiers_fantomes)}"
        f" · Transcriptions modifiées : {len(rapport.descriptions_divergentes)}"
    )
    if rapport.ordre_divergent:
        typer.echo("  Ordre des fichiers différent de Nakala : renvoyé au push.")
    # Avertissements forts pour les conditions a fixer (diagnostic) ou
    # a confirmer (consent) - alignes sur les garde-fous du service.
    if rapport.fichiers_fantomes:
        typer.echo(
            "  ✗ Fichiers fantômes détectés : sha1_nakala désynchronisé. "
            "Re-rapatrier ou nettoyer manuellement avant push."
        )
    if rapport.statut_distant == "published":
        typer.echo(
            "  ⚠ DANGER : item publié — push modifie les DOIs DataCite, "
            "casse les citations externes."
        )
    if rapport.aucun_changement and not rapport.nakala_only_sans_local:
        typer.echo("  ✓ Aucun changement à pousser.")
        return
    if rapport.aucun_changement:
        typer.echo(
            "  ⚠ Aucun changement à pousser mais des Nakala-only sans local "
            "sont signalés — vérifier au push."
        )

    def _detail_liste(titre: str, items: list, formatter) -> None:
        if not items:
            return
        typer.echo(f"  {titre} :")
        for i in items:
            typer.echo(f"    • {formatter(i)}")

    _detail_liste(
        "Nouveaux (à uploader)",
        rapport.nouveaux,
        lambda fc: (
            f"[{fc.ordre:02d}] {fc.nom_fichier} (sha1 local: {fc.sha1_local[:12]}…)"
        ),
    )
    _detail_liste(
        "Modifiés (sha1 a changé)",
        rapport.modifies,
        lambda fc: (
            f"[{fc.ordre:02d}] {fc.nom_fichier} "
            f"({fc.sha1_distant[:12]}… → {fc.sha1_local[:12]}…)"
        ),
    )
    _detail_liste(
        "Nakala-only sans binaire local",
        rapport.nakala_only_sans_local,
        lambda fc: (
            f"[{fc.ordre:02d}] {fc.nom_fichier}"
            + (f" (sha1 distant: {fc.sha1_distant[:12]}…)" if fc.sha1_distant else "")
        ),
    )
    _detail_liste(
        "Orphelins distants (présents Nakala, absents locaux)",
        rapport.orphelins_distants,
        lambda fo: f"{fo.nom_fichier or '(sans nom)'} (sha1: {fo.sha1[:12]}…)",
    )
    _detail_liste(
        "Non-ACTIF avec pendant Nakala (seront retirés au push)",
        rapport.non_actifs_a_retirer,
        lambda fc: (
            f"[{fc.ordre:02d}] {fc.nom_fichier}"
            + (f" (sha1 distant: {fc.sha1_distant[:12]}…)" if fc.sha1_distant else "")
        ),
    )
    _detail_liste(
        "Fichiers fantômes (sha1_nakala désynchronisé — bloquent le push)",
        rapport.fichiers_fantomes,
        lambda fc: (
            f"[{fc.ordre:02d}] {fc.nom_fichier}"
            + (f" (sha1 fantôme: {fc.sha1_distant[:12]}…)" if fc.sha1_distant else "")
        ),
    )
    _detail_liste(
        "Transcriptions modifiées (binaire identique, description à pousser — S7)",
        rapport.descriptions_divergentes,
        lambda fc: f"[{fc.ordre:02d}] {fc.nom_fichier}",
    )


@nakala_app.command("pousser-fichiers")
def cmd_nakala_pousser_fichiers(
    cote: str = typer.Argument(..., help="Cote de l'item lié à Nakala."),
    fonds: str = typer.Option(..., "--fonds", "-f", help="Cote du fonds de l'item."),
    no_dry_run: bool = typer.Option(
        False,
        "--no-dry-run",
        help="Appliquer effectivement le push (sinon : aperçu sans écriture).",
    ),
    retirer_orphelins: bool = typer.Option(
        False,
        "--retirer-orphelins",
        help="Autoriser le retrait des orphelins distants. Sur dépôt "
        "`pending` : retrait effectif (le dépôt entier reste "
        "supprimable via `supprimer_depot`). Sur `published` : "
        "versioning automatique côté Nakala — l'ancienne version "
        "(avec les fichiers retirés) reste accessible.",
    ),
    forcer_publie: bool = typer.Option(
        False,
        "--force-published",
        help="Forcer la modification des fichiers d'un item déjà publié "
        "(status=published). DANGEREUX : casse l'intégrité des "
        "citations externes (DOIs DataCite des fichiers déjà mintés). "
        "Sans ce flag, l'item publié est refusé.",
    ),
    utilisateur: str | None = typer.Option(
        None,
        "--utilisateur",
        help="Surcharge `config.utilisateur` pour tracer la modification.",
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Pousser les fichiers d'un item ColleC vers son dépôt Nakala (P3+c).

    Pipeline : compare (palier b) → garde-fous → upload nouveaux/modifies
    → `PUT /datas/{id}` avec `files[]` cible → mise à jour de
    `Fichier.sha1_nakala`. **Dry-run par défaut** : affiche le plan
    sans toucher au distant. ``--no-dry-run`` applique.

    **Garde-fous** :

    - Si l'item n'a pas de `doi_nakala` → erreur (utiliser `nakala
      deposer` d'abord).
    - Si aucun changement détecté → no-op (exit 0).
    - Si des orphelins distants sont détectés (fichiers présents sur
      Nakala mais absents en local) → refus, ré-essayer avec
      ``--retirer-orphelins``.
    - Si le plan cible serait vide après retrait des orphelins (cas
      extrême) → refus (PUT files=[] est silencieusement ignoré
      par Nakala — utiliser ``supprimer_depot`` + redéposer).
    """
    config = _charger_config_ou_sortie(config_path)
    racines = dict(config.racines)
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
            rapport = pousser_fichiers_item(
                session,
                lecture,
                ecriture,
                item,
                racines=racines,
                dry_run=not no_dry_run,
                retirer_orphelins=retirer_orphelins,
                forcer_publie=forcer_publie,
                modifie_par=utilisateur or config.utilisateur,
            )
        except DepotImpossible as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except ComparaisonImpossible as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except DepotPublie as e:
            typer.echo(f"Erreur : {e}", err=True)
            typer.echo(
                "Pour confirmer (DANGEREUX, casse les citations externes), "
                "repasser avec --force-published.",
                err=True,
            )
            raise typer.Exit(1) from None
        except FichierFantomeDistant as e:
            typer.echo(f"Erreur de cohérence DB ↔ Nakala : {e}", err=True)
            raise typer.Exit(1) from None
        except BackfillIncomplet as e:
            typer.echo(f"Erreur : {e}", err=True)
            typer.echo(
                "Re-rapatrier l'item depuis Nakala (le rapatriement remplit "
                "sha1_nakala), ou nettoyer manuellement les Fichier ColleC "
                "concernés avant de pousser.",
                err=True,
            )
            raise typer.Exit(1) from None
        except OrphelinsDetectes as e:
            typer.echo(f"Erreur : {e}", err=True)
            typer.echo(
                "Repasser avec --retirer-orphelins pour confirmer le retrait.",
                err=True,
            )
            raise typer.Exit(1) from None
        except PushImpossible as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except ContenuDuplique as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except UploadInvalide as e:
            typer.echo(f"Erreur upload Nakala invalide : {e}", err=True)
            typer.echo(
                "Cleanup des uploads precedents tente. Verifier l'etat distant "
                "via `archives-tool nakala montrer <cote>` avant de relancer.",
                err=True,
            )
            raise typer.Exit(1) from None
        except ReponseLectureInvalide as e:
            typer.echo(f"Erreur lecture Nakala invalide : {e}", err=True)
            typer.echo(
                "Reponse inattendue du client - bug proxy ou changement "
                "format Nakala ?",
                err=True,
            )
            raise typer.Exit(1) from None
        except IncoherenceFichierORM as e:
            typer.echo(f"Erreur de cohérence (race condition) : {e}", err=True)
            typer.echo(
                "Un Fichier ColleC a probablement été muté par une autre "
                "session entre comparer et pousser. Relancer la commande "
                "pour re-comparer avec l'état courant.",
                err=True,
            )
            raise typer.Exit(1) from None
        except ErreurNakala as e:
            typer.echo(f"Erreur Nakala : {e}", err=True)
            raise typer.Exit(1) from None

    if format_sortie is _FormatRapport.JSON:
        import json

        def _entree(p):
            return {
                "ordre": p.ordre,
                "nom_fichier": p.nom_fichier,
                "categorie": p.categorie,
                "sha1": p.sha1,
            }

        def _fc(fc):
            """Serialise un FichierCompare."""
            return {
                "fichier_id": fc.fichier_id,
                "nom_fichier": fc.nom_fichier,
                "ordre": fc.ordre,
                "sha1_local": fc.sha1_local,
                "sha1_distant": fc.sha1_distant,
            }

        def _fo(fo):
            """Serialise un FichierOrphelin."""
            return {"sha1": fo.sha1, "nom_fichier": fo.nom_fichier}

        compare_json = None
        if rapport.compare is not None:
            cmp = rapport.compare
            compare_json = {
                "inchanges": [_fc(fc) for fc in cmp.inchanges],
                "modifies": [_fc(fc) for fc in cmp.modifies],
                "nouveaux": [_fc(fc) for fc in cmp.nouveaux],
                "nakala_only_sans_local": [
                    _fc(fc) for fc in cmp.nakala_only_sans_local
                ],
                "non_actifs_a_retirer": [_fc(fc) for fc in cmp.non_actifs_a_retirer],
                "fichiers_fantomes": [_fc(fc) for fc in cmp.fichiers_fantomes],
                "descriptions_divergentes": [
                    _fc(fc) for fc in cmp.descriptions_divergentes
                ],
                "orphelins_distants": [_fo(fo) for fo in cmp.orphelins_distants],
                "mod_date_distant": cmp.mod_date_distant,
                "statut_distant": cmp.statut_distant,
            }

        typer.echo(
            json.dumps(
                {
                    "cote_item": rapport.cote_item,
                    "doi": rapport.doi,
                    "dry_run": rapport.dry_run,
                    "applique": rapport.applique,
                    "raison": rapport.raison,
                    "derive": rapport.derive,
                    "plan": [_entree(p) for p in rapport.plan],
                    "sha1s_uploades": rapport.sha1s_uploades,
                    "sha1s_retires": rapport.sha1s_retires,
                    "compare": compare_json,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    # Format text
    mode = (
        "DRY-RUN" if rapport.dry_run else ("APPLIQUÉ" if rapport.applique else "NO-OP")
    )
    typer.echo(
        f"Item {rapport.cote_item} ↔ dépôt {rapport.doi} : push fichiers [{mode}]"
    )

    if rapport.derive:
        typer.echo(
            "  ⚠ Dérive détectée : le dépôt distant a changé depuis le "
            "dernier pull cache. Re-comparer recommandé avant push."
        )

    # Avertissement si l'item est publié et qu'on force le push (sans
    # ce flag, DepotPublie aurait été levé en amont).
    if rapport.compare is not None and rapport.compare.statut_distant == "published":
        typer.echo(
            "  ⚠ DANGER : item publié — modifier les fichiers casse "
            "l'intégrité des citations externes (DOIs DataCite mintés)."
        )

    if rapport.raison == "aucun_changement":
        typer.echo("  ✓ Aucun changement à pousser.")
        return

    # Compte par categorie
    if rapport.compare is not None:
        cmp = rapport.compare
        typer.echo(
            f"  Compare : {len(cmp.inchanges)} inchangé(s)"
            f" · {len(cmp.modifies)} modifié(s)"
            f" · {len(cmp.nouveaux)} nouveau(x)"
            f" · {len(cmp.nakala_only_sans_local)} Nakala-only"
            f" · {len(cmp.orphelins_distants)} orphelin(s) distant(s)"
            f" · {len(cmp.non_actifs_a_retirer)} non-ACTIF avec pendant Nakala"
            f" · {len(cmp.descriptions_divergentes)} transcription(s) modifiée(s)"
        )

        # Avertissement explicite si des Fichier non-ACTIF (corbeille
        # ou remplacés) vont être retirés. Le mécanisme corbeille UI
        # n'existe pas encore en V0.10 — si cette ligne se déclenche,
        # un user a posé l'état manuellement (CLI / API directe).
        if cmp.non_actifs_a_retirer:
            typer.echo(
                "  ⚠ Fichier ColleC non-ACTIF (corbeille/remplacé) seront "
                "retirés côté Nakala :"
            )
            for nac in cmp.non_actifs_a_retirer[:5]:
                typer.echo(
                    f"      [{nac.ordre:02d}] {nac.nom_fichier} "
                    f"(sha1: {(nac.sha1_distant or '')[:12]}…)"
                )
            if len(cmp.non_actifs_a_retirer) > 5:
                typer.echo(f"      (+ {len(cmp.non_actifs_a_retirer) - 5} autres)")

    if rapport.sha1s_retires:
        typer.echo(f"  Total retraits Nakala : {len(rapport.sha1s_retires)} fichier(s)")

    # Detail plan
    if rapport.plan:
        typer.echo("  Plan (ordre Fichier respecté côté Nakala) :")
        for p in rapport.plan:
            sha_court = p.sha1[:12] + "…" if p.sha1 else "(pending upload)"
            typer.echo(
                f"    [{p.ordre:02d}] {p.nom_fichier:<30} "
                f"{p.categorie:<12} sha1={sha_court}"
            )

    if rapport.applique:
        n_uploads = len(rapport.sha1s_uploades)
        typer.echo(
            f"  ✓ PUT envoyé. {n_uploads} upload(s), "
            f"{len(rapport.plan)} entrée(s) dans files[]."
        )
    elif rapport.dry_run:
        typer.echo("  Relancer avec --no-dry-run pour appliquer.")
