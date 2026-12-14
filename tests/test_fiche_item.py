"""Tests de la fiche item (V0.9.5) — notice complète sans visionneuse."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from archives_tool.api.services.pages.fiche_item import (
    _META_FICHIER_TECHNIQUES,
    _meta_documentaires,
    _resumer_technique_fichiers,
    composer_fiche_item,
)
from archives_tool.api.services.fonds import lire_fonds_par_cote
from archives_tool.demo import peupler_base
from archives_tool.db import creer_engine, creer_session_factory
from archives_tool.models import Fichier, Item


@pytest.fixture
def base_demo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db = tmp_path / "demo.db"
    peupler_base(db)
    monkeypatch.setenv("ARCHIVES_DB", str(db))
    return db


# ---------------------------------------------------------------------------
# Helpers : _meta_documentaires
# ---------------------------------------------------------------------------


def test_meta_documentaires_exclut_techniques() -> None:
    """Les URLs Nakala, hash, extension, chiffre interne sont retirées."""
    meta = {
        "auteur_page": "Topor",  # documentaire
        "data_url": "https://api.nakala.fr/data/X",  # technique
        "embed_url": "https://api.nakala.fr/embed/X",  # technique
        "thumb": "https://api.nakala.fr/iiif/X/thumb",  # technique
        "ext": "jpg",  # technique
        "chiffre": "12",  # technique
        "hash": "abc123",  # technique
        "iiif_url_nakala": "https://api.nakala.fr/iiif/X/info.json",  # technique
        "description": "Dessin satirique",  # documentaire
    }
    docs = _meta_documentaires(meta)
    assert docs == {"auteur_page": "Topor", "description": "Dessin satirique"}


def test_meta_documentaires_none_renvoie_dict_vide() -> None:
    assert _meta_documentaires(None) == {}
    assert _meta_documentaires({}) == {}


def test_meta_documentaires_valeurs_vides_ignorees() -> None:
    """Valeurs None / chaîne vide ne sont pas comptées (cf.
    `_valeur_metadonnee_str` qui retourne None)."""
    meta = {"dessinateur": "Perich", "vide": "", "nul": None}
    assert _meta_documentaires(meta) == {"dessinateur": "Perich"}


def test_meta_documentaires_exclut_empreintes_nakala() -> None:
    """sha1/puid/mime_type/embargoed (empreintes Nakala) sont retirés des
    métadonnées documentaires — ils ont leur propre traitement (résumé
    format + badge embargo + bloc replié), pas l'agrégat documentaire."""
    meta = {
        "sha1": "deadbeef",
        "puid": "fmt/43",
        "mime_type": "image/jpeg",
        "embargoed": "2025-05-15T00:00:00+02:00",
        "auteur_page": "Topor",  # seul documentaire
    }
    assert _meta_documentaires(meta) == {"auteur_page": "Topor"}


# ---------------------------------------------------------------------------
# Helpers : _resumer_technique_fichiers (résumé format + embargo + empreintes)
# ---------------------------------------------------------------------------


def _fich_tech(ordre: int, mime: str, embargo: str | None) -> Fichier:
    return Fichier(
        ordre=ordre,
        nom_fichier=f"scan_{ordre}.bin",
        metadonnees={
            "mime_type": mime,
            "sha1": f"sha{ordre}",
            "puid": "fmt/43",
            "embargoed": embargo,
        },
    )


def test_resumer_technique_fichiers_formats_et_embargo_actif() -> None:
    fichiers = [
        _fich_tech(1, "image/jpeg", "2999-01-01T00:00:00+02:00"),
        _fich_tech(2, "image/jpeg", "2999-01-01T00:00:00+02:00"),
        _fich_tech(3, "application/pdf", "2999-01-01T00:00:00+02:00"),
    ]
    rt = _resumer_technique_fichiers(fichiers, today=date(2026, 1, 1))
    assert rt.nb_total == 3
    # Tri par fréquence décroissante + pluriel sur « image ».
    assert rt.formats_texte == "2 images · 1 PDF"
    # Embargo dans le futur → actif (badge ambre).
    assert rt.embargo_actif is True
    assert rt.embargo_texte is not None
    assert "Sous embargo" in rt.embargo_texte and "01/01/2999" in rt.embargo_texte
    # Empreintes présentes → le bloc replié a du contenu.
    assert rt.a_technique is True
    assert rt.lignes[0].sha1 == "sha1" and rt.lignes[0].puid == "fmt/43"


