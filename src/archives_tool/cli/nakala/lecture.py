"""Nakala, lecture : montrer, citer, rapatrier, rafraîchir, exporter en
tableur (dépôt ou collection)."""

from __future__ import annotations

import enum
from pathlib import Path

import typer

from archives_tool.api.services.items import (
    ItemInvalide,
)

from archives_tool.api.services.fonds import (
    FondsIntrouvable,
)
from archives_tool.api.services.nakala import (
    RafraichissementImpossible,
    RapatriementInvalide,
    rafraichir,
    rafraichir_collection,
    rapatrier,
    rapatrier_collections,
    titre_collection_nakala,
)
from archives_tool.external.nakala.client import (
    ClientLectureNakala,
    ErreurNakala,
    NakalaAuthRefusee,
    NakalaInjoignable,
    NakalaIntrouvable,
    normaliser_identifiant_nakala,
)
from archives_tool.external.nakala.collection import iterer_donnees_collection
from archives_tool.external.nakala.mapper import mapper_depot
from archives_tool.external.nakala.tableur import (
    lignes_niveau_donnee,
    lignes_niveau_fichier,
)
from archives_tool.external.nakala.tableur_io import ecrire_csv, ecrire_xlsx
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
)
from archives_tool.cli.nakala._app import afficher_lecture_seule, nakala_app


def _lire_depot_ou_sortie(client: ClientLectureNakala, doi: str) -> dict:
    try:
        return client.lire_depot(doi)
    except NakalaIntrouvable:
        typer.echo(f"Erreur : dépôt {doi!r} introuvable sur Nakala.", err=True)
        raise typer.Exit(1) from None
    except NakalaAuthRefusee:
        typer.echo(
            f"Erreur : accès refusé à {doi!r} — clé API manquante/invalide "
            "(dépôt privé/embargo ?).",
            err=True,
        )
        raise typer.Exit(1) from None
    except NakalaInjoignable as e:
        typer.echo(f"Erreur : Nakala injoignable ({e}).", err=True)
        raise typer.Exit(1) from None
    except ErreurNakala as e:
        typer.echo(f"Erreur Nakala : {e}", err=True)
        raise typer.Exit(1) from None


