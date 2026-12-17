"""Sous-groupe `index` : index de personnes (TRA-1, lot Index)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import typer

from archives_tool.api.services.collections import (
    CollectionIntrouvable,
    lire_collection_par_cote,
)
from archives_tool.api.services.fonds import FondsIntrouvable, lire_fonds_par_cote
from archives_tool.api.services.index_import import (
    LIBELLES_VERDICT,
    PlanIndex,
    ProfilIndexInvalide,
    Source,
    Verdict,
    appliquer,
    charger_profil_index,
    images_par_nom,
    planifier,
    sources_des_items,
)
from archives_tool.api.services.index_personnes import (
    OperationIndexInterdite,
    annuler_lot,
    lot_par_id,
)
from archives_tool.api.services.index_texte import (
    DEJA,
    INCONNU,
    NOUVELLE,
    PlanTexte,
    ProfilTexte,
    ProfilTexteInvalide,
    appliquer_texte,
    charger_profil_texte,
    planifier_texte,
)
from archives_tool.api.services.index_pieces import lignes_export, lister_lots
from archives_tool.api.services.items import ItemIntrouvable
from archives_tool.api.services.texte_extraction import items_a_traiter
from archives_tool.cli._app import app
from archives_tool.cli._commun import (
    _DB_PATH_OPTION,
    _charger_config_ou_sortie,
    _ouvrir_session_existante,
)
from archives_tool.cli.texte import acces_binaires
from archives_tool.exporters.index_personnes import ecrire_index

index = typer.Typer(
    help="Index de personnes : import d'un index, suggestions depuis le texte, lots, export.",
    no_args_is_help=True,
)
app.add_typer(index, name="index")

#: Lignes non comprises montrées en détail (le reste est compté).
_DETAIL_MAX = 15


@index.command("importer")
def cmd_index_importer(
    profil_path: Path = typer.Option(
        ..., "--profil", "-p", help="Profil YAML de l'index."
    ),
    fonds: str | None = typer.Option(None, "--fonds", "-f", help="Cote du fonds."),
    collection: str | None = typer.Option(
        None, "--collection", "-c", help="Collection (sous-collections comprises)."
    ),
    item: str | None = typer.Option(None, "--item", "-i", help="Cote de l'item."),
    fichier: Path | None = typer.Option(
        None,
        "--fichier",
        help="Un fichier à lire à la place des annexes des items (index de tout un "
        "fonds, tableau de personnes).",
    ),
    dry_run: bool = typer.Option(
        True, "--dry-run/--no-dry-run", help="Simulation par défaut : rien n'est écrit."
    ),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Importer un index (tableau, ours ou tableau de personnes) selon un profil.

    Sans --fichier, lit dans chaque item du périmètre ses annexes qui
    répondent au profil (téléchargées de Nakala en temporaire si besoin).
    Rapprochement exact des noms, sinon toléré (sans espaces, sans ordre des
    mots) ; un rôle absent de la table du profil est montré, pas inventé. L'écriture forme un lot, annulable par `index
    annuler`. Rien n'est envoyé vers Nakala.
    """
    config = _charger_config_ou_sortie(config_path)
    try:
        profil = charger_profil_index(profil_path)
    except ProfilIndexInvalide as e:
        typer.echo(f"Erreur : {e}", err=True)
        raise typer.Exit(2) from None
    with _ouvrir_session_existante(db_path) as session:
        items = []
        if fonds or collection or item:
            try:
                items = items_a_traiter(
                    session,
                    fonds_cote=fonds,
                    collection_cote=collection,
                    item_cote=item,
                )
            except ValueError as e:
                typer.echo(f"Erreur : {e}", err=True)
                raise typer.Exit(2) from None
            except (FondsIntrouvable, CollectionIntrouvable, ItemIntrouvable) as e:
                typer.echo(f"Erreur : {e}", err=True)
                raise typer.Exit(1) from None
        if fichier is not None:
            if not fichier.is_file():
                typer.echo(f"Erreur : fichier introuvable : {fichier}", err=True)
                raise typer.Exit(1)
            if profil.forme == "tableau" and not items:
                typer.echo(
                    "Erreur : un tableau demande --fonds (où chercher les images).",
                    err=True,
                )
                raise typer.Exit(2)
            if profil.forme == "ours":
                typer.echo(
                    "Erreur : un ours se lit dans les annexes des items.", err=True
                )
                raise typer.Exit(2)
            sources = [Source(nom=fichier.name, chemin=fichier)]
            images = images_par_nom(items) if profil.forme == "tableau" else None
        elif not items:
            typer.echo("Erreur : donner --fonds (ou --fichier).", err=True)
            raise typer.Exit(2)
        else:
            sources, sans = sources_des_items(items, profil)
            images = None
            if sans:
                typer.echo(f"{len(sans)} item(s) sans annexe pour ce profil.")
        plan = planifier(
            session,
            profil,
            sources,
            acces_binaires(config, db_path),
            images_du_perimetre=images,
        )
        _afficher_plan(plan, dry_run)
        if dry_run:
            if plan.a_ecrire:
                typer.echo("Simulation : relancer avec --no-dry-run pour écrire.")
            return
        bilan = appliquer(
            session,
            plan,
            source=f"{profil_path.name} : {len(sources)} fichier(s)",
            utilisateur=config.utilisateur,
        )
        session.commit()
        if bilan.lot is None:
            typer.echo("Rien à écrire.")
            return
        typer.echo(
            f"Écrit : {bilan.pieces} pièce(s), {bilan.participations} participation(s), "
            f"{bilan.personnes} personne(s), {bilan.variantes} variante(s)."
        )
        typer.echo(
            f"Lot {bilan.lot.id} ; pour l'annuler : archives-tool index annuler {bilan.lot.id}"
        )