def test_resumer_technique_fichiers_embargo_echu() -> None:
    rt = _resumer_technique_fichiers(
        [_fich_tech(1, "image/jpeg", "2020-05-15T00:00:00+02:00")],
        today=date(2026, 1, 1),
    )
    assert rt.embargo_actif is False
    assert rt.embargo_texte == "Embargo échu (15/05/2020)"


def test_resumer_technique_fichiers_sans_meta_repli_extension() -> None:
    """Sans mime type (corpus local/non-Nakala), le format est déduit de
    l'extension — pas de « inconnu » bruité pour des images normales."""
    rt = _resumer_technique_fichiers(
        [
            Fichier(ordre=1, nom_fichier="scan.jpg", metadonnees=None),
            Fichier(ordre=2, nom_fichier="scan.png", metadonnees=None),
            Fichier(ordre=3, nom_fichier="notes.bin", metadonnees=None),
        ],
        today=date(2026, 1, 1),
    )
    assert rt.embargo_texte is None
    assert rt.a_technique is False  # ni sha1 ni puid
    # jpg + png → 2 images (repli extension) ; .bin inconnu → libellé brut.
    assert rt.formats_texte == "2 images · 1 bin"


# ---------------------------------------------------------------------------
# composer_fiche_item — bout en bout sur demo
# ---------------------------------------------------------------------------


def test_composer_fiche_item_structure(base_demo: Path) -> None:
    """Structure FicheItem complète, sections cohérentes, navigation
    cote précédente / suivante."""
    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        fonds = lire_fonds_par_cote(s, "HK")
        fiche = composer_fiche_item(s, "HK-001", fonds)
        # Sections de base.
        assert fiche.item.cote == "HK-001"
        assert fiche.fonds.cote == "HK"
        assert fiche.nb_fichiers == len(fiche.fichiers)
        assert fiche.nb_fichiers == len(fiche.lignes_fichier)
        # Cartouche identique au composer page item.
        assert "Identification" in fiche.metadonnees_par_section
        assert "Champs personnalisés" in fiche.metadonnees_par_section
        # Au moins 1 collection (la miroir).
        assert any(c.est_miroir for c in fiche.collections)
        # Pas d'agrégat (demo HK n'a pas de Fichier.metadonnees riches).
        assert fiche.agregats_fichier == ()
    engine.dispose()


def test_composer_fiche_item_agregats_si_meta_fichiers(base_demo: Path) -> None:
    """Quand des Fichier.metadonnees ont des valeurs documentaires,
    l'agrégat les liste avec leurs comptes triés desc."""
    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        item = s.scalar(select(Item).where(Item.cote == "HK-001"))
        fichiers = list(
            s.scalars(select(Fichier).where(Fichier.item_id == item.id).limit(5)).all()
        )
        # Injecte des méta documentaires sur 5 fichiers : 3 « Topor »,
        # 2 « Reiser ».
        for i, f in enumerate(fichiers):
            f.metadonnees = {
                "dessinateur": "Topor" if i < 3 else "Reiser",
                "data_url": "https://api.nakala.fr/data/X",  # tech, ignoré
            }
            flag_modified(f, "metadonnees")
        s.commit()

        fonds = lire_fonds_par_cote(s, "HK")
        fiche = composer_fiche_item(s, "HK-001", fonds)
        assert len(fiche.agregats_fichier) == 1
        ag = fiche.agregats_fichier[0]
        assert ag.cle == "dessinateur"
        # Tri : Topor (3) en premier, Reiser (2) ensuite.
        assert ag.valeurs[0] == ("Topor", 3)
        assert ag.valeurs[1] == ("Reiser", 2)
        # data_url NON dans les agrégats (filtré par _META_FICHIER_TECHNIQUES).
        assert all(a.cle != "data_url" for a in fiche.agregats_fichier)
    engine.dispose()