@nakala_app.command("montrer")
def cmd_nakala_montrer(
    doi: str = typer.Argument(..., help="DOI/identifiant Nakala (10.34847/nkl.…)."),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    config_path: Path = _CONFIG_OPTION_NAKALA,
) -> None:
    """Lire et afficher un dépôt Nakala (lecture seule, sans toucher la base)."""
    doi = normaliser_identifiant_nakala(doi)
    config = _charger_config_ou_sortie(config_path)
    with _client_nakala_ou_sortie(config) as client:
        brut = _lire_depot_ou_sortie(client, doi)
        # S4 : citation prête à l'emploi, seulement si publié (sinon Nakala
        # renvoie « non citable »). Best-effort — ne casse pas `montrer`.
        citation: str | None = None
        if brut.get("status") == "published":
            try:
                citation = client.citation(doi)
            except ErreurNakala:
                citation = None
    depot = mapper_depot(brut)

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "identifiant": depot.identifiant,
                    "statut": depot.statut,
                    "citation": citation,
                    "titre": depot.titre,
                    "createurs": depot.createurs,
                    "date": depot.date,
                    "type_coar": depot.type_coar,
                    "langues": depot.langues,
                    "description": depot.description,
                    "sujets": depot.sujets,
                    "licence": depot.licence,
                    "nb_fichiers": len(depot.fichiers),
                    # Trou AC (passe 18) : liste fichiers exposee en JSON
                    # pour audits downstream sans 2e appel. Le compteur
                    # `nb_fichiers` reste pour compat retro.
                    "fichiers": [
                        {
                            "nom": f.nom,
                            "sha1": f.sha1,
                            "taille": f.taille,
                            "mime": f.mime,
                            "embargo_actif": f.embargo_actif,
                        }
                        for f in depot.fichiers
                    ],
                    "metadonnees": depot.metadonnees,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    typer.echo(f"Dépôt {depot.identifiant} [{depot.statut or '?'}]")
    typer.echo(f"  Titre      : {depot.titre or '—'}")
    typer.echo(f"  Créateurs  : {', '.join(depot.createurs) or '—'}")
    typer.echo(f"  Date       : {depot.date or '—'}")
    typer.echo(f"  Type COAR  : {depot.type_coar or '—'}")
    typer.echo(f"  Langues    : {', '.join(depot.langues) or '—'}")
    typer.echo(f"  Licence    : {depot.licence or '—'}")
    typer.echo(f"  Sujets     : {', '.join(depot.sujets) or '—'}")
    typer.echo(f"  Fichiers   : {len(depot.fichiers)}")
    # Trou AC : si peu de fichiers, lister directement (utile pour
    # audit visuel sans devoir aller sur nakala.fr). Au-dela de 20,
    # message qui pointe vers --format json.
    if depot.fichiers and len(depot.fichiers) <= 20:
        for f in depot.fichiers:
            sha = (f.sha1 or "")[:12] + "…" if f.sha1 else "(sans sha1)"
            taille = f"{f.taille} o" if f.taille else "?"
            embargo = " [EMBARGO]" if f.embargo_actif else ""
            typer.echo(f"    • {f.nom or '(sans nom)'} ({sha}, {taille}){embargo}")
    elif depot.fichiers:
        typer.echo(
            f"    (liste tronquée, utiliser --format json pour les "
            f"{len(depot.fichiers)} fichiers)"
        )
    if depot.metadonnees:
        typer.echo(f"  Métadonnées: {', '.join(sorted(depot.metadonnees))}")
    if citation:
        typer.echo(f"  Citation   : {citation}")


@nakala_app.command("citer")
def cmd_nakala_citer(
    doi: str = typer.Argument(..., help="DOI/identifiant Nakala (10.34847/nkl.…)."),
    format_sortie: _FormatRapport = typer.Option(_FormatRapport.TEXT, "--format"),
    config_path: Path = _CONFIG_OPTION_NAKALA,
) -> None:
    """Afficher la citation bibliographique d'un dépôt Nakala (S4).

    `GET /datas/{id}/citation` (lecture seule). Une citation n'a de sens que
    pour un dépôt **publié** (DOI DataCite minté) ; un dépôt pending renvoie
    un texte « non citable ».
    """
    doi = normaliser_identifiant_nakala(doi)
    config = _charger_config_ou_sortie(config_path)
    with _client_nakala_ou_sortie(config) as client:
        try:
            citation = client.citation(doi)
        except NakalaIntrouvable:
            typer.echo(f"Erreur : dépôt {doi!r} introuvable sur Nakala.", err=True)
            raise typer.Exit(1) from None
        except ErreurNakala as e:
            typer.echo(f"Erreur Nakala : {e}", err=True)
            raise typer.Exit(1) from None
    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps({"doi": doi, "citation": citation}, ensure_ascii=False, indent=2)
        )
        return
    typer.echo(citation or "(aucune citation — le dépôt est-il publié ?)")