def _afficher_plan(plan: PlanIndex, dry_run: bool) -> None:
    typer.echo(f"{len(plan.sources)} fichier(s) lu(s).")
    comptes = ", ".join(
        f"{plan.nombre(v)} {LIBELLES_VERDICT[v]}" for v in Verdict if plan.nombre(v)
    )
    unite = "personne(s)" if plan.profil.forme == "personnes" else "ligne(s)"
    typer.echo(f"{unite.capitalize()} : {comptes or 'aucune'}.")
    if plan.profil.forme != "personnes":
        typer.echo(
            f"Noms : {plan.rapprochees} rapproché(s), {len(plan.nouvelles)} personne(s) nouvelle(s)."
        )
    if plan.tolerees:
        typer.echo(
            f"Dont {plan.tolerees} rapproché(s) par tolérance (sans espaces ou sans "
            "ordre des mots) : la forme lue deviendra une variante."
        )
    else:
        nouvelles_variantes = sum(
            len(lp.variantes_nouvelles) for lp in plan.personnes if lp.existante
        )
        typer.echo(
            f"Personnes nouvelles : {len(plan.nouvelles)} ; variantes ajoutées à des "
            f"personnes existantes : {nouvelles_variantes}."
        )
    for intitule, n in plan.roles_inconnus.most_common():
        typer.echo(
            f"  rôle inconnu (absent de la table du profil) : « {intitule} » × {n}"
        )
    raisons = Counter()
    for lg in plan.lignes + plan.personnes:  # type: ignore[operator]
        if lg.verdict == Verdict.NON_COMPRISE and lg.raison:
            raisons[f"{lg.source} l. {lg.numero} : {lg.raison}"] += 1
    for texte in list(raisons)[:_DETAIL_MAX]:
        typer.echo(f"  non comprise : {texte}")
    if len(raisons) > _DETAIL_MAX:
        typer.echo(f"  … et {len(raisons) - _DETAIL_MAX} autre(s).")
    for cle, trouvees in list(plan.suggestions.items())[:_DETAIL_MAX]:
        noms = ", ".join(s.personne.forme_retenue for s in trouvees)
        typer.echo(f"  « {plan.nouvelles[cle]} » nouvelle ; peut-être : {noms}")
    for e in plan.erreurs:
        typer.echo(f"  erreur : {e}")