def test_fiche_item_empreintes_nakala_hors_agregats_dans_resume(
    base_demo: Path,
) -> None:
    """Un item à fichiers Nakala (sha1/puid/mime/embargo seuls) n'a PAS
    d'agrégat documentaire bruité : ces clés vont dans le résumé technique
    (format + embargo + empreintes repliées)."""
    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        item = s.scalar(select(Item).where(Item.cote == "HK-001"))
        fichiers = list(
            s.scalars(select(Fichier).where(Fichier.item_id == item.id).limit(3)).all()
        )
        for f in fichiers:
            f.metadonnees = {
                "sha1": "deadbeef",
                "puid": "fmt/43",
                "mime_type": "image/jpeg",
                "embargoed": "2999-01-01T00:00:00+02:00",
            }
            flag_modified(f, "metadonnees")
        s.commit()

        fonds = lire_fonds_par_cote(s, "HK")
        fiche = composer_fiche_item(s, "HK-001", fonds)
        # Aucune des 4 clés Nakala ne pollue les agrégats documentaires.
        assert fiche.agregats_fichier == ()
        rt = fiche.resume_technique_fichiers
        assert "image" in rt.formats_texte
        assert rt.a_technique is True
        assert any(ligne.sha1 == "deadbeef" for ligne in rt.lignes)
    engine.dispose()


def test_composer_fiche_item_lignes_avec_badge_meta(base_demo: Path) -> None:
    """Les FichierFicheLigne portent `a_meta_documentaires=True`
    quand le fichier a des méta non-techniques — sert au badge ✎ de
    la grille de vignettes."""
    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        item = s.scalar(select(Item).where(Item.cote == "HK-001"))
        fichiers = list(
            s.scalars(
                select(Fichier)
                .where(Fichier.item_id == item.id)
                .order_by(Fichier.ordre)
                .limit(3)
            ).all()
        )
        # F1 = juste data_url (technique) → pas de badge
        fichiers[0].metadonnees = {"data_url": "https://x"}
        flag_modified(fichiers[0], "metadonnees")
        # F2 = dessinateur (documentaire) → badge
        fichiers[1].metadonnees = {"dessinateur": "Topor"}
        flag_modified(fichiers[1], "metadonnees")
        # F3 = mix → badge (1 documentaire suffit)
        fichiers[2].metadonnees = {"data_url": "https://y", "titre_page": "Une page"}
        flag_modified(fichiers[2], "metadonnees")
        s.commit()

        fonds = lire_fonds_par_cote(s, "HK")
        fiche = composer_fiche_item(s, "HK-001", fonds)
        par_id = {lg.id: lg for lg in fiche.lignes_fichier}
        assert par_id[fichiers[0].id].a_meta_documentaires is False
        assert par_id[fichiers[1].id].a_meta_documentaires is True
        assert par_id[fichiers[2].id].a_meta_documentaires is True
        # meta_extraits ne contient pas les techniques
        assert "data_url" not in par_id[fichiers[2].id].meta_extraits
        assert par_id[fichiers[2].id].meta_extraits.get("titre_page") == "Une page"
    engine.dispose()