@nakala_app.command("rapatrier")
def cmd_nakala_rapatrier(
    doi: str = typer.Argument(..., help="DOI/identifiant Nakala à rapatrier."),
    fonds: str = typer.Option(..., "--fonds", "-f", help="Cote du fonds cible."),
    cote: str | None = typer.Option(
        None, "--cote", help="Cote de l'item (sinon dérivée du DOI)."
    ),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Créer réellement (sinon : aperçu)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Créer un item ColleC depuis un dépôt Nakala (dry-run par défaut)."""
    doi = normaliser_identifiant_nakala(doi)
    config = _charger_config_ou_sortie(config_path)
    with _client_nakala_ou_sortie(config) as client:
        brut = _lire_depot_ou_sortie(client, doi)
        base_url = client.base_url
    depot = mapper_depot(brut)

    with _ouvrir_session_existante(db_path) as session:
        fonds_obj = _resoudre_fonds_ou_sortie(session, fonds)
        assert fonds_obj is not None
        try:
            rapport = rapatrier(
                session,
                depot,
                brut,
                fonds_id=fonds_obj.id,
                cote=cote,
                cree_par=config.utilisateur,
                dry_run=not no_dry_run,
                base_url=base_url,
            )
        except RapatriementInvalide as e:
            typer.echo(f"Erreur : {e.erreurs}", err=True)
            raise typer.Exit(2) from None
        except ItemInvalide as e:
            # Ex. cote dérivée en collision avec un autre item du fonds.
            typer.echo(
                f"Erreur : item invalide ({e.erreurs}). "
                "Fournir une cote explicite via --cote ?",
                err=True,
            )
            raise typer.Exit(1) from None

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "doi": doi,
                    "cote": rapport.cote,
                    "fonds_id": rapport.fonds_id,
                    "fonds_cote": fonds,
                    "dry_run": rapport.dry_run,
                    "deja_existant": rapport.deja_existant,
                    "item_id": rapport.item_id,
                    "nb_fichiers": rapport.nb_fichiers,
                    "collections_liees": rapport.collections_liees,
                    "collections_inconnues": rapport.collections_inconnues,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    mode = "RÉEL" if no_dry_run else "DRY-RUN"
    if rapport.deja_existant:
        typer.echo(
            f"[{mode}] Dépôt déjà rapatrié → item {rapport.cote!r} "
            f"(id={rapport.item_id}). Utiliser `nakala rafraichir` pour mettre à jour."
        )
    elif no_dry_run:
        typer.echo(
            f"✓ Item {rapport.cote!r} créé (id={rapport.item_id}) dans le fonds {fonds} "
            f"— {rapport.nb_fichiers} fichier(s) Nakala."
        )
    else:
        typer.echo(
            f"[DRY-RUN] Créerait l'item {rapport.cote!r} dans le fonds {fonds}. "
            "Relancer avec --no-dry-run pour créer."
        )

    # S3 — appartenance aux collections Nakala réconciliée au pull.
    if rapport.collections_liees:
        typer.echo(
            "  Rattaché aux collections ColleC : "
            + ", ".join(rapport.collections_liees)
        )
    if rapport.collections_inconnues:
        typer.echo(
            "  Collections Nakala sans miroir ColleC (non rattachées) : "
            + ", ".join(rapport.collections_inconnues)
        )


@nakala_app.command("rafraichir")
def cmd_nakala_rafraichir(
    doi: str = typer.Argument(..., help="DOI d'un dépôt déjà rapatrié."),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Appliquer l'overwrite (sinon : diff seul)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Re-tirer un dépôt et le comparer / réappliquer sur l'item lié
    (diff par défaut, overwrite avec --no-dry-run)."""
    doi = normaliser_identifiant_nakala(doi)
    config = _charger_config_ou_sortie(config_path)
    with _client_nakala_ou_sortie(config) as client:
        brut = _lire_depot_ou_sortie(client, doi)
    depot = mapper_depot(brut)

    with _ouvrir_session_existante(db_path) as session:
        try:
            rapport = rafraichir(
                session,
                depot,
                brut,
                modifie_par=config.utilisateur,
                dry_run=not no_dry_run,
            )
        except RafraichissementImpossible as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except ItemInvalide as e:
            # Ex. dépôt sans titre → l'overwrite serait invalide.
            typer.echo(f"Erreur : overwrite invalide ({e.erreurs}).", err=True)
            raise typer.Exit(1) from None

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "doi": doi,
                    "item_cote": rapport.item_cote,
                    "item_id": rapport.item_id,
                    "dry_run": not no_dry_run,
                    "applique": rapport.applique,
                    "a_des_changements": rapport.a_des_changements,
                    "metadonnees_modifiees": rapport.metadonnees_modifiees,
                    "diffs": [
                        {"champ": d.champ, "avant": d.avant, "apres": d.apres}
                        for d in rapport.diffs
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if not rapport.a_des_changements:
        typer.echo(f"Item {rapport.item_cote!r} déjà à jour (aucun changement).")
        return
    typer.echo(f"Item {rapport.item_cote!r} — changements :")
    for d in rapport.diffs:
        typer.echo(f"  {d.champ:12} : {d.avant or '—'}  →  {d.apres or '—'}")
    if rapport.metadonnees_modifiees:
        typer.echo("  métadonnées  : (mises à jour Nakala)")
    if rapport.applique:
        typer.echo("✓ Overwrite appliqué.")
    else:
        typer.echo("[DRY-RUN] Relancer avec --no-dry-run pour appliquer.")


class _GranulariteTableur(str, enum.Enum):
    DONNEE = "donnee"
    FICHIER = "fichier"


class _FormatTableur(str, enum.Enum):
    CSV = "csv"
    XLSX = "xlsx"


def _lire_collection_ou_sortie(client: ClientLectureNakala, doi: str) -> dict:
    """Comme `_lire_depot_ou_sortie` mais pour une collection."""
    try:
        return client.lire_collection(doi)
    except NakalaIntrouvable:
        typer.echo(f"Erreur : collection {doi!r} introuvable sur Nakala.", err=True)
        raise typer.Exit(1) from None
    except NakalaAuthRefusee:
        typer.echo(
            f"Erreur : accès refusé à {doi!r} — clé API manquante/invalide.",
            err=True,
        )
        raise typer.Exit(1) from None
    except NakalaInjoignable as e:
        typer.echo(f"Erreur : Nakala injoignable ({e}).", err=True)
        raise typer.Exit(1) from None
    except ErreurNakala as e:
        typer.echo(f"Erreur Nakala : {e}", err=True)
        raise typer.Exit(1) from None


@nakala_app.command("exporter-tableur")
def cmd_nakala_exporter_tableur(
    doi: str = typer.Argument(..., help="DOI/identifiant de la collection Nakala."),
    granularite: _GranulariteTableur = typer.Option(
        _GranulariteTableur.DONNEE,
        "--granularite",
        help="donnee = 1 ligne/donnée ; fichier = 1 ligne/fichier (+ colonnes techniques).",
    ),
    format_sortie: _FormatTableur = typer.Option(
        _FormatTableur.CSV, "--format", help="csv ou xlsx."
    ),
    sep: str = typer.Option(";", "--sep", help="Séparateur CSV (ignoré en xlsx)."),
    sortie: Path | None = typer.Option(
        None,
        "--sortie",
        help="Chemin de sortie (défaut : <doi>_<granularite>.<ext> dans le cwd).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
) -> None:
    """Exporter une collection Nakala en tableur (lecture seule, sans base).

    Au choix : niveau **donnée** (toutes les métadonnées en colonnes) ou
    niveau **fichier** (métadonnées de la donnée recopiées + colonnes
    techniques du fichier : nom, sha1, mime, taille, embargo…).
    """
    doi = normaliser_identifiant_nakala(doi)
    config = _charger_config_ou_sortie(config_path)
    with _client_nakala_ou_sortie(config) as client:
        meta = _lire_collection_ou_sortie(client, doi)
        titre = titre_collection_nakala(meta)
        donnees = list(iterer_donnees_collection(client, doi))

    if granularite is _GranulariteTableur.FICHIER:
        tableur = lignes_niveau_fichier(donnees)
    else:
        tableur = lignes_niveau_donnee(donnees)

    ext = format_sortie.value
    if sortie is None:
        slug = doi.replace("/", "_").replace(".", "_")
        sortie = Path.cwd() / f"{slug}_{granularite.value}.{ext}"

    if format_sortie is _FormatTableur.XLSX:
        ecrire_xlsx(tableur, sortie, titre_collection=titre)
    else:
        ecrire_csv(tableur, sortie, sep=sep)

    typer.echo(
        f"✓ {len(donnees)} donnée(s) → {len(tableur.lignes)} ligne(s) "
        f"({granularite.value}, {ext}) : {sortie}"
    )


@nakala_app.command("rapatrier-collection")
def cmd_nakala_rapatrier_collection(
    dois: list[str] = typer.Argument(
        ..., help="DOI/identifiant d'une ou plusieurs collections Nakala."
    ),
    fonds: str | None = typer.Option(
        None,
        "--fonds",
        "-f",
        help="Cote du fonds cible (sinon un fonds est créé : depuis la collection "
        "s'il n'y en a qu'une, sinon --nouveau-fonds).",
    ),
    nouveau_fonds: str | None = typer.Option(
        None,
        "--nouveau-fonds",
        help="Cote du fonds à créer (obligatoire pour plusieurs collections sans "
        "--fonds) ; ses collections arrivent à plat.",
    ),
    titre_fonds: str | None = typer.Option(
        None,
        "--titre-fonds",
        help="Titre du fonds créé (défaut : celui de la collection).",
    ),
    collection: str | None = typer.Option(
        None,
        "--collection",
        "-c",
        help="Cote de la collection du fonds qui reçoit la collection Nakala "
        "(créée si absente ; une seule collection Nakala).",
    ),
    prefixe: str | None = typer.Option(
        None,
        "--prefixe",
        help="Préfixe des cotes d'items (défaut : la cote du nouveau fonds s'il "
        "reçoit plusieurs collections, sinon celle de la collection qui reçoit) ; "
        "cote = préfixe-identifiant du DOI.",
    ),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Rapatrier réellement (sinon : aperçu)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Rapatrier une ou plusieurs collections Nakala dans un fonds (dry-run par
    défaut). Chacune est reçue par une collection du fonds ; une donnée →
    un Item, de cote « préfixe-identifiant ».
    """
    dois = [normaliser_identifiant_nakala(d) for d in dois]
    doi = ", ".join(dois)
    config = _charger_config_ou_sortie(config_path)
    with _client_nakala_ou_sortie(config) as client:
        with _ouvrir_session_existante(db_path) as session:
            try:
                rapport = rapatrier_collections(
                    session,
                    client,
                    dois,
                    fonds_cote=fonds,
                    collection_cote=collection,
                    prefixe=prefixe,
                    nouveau_fonds_cote=nouveau_fonds,
                    nouveau_fonds_titre=titre_fonds,
                    cree_par=config.utilisateur,
                    dry_run=not no_dry_run,
                )
            except RapatriementInvalide as e:
                for message in e.erreurs.values():
                    typer.echo(f"Erreur : {message}", err=True)
                raise typer.Exit(1) from None
            except FondsIntrouvable:
                typer.echo(f"Erreur : fonds {fonds!r} introuvable.", err=True)
                raise typer.Exit(1) from None
            except NakalaIntrouvable:
                typer.echo(
                    f"Erreur : collection {doi!r} introuvable sur Nakala.", err=True
                )
                raise typer.Exit(1) from None
            except NakalaAuthRefusee:
                typer.echo(
                    f"Erreur : accès refusé à {doi!r} — clé API manquante/invalide.",
                    err=True,
                )
                raise typer.Exit(1) from None
            except NakalaInjoignable as e:
                typer.echo(f"Erreur : Nakala injoignable ({e}).", err=True)
                raise typer.Exit(1) from None
            except ErreurNakala as e:
                typer.echo(f"Erreur Nakala : {e}", err=True)
                raise typer.Exit(1) from None

    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "doi_collection": rapport.doi_collection,
                    "fonds_cote": rapport.fonds_cote,
                    "fonds_cree": rapport.fonds_cree,
                    "nouveau_fonds": rapport.nouveau_fonds,
                    "dry_run": rapport.dry_run,
                    "cibles": [
                        {
                            "doi": c.doi,
                            "titre_nakala": c.titre_nakala,
                            "collection_cote": c.collection_cote,
                            "action": c.action,
                            "prefixe": c.prefixe,
                            "modifiable": c.modifiable,
                        }
                        for c in rapport.cibles
                    ],
                    "crees": list(rapport.crees),
                    "deja_existants": list(rapport.deja_existants),
                    "lecture_seule": list(rapport.lecture_seule),
                    "fichiers_crees": rapport.fichiers_crees,
                    "erreurs": [
                        {"doi": doi_err, "detail": detail}
                        for doi_err, detail in rapport.erreurs
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    mode = "RÉEL" if no_dry_run else "DRY-RUN"
    cible = f"fonds {rapport.fonds_cote!r}" + (
        " (créé)"
        if rapport.fonds_cree
        else " (à créer)"
        if rapport.nouveau_fonds
        else ""
    )
    suffixe_fichiers = (
        f", {rapport.fichiers_crees} fichier(s)" if rapport.fichiers_crees else ""
    )
    typer.echo(
        f"[{mode}] Collection {doi} → {cible} : "
        f"{len(rapport.crees)} créé(s){suffixe_fichiers}, "
        f"{len(rapport.deja_existants)} déjà présent(s), {len(rapport.erreurs)} erreur(s)."
    )
    for c in rapport.cibles:
        typer.echo(
            f"  {c.doi} « {c.titre_nakala} » → collection {c.collection_cote} "
            f"({c.action}), cotes {c.prefixe}-…"
            + (
                " — à un autre déposant, rien n'y sera écrit"
                if c.modifiable is False
                else ""
            )
        )
    afficher_lecture_seule(rapport.lecture_seule, "seule leur couche ColleC s'éditera")
    for doi_err, detail in rapport.erreurs:
        typer.echo(f"  ✗ {doi_err} : {detail}", err=True)
    if not no_dry_run:
        typer.echo("Relancer avec --no-dry-run pour rapatrier réellement.")


@nakala_app.command("chercher-collections")
def cmd_nakala_chercher_collections(
    texte: str = typer.Argument(..., help="Mot du titre des collections cherchées."),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Chercher des collections publiques par un mot de leur titre (ORG-1),
    pour les rapatrier ensemble avec `rapatrier-collection`. Lecture seule."""
    from archives_tool.api.services.nakala_recherche import chercher_collections

    config = _charger_config_ou_sortie(config_path)
    with _client_nakala_ou_sortie(config) as client:
        with _ouvrir_session_existante(db_path) as session:
            try:
                resultat = chercher_collections(session, client, texte)
            except ErreurNakala as e:
                typer.echo(f"Erreur Nakala : {e}", err=True)
                raise typer.Exit(1) from None
    if format_sortie is _FormatRapport.JSON:
        import json

        typer.echo(
            json.dumps(
                {
                    "texte": resultat.texte,
                    "total": resultat.total,
                    "titre_commun": resultat.titre_commun,
                    "collections": [
                        {
                            "doi": c.doi,
                            "titre": c.titre,
                            "nb_donnees": c.nb_donnees,
                            "statut": c.statut,
                            "deja_rapatriee": c.deja_rapatriee,
                        }
                        for c in resultat.collections
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    typer.echo(f"{len(resultat.collections)} collection(s) pour « {resultat.texte} » :")
    for c in resultat.collections:
        deja = f" (déjà dans {c.deja_rapatriee})" if c.deja_rapatriee else ""
        typer.echo(f"  {c.doi}  {c.nb_donnees:>5} donnée(s)  {c.titre}{deja}")
    if resultat.tronque:
        typer.echo(
            f"Nakala en annonce {resultat.total} ; seules les "
            f"{len(resultat.collections)} premières sont listées : affiner."
        )


#: Plafond d'items détaillés listés dans l'aperçu de rafraichir-collection.
_MAX_DETAIL_RAFRAICHIR = 50


@nakala_app.command("rafraichir-collection")
def cmd_nakala_rafraichir_collection(
    doi: str = typer.Argument(..., help="DOI/identifiant de la collection Nakala."),
    no_dry_run: bool = typer.Option(
        False, "--no-dry-run", help="Appliquer les overwrites (sinon : diff seul)."
    ),
    format_sortie: _FormatRapport = typer.Option(
        _FormatRapport.TEXT,
        "--format",
        help="Format de sortie (text Rich par défaut, json pour scripts).",
    ),
    config_path: Path = _CONFIG_OPTION_NAKALA,
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Re-tirer une collection Nakala et comparer/réappliquer sur les items liés.

    Diff par défaut (dry-run) ; `--no-dry-run` applique les overwrites. Les
    données de la collection sans item ColleC sont signalées (à rapatrier).
    Les fichiers ne sont pas re-synchronisés (champs documentaires seulement).
    """
    doi = normaliser_identifiant_nakala(doi)
    config = _charger_config_ou_sortie(config_path)
    with _client_nakala_ou_sortie(config) as client:
        with _ouvrir_session_existante(db_path) as session:
            try:
                rapport = rafraichir_collection(
                    session,
                    client,
                    doi,
                    modifie_par=config.utilisateur,
                    dry_run=not no_dry_run,
                )
            except NakalaIntrouvable:
                typer.echo(
                    f"Erreur : collection {doi!r} introuvable sur Nakala.", err=True
                )
                raise typer.Exit(1) from None
            except NakalaAuthRefusee:
                typer.echo(
                    f"Erreur : accès refusé à {doi!r} — clé API manquante/invalide.",
                    err=True,
                )
                raise typer.Exit(1) from None
            except NakalaInjoignable as e:
                typer.echo(f"Erreur : Nakala injoignable ({e}).", err=True)
                raise typer.Exit(1) from None
            except ErreurNakala as e:
                typer.echo(f"Erreur Nakala : {e}", err=True)
                raise typer.Exit(1) from None

    if format_sortie is _FormatRapport.JSON:
        import json

        modifies = rapport.modifies
        typer.echo(
            json.dumps(
                {
                    "doi_collection": rapport.doi_collection,
                    "dry_run": rapport.dry_run,
                    "modifies": [
                        {
                            "item_cote": r.item_cote,
                            "item_id": r.item_id,
                            "applique": r.applique,
                            "metadonnees_modifiees": r.metadonnees_modifiees,
                            "diffs": [
                                {"champ": d.champ, "avant": d.avant, "apres": d.apres}
                                for d in r.diffs
                            ],
                        }
                        for r in modifies
                    ],
                    "inchanges": [r.item_cote for r in rapport.inchanges],
                    "non_lies": list(rapport.non_lies),
                    "erreurs": [
                        {"doi": doi_err, "detail": detail}
                        for doi_err, detail in rapport.erreurs
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    mode = "RÉEL" if no_dry_run else "DRY-RUN"
    modifies = rapport.modifies
    verbe = "modifié(s)" if no_dry_run else "à modifier"
    typer.echo(
        f"[{mode}] Collection {doi} : {len(modifies)} {verbe}, "
        f"{len(rapport.inchanges)} inchangé(s), {len(rapport.non_lies)} non lié(s), "
        f"{len(rapport.erreurs)} erreur(s)."
    )
    for r in modifies[:_MAX_DETAIL_RAFRAICHIR]:
        champs = ", ".join(d.champ for d in r.diffs) or "—"
        meta = " + métadonnées" if r.metadonnees_modifiees else ""
        typer.echo(f"  • {r.item_cote} : {champs}{meta}")
    if len(modifies) > _MAX_DETAIL_RAFRAICHIR:
        typer.echo(f"  … et {len(modifies) - _MAX_DETAIL_RAFRAICHIR} autre(s).")
    for doi_err, detail in rapport.erreurs:
        typer.echo(f"  ✗ {doi_err} : {detail}", err=True)
    if not no_dry_run and modifies:
        typer.echo("Relancer avec --no-dry-run pour appliquer les overwrites.")