@index.command("suggerer")
def cmd_index_suggerer(
    fonds: str | None = typer.Option(None, "--fonds", "-f", help="Cote du fonds."),
    collection: str | None = typer.Option(
        None, "--collection", "-c", help="Collection (sous-collections comprises)."
    ),
    item: str | None = typer.Option(None, "--item", "-i", help="Cote de l'item."),
    profil_path: Path | None = typer.Option(
        None,
        "--profil",
        "-p",
        help="Profil YAML (forme: texte) ; défaut : les intitulés courants.",
    ),
    dry_run: bool = typer.Option(
        True, "--dry-run/--no-dry-run", help="Simulation par défaut : rien n'est écrit."
    ),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Suggérer des participations depuis le texte des pages (lignes de crédit).

    Lit le texte déjà extrait (`texte extraire`) : « Textos: X », « Dibujos:
    Y »… et les signatures « por X » de noms connus. Rapprochement exact,
    sinon toléré (sans espaces, sans ordre des mots). Les noms inconnus sont
    listés, jamais créés : les créer ou les rattacher depuis la page
    « Suggestions depuis le texte ». L'écriture forme un lot annulable.
    """
    config = _charger_config_ou_sortie(config_path)
    try:
        profil = charger_profil_texte(profil_path) if profil_path else ProfilTexte()
    except ProfilTexteInvalide as e:
        typer.echo(f"Erreur : {e}", err=True)
        raise typer.Exit(2) from None
    if not (fonds or collection or item):
        typer.echo("Erreur : donner --fonds, --collection ou --item.", err=True)
        raise typer.Exit(2)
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
        plan = planifier_texte(session, profil, items)
        _afficher_plan_texte(plan)
        if dry_run:
            if plan.a_ecrire:
                typer.echo("Simulation : relancer avec --no-dry-run pour écrire.")
            return
        perimetre = item or collection or fonds
        bilan = appliquer_texte(
            session,
            plan,
            source=f"Texte des pages : {perimetre}",
            utilisateur=config.utilisateur,
        )
        session.commit()
        if bilan.lot is None:
            typer.echo("Rien à écrire.")
            return
        typer.echo(
            f"Écrit : {bilan.pieces} pièce(s), {bilan.participations} participation(s), "
            f"{bilan.variantes} variante(s)."
        )
        typer.echo(
            f"Lot {bilan.lot.id} ; pour l'annuler : archives-tool index annuler {bilan.lot.id}"
        )


def _afficher_plan_texte(plan: PlanTexte) -> None:
    typer.echo(
        f"{len(plan.items)} item(s), {plan.pages_lues} page(s) de texte, "
        f"{len(plan.lignes)} ligne(s) de crédit."
    )
    if plan.items_sans_texte:
        typer.echo(
            f"{plan.items_sans_texte} item(s) sans texte de page (lancer `texte extraire`)."
        )
    typer.echo(
        f"Participations : {plan.nombre(NOUVELLE)} à écrire, {plan.nombre(DEJA)} déjà "
        f"dans l'index, {plan.nombre(INCONNU)} nom(s) inconnu(s) ; "
        f"{plan.tolerees} rapprochée(s) par tolérance (forme lue ajoutée en variante)."
    )
    inconnus = sorted(plan.inconnus.values(), key=lambda n: -n.occurrences)
    for nom in inconnus[:_DETAIL_MAX]:
        peut_etre = ", ".join(s.personne.forme_retenue for s in nom.suggestions)
        typer.echo(
            f"  inconnu : « {nom.forme} » × {nom.occurrences}"
            + (f" ; peut-être : {peut_etre}" if peut_etre else "")
        )
    if len(inconnus) > _DETAIL_MAX:
        typer.echo(f"  … et {len(inconnus) - _DETAIL_MAX} autre(s).")


@index.command("lots")
def cmd_index_lots(db_path: Path = _DB_PATH_OPTION) -> None:
    """Lister les lots de l'index (imports, fusions, suppressions), du plus récent."""
    with _ouvrir_session_existante(db_path) as session:
        lots = lister_lots(session)
        if not lots:
            typer.echo("Aucun lot.")
        for lot in lots:
            etat = (
                f"annulé le {lot.annule_le:%Y-%m-%d %H:%M}" if lot.annule else "actif"
            )
            comptes = ", ".join(f"{n} {k}" for k, n in (lot.bilan or {}).items() if n)
            typer.echo(
                f"{lot.id}  {lot.cree_le:%Y-%m-%d %H:%M}  {lot.forme:<9}  {etat}  "
                f"{lot.source}{' — ' + comptes if comptes else ''}"
            )


@index.command("annuler")
def cmd_index_annuler(
    lot_id: str = typer.Argument(
        ..., help="Identifiant du lot (archives-tool index lots)."
    ),
    dry_run: bool = typer.Option(
        True,
        "--dry-run/--no-dry-run",
        help="Simulation par défaut : rien n'est retiré.",
    ),
    db_path: Path = _DB_PATH_OPTION,
    config_path: Path = typer.Option(Path("config_local.yaml"), "--config"),
) -> None:
    """Annuler un lot (import, fusion ou suppression), simulation par défaut.

    Un import retire ce qu'il a créé ; une fusion rend la personne absorbée ;
    une suppression rend la personne supprimée.
    """
    config = _charger_config_ou_sortie(config_path)
    with _ouvrir_session_existante(db_path) as session:
        try:
            lot = lot_par_id(session, lot_id)
            bilan = annuler_lot(session, lot, utilisateur=config.utilisateur)
        except LookupError as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        except OperationIndexInterdite as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(2) from None
        comptes = ", ".join(f"{n} {k}" for k, n in bilan.retires.items())
        verbe = "Retirerait" if dry_run else "Retiré"
        typer.echo(f"{verbe} : {comptes}.")
        for nom in bilan.gardees:
            typer.echo(f"  gardée (participations venues d'ailleurs) : {nom}")
        if dry_run:
            session.rollback()
            typer.echo("Simulation : relancer avec --no-dry-run pour annuler.")
        else:
            session.commit()


def _exporter_w3c(session, sortie: Path, fonds_obj, col) -> None:  # noqa: ANN001
    """Les participations sur une zone, en AnnotationCollection W3C."""
    import json

    from archives_tool.api.services.index_zones import collection_identifying

    nom = "index-personnes" + "".join(
        f"-{o.cote}" for o in (fonds_obj, col) if o is not None
    )
    contenu = collection_identifying(
        session,
        nom=nom,
        fonds_id=fonds_obj.id if fonds_obj else None,
        collection_id=col.id if col else None,
    )
    sortie.write_text(
        json.dumps(contenu, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    typer.echo(f"{contenu['total']} annotation(s) W3C écrite(s) dans {sortie}.")


@index.command("exporter")
def cmd_index_exporter(
    sortie: Path = typer.Option(
        ...,
        "--sortie",
        "-o",
        help="Fichier .csv ou .xlsx ; .json : les zones en annotations W3C.",
    ),
    fonds: str | None = typer.Option(None, "--fonds", "-f", help="Cote du fonds."),
    collection: str | None = typer.Option(
        None, "--collection", "-c", help="Collection (sous-collections comprises)."
    ),
    db_path: Path = _DB_PATH_OPTION,
) -> None:
    """Exporter l'index : en tableur, une ligne par participation et par
    emplacement ; en `.json`, une annotation W3C `identifying` par
    participation sur une zone."""
    with _ouvrir_session_existante(db_path) as session:
        try:
            fonds_obj = lire_fonds_par_cote(session, fonds) if fonds else None
            col = (
                lire_collection_par_cote(
                    session, collection, fonds_id=fonds_obj.id if fonds_obj else None
                )
                if collection
                else None
            )
        except (FondsIntrouvable, CollectionIntrouvable) as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(1) from None
        if sortie.suffix.lower() == ".json":
            _exporter_w3c(session, sortie, fonds_obj, col)
            return
        lignes = lignes_export(
            session,
            fonds_id=fonds_obj.id if fonds_obj else None,
            collection_id=col.id if col else None,
        )
        try:
            ecrire_index(lignes, sortie)
        except ValueError as e:
            typer.echo(f"Erreur : {e}", err=True)
            raise typer.Exit(2) from None
        typer.echo(f"{len(lignes)} ligne(s) écrite(s) dans {sortie}.")