def test_composer_fiche_item_position_independante_de_ordre(base_demo: Path) -> None:
    """Garde-fou : `position` est 1-indexée dans la liste triée des
    fichiers, différente de `ordre` quand il y a des sauts. Sinon le
    lien « ouvrir cette page dans la visionneuse » irait sur le mauvais
    fichier sur les items à scans manquants."""
    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        item = s.scalar(select(Item).where(Item.cote == "HK-001"))
        fichiers = list(
            s.scalars(
                select(Fichier)
                .where(Fichier.item_id == item.id)
                .order_by(Fichier.ordre)
            ).all()
        )
        if len(fichiers) < 3:
            pytest.skip("Item de demo avec trop peu de fichiers pour ce test.")
        # Crée un saut : on supprime le fichier d'ordre 2 (s'il existe).
        # Position resultante : ancien ordre=1 -> position 1, ordre=3 -> position 2.
        f2 = next((f for f in fichiers if f.ordre == 2), None)
        f3 = next((f for f in fichiers if f.ordre == 3), None)
        if f2 is None or f3 is None:
            pytest.skip("Pas d'ordre 2/3 dans le fixture pour reproduire le saut.")
        s.delete(f2)
        s.commit()

        fonds = lire_fonds_par_cote(s, "HK")
        fiche = composer_fiche_item(s, "HK-001", fonds)
        # Trouve la ligne pour f3 : son ordre est toujours 3, mais sa
        # position dans la liste post-suppression est 2.
        ligne_f3 = next(lg for lg in fiche.lignes_fichier if lg.id == f3.id)
        assert ligne_f3.ordre == 3
        assert ligne_f3.position == 2
    engine.dispose()


def test_composer_fiche_item_introuvable_leve(base_demo: Path) -> None:
    """Cote inexistante → ItemIntrouvable (cohérent avec composer_page_item)."""
    from archives_tool.api.services.items import ItemIntrouvable

    engine = creer_engine(base_demo)
    factory = creer_session_factory(engine)
    with factory() as s:
        fonds = lire_fonds_par_cote(s, "HK")
        with pytest.raises(ItemIntrouvable):
            composer_fiche_item(s, "INEXISTANT", fonds)
    engine.dispose()


def test_meta_fichier_techniques_couvre_urls_nakala() -> None:
    """Garde-fou : les patterns d'URL Nakala typiques doivent être dans
    la liste noire — sinon les agrégats sont pollués par fingerprints."""
    pour_etre_couverts = {"data_url", "embed_url", "preview_url", "thumb"}
    assert pour_etre_couverts.issubset(_META_FICHIER_TECHNIQUES)


# ---------------------------------------------------------------------------
# Tampon de modération Nakala (lecture seule, lu du cache)
# ---------------------------------------------------------------------------


def test_nom_moderateur_extrait_un_nom_lisible() -> None:
    from archives_tool.api.services.pages.fiche_item import _nom_moderateur

    assert _nom_moderateur({"username": "mnakala", "fullName": "M. Modérateur"}) == (
        "M. Modérateur"
    )
    assert _nom_moderateur({"username": "mnakala"}) == "mnakala"
    assert _nom_moderateur({}) is None
    assert _nom_moderateur("Chloé") == "Chloé"
    assert _nom_moderateur(None) is None


def _db_avec_depot_nakala(
    tmp_path: Path, brut: dict | None, *, doi: str = "10.34847/nkl.demo"
):
    """Base jetable : fonds AS + item AS-001 (doi_nakala) + cache Nakala
    (RessourceExterne avec `metadonnees_brutes=brut`). `brut=None` =
    aucune ressource cachée."""
    from archives_tool.api.services.fonds import FormulaireFonds, creer_fonds
    from archives_tool.api.services.items import FormulaireItem, creer_item
    from archives_tool.api.services.nakala import source_nakala
    from archives_tool.models import Base, RessourceExterne

    eng = creer_engine(tmp_path / "mod.db")
    Base.metadata.create_all(eng)
    with creer_session_factory(eng)() as s:
        f = creer_fonds(s, FormulaireFonds(cote="AS", titre="AS"))
        creer_item(
            s, FormulaireItem(cote="AS-001", titre="x", fonds_id=f.id, doi_nakala=doi)
        )
        if brut is not None:
            src = source_nakala(s)
            s.add(
                RessourceExterne(
                    source_id=src.id, identifiant_externe=doi, metadonnees_brutes=brut
                )
            )
        s.commit()
    return eng


def test_moderation_nakala_aucun_doi_renvoie_none(tmp_path: Path) -> None:
    from archives_tool.api.services.pages.fiche_item import _moderation_nakala
    from archives_tool.models import Item

    eng = _db_avec_depot_nakala(tmp_path, None)
    with creer_session_factory(eng)() as s:
        item = s.scalar(select(Item).where(Item.cote == "AS-001"))
        item.doi_nakala = None
        s.flush()
        assert _moderation_nakala(s, item) is None
    eng.dispose()


def test_moderation_nakala_doi_sans_cache_renvoie_none(tmp_path: Path) -> None:
    from archives_tool.api.services.pages.fiche_item import _moderation_nakala
    from archives_tool.models import Item

    eng = _db_avec_depot_nakala(tmp_path, None)  # pas de RessourceExterne
    with creer_session_factory(eng)() as s:
        item = s.scalar(select(Item).where(Item.cote == "AS-001"))
        assert _moderation_nakala(s, item) is None
    eng.dispose()


def test_moderation_nakala_publie_sans_trace_renvoie_none(tmp_path: Path) -> None:
    from archives_tool.api.services.pages.fiche_item import _moderation_nakala
    from archives_tool.models import Item

    eng = _db_avec_depot_nakala(tmp_path, {"status": "published"})
    with creer_session_factory(eng)() as s:
        item = s.scalar(select(Item).where(Item.cote == "AS-001"))
        assert _moderation_nakala(s, item) is None
    eng.dispose()


def test_moderation_nakala_statut_modere(tmp_path: Path) -> None:
    from archives_tool.api.services.pages.fiche_item import _moderation_nakala
    from archives_tool.models import Item

    brut = {
        "status": "moderated",
        "lastModerator": {"username": "mnakala", "fullName": "M. Modérateur"},
        "lastModerationDate": "2026-06-26T14:03:00+02:00",
    }
    eng = _db_avec_depot_nakala(tmp_path, brut)
    with creer_session_factory(eng)() as s:
        item = s.scalar(select(Item).where(Item.cote == "AS-001"))
        mod = _moderation_nakala(s, item)
    assert mod is not None
    assert mod.est_moderee is True
    assert mod.moderateur == "M. Modérateur"
    assert mod.date == "2026-06-26"  # tronqué à la date
    eng.dispose()


def test_moderation_nakala_trace_historique_apres_revert(tmp_path: Path) -> None:
    """Statut revenu à `published` mais lastModerator persiste (trace)."""
    from archives_tool.api.services.pages.fiche_item import _moderation_nakala
    from archives_tool.models import Item

    brut = {
        "status": "published",
        "lastModerator": {"username": "mnakala"},
        "lastModerationDate": "2026-06-26T14:03:00+02:00",
    }
    eng = _db_avec_depot_nakala(tmp_path, brut)
    with creer_session_factory(eng)() as s:
        item = s.scalar(select(Item).where(Item.cote == "AS-001"))
        mod = _moderation_nakala(s, item)
    assert mod is not None
    assert mod.est_moderee is False  # plus modérée, mais trace présente
    assert mod.moderateur == "mnakala"
    assert mod.date == "2026-06-26"
    eng.dispose()


def test_composer_fiche_item_expose_moderation(tmp_path: Path) -> None:
    """Bout-en-bout : composer_fiche_item peuple `moderation_nakala`."""
    from archives_tool.api.services.fonds import lire_fonds_par_cote

    brut = {
        "status": "moderated",
        "lastModerator": {"fullName": "Chloé Choquet"},
        "lastModerationDate": "2026-06-26T09:00:00+02:00",
    }
    eng = _db_avec_depot_nakala(tmp_path, brut)
    with creer_session_factory(eng)() as s:
        fonds = lire_fonds_par_cote(s, "AS")
        fiche = composer_fiche_item(s, "AS-001", fonds)
    assert fiche.moderation_nakala is not None
    assert fiche.moderation_nakala.est_moderee is True
    assert fiche.moderation_nakala.moderateur == "Chloé Choquet"
    eng.dispose()
