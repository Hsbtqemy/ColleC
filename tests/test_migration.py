"""Parité entre migrations Alembic et métadonnées SQLAlchemy.

Garde-fou contre la dérive : si un modèle change sans qu'une nouvelle
migration soit générée, ces tests échouent. Depuis REF-4, une seule
migration de départ (`depart_ref4`) crée tout le schéma : une base qu'elle
crée et une base créée par `Base.metadata.create_all` (+ FTS) doivent être
identiques — colonnes, types, clés, index, contraintes, objets FTS.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, text

from archives_tool.db import creer_engine

RACINE = Path(__file__).resolve().parent.parent


@pytest.fixture
def engine_alembic(tmp_path: Path) -> Engine:
    """Applique `alembic upgrade head` sur une base neuve."""
    db_path = tmp_path / "alembic.db"
    cfg = Config(str(RACINE / "alembic.ini"))
    cfg.set_main_option("script_location", str(RACINE / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(cfg, "head")
    return creer_engine(db_path)


def _noms_tables(engine: Engine) -> set[str]:
    return {
        nom
        for nom in inspect(engine).get_table_names()
        if not nom.startswith("alembic_")
    }


def test_migration_cree_les_memes_tables_que_metadata(
    engine_alembic: Engine, engine
) -> None:
    assert _noms_tables(engine_alembic) == _noms_tables(engine)


def test_migration_cree_les_memes_colonnes(engine_alembic: Engine, engine) -> None:
    insp_alembic = inspect(engine_alembic)
    insp_meta = inspect(engine)
    for nom in _noms_tables(engine_alembic):
        cols_a = {c["name"] for c in insp_alembic.get_columns(nom)}
        cols_m = {c["name"] for c in insp_meta.get_columns(nom)}
        assert cols_a == cols_m, f"divergence colonnes sur {nom}: {cols_a ^ cols_m}"


def test_migration_cree_les_memes_contraintes_uniques(
    engine_alembic: Engine, engine
) -> None:
    insp_a = inspect(engine_alembic)
    insp_m = inspect(engine)
    for nom in _noms_tables(engine_alembic):
        uq_a = {
            tuple(sorted(u["column_names"])) for u in insp_a.get_unique_constraints(nom)
        }
        uq_m = {
            tuple(sorted(u["column_names"])) for u in insp_m.get_unique_constraints(nom)
        }
        assert uq_a == uq_m, f"divergence UNIQUE sur {nom}: {uq_a ^ uq_m}"


def test_migration_fichier_item_id_a_on_delete_cascade(
    engine_alembic: Engine, engine
) -> None:
    """R5 (revue generale) : la FK `fichier.item_id` doit porter
    `ON DELETE CASCADE`, en parite avec ses soeurs (item.fonds_id,
    item_collection, annotation_region.fichier_id) — defense en profondeur
    SQL contre un futur delete() Core/bulk qui orphelinerait les fichiers.

    Verifie a la fois sur la base montee par Alembic et celle montee par
    `Base.metadata.create_all` (modele), donc parite migration <-> modele.
    """
    for libelle, eng in (("alembic", engine_alembic), ("metadata", engine)):
        fks = inspect(eng).get_foreign_keys("fichier")
        item_fk = next(
            (fk for fk in fks if fk["constrained_columns"] == ["item_id"]), None
        )
        assert item_fk is not None, f"{libelle}: FK fichier.item_id absente"
        ondelete = (item_fk.get("options") or {}).get("ondelete")
        assert (ondelete or "").upper() == "CASCADE", (
            f"{libelle}: fichier.item_id sans ON DELETE CASCADE (got {ondelete!r})"
        )


def test_fichier_cascade_sql_au_delete_item_bulk(engine) -> None:
    """R5 — but reel de l'ON DELETE CASCADE : un `DELETE` bulk SQL sur `item`
    (qui CONTOURNE la cascade ORM `Item.fichiers`) doit cascader jusqu'aux
    `fichier` ET transitivement leurs `annotation_region` (elles-memes en
    CASCADE sur fichier). C'est le scenario que R5 protege : sans la cascade
    SQL, un bulk delete orphelinerait les fichiers.

    `engine` (fixture) applique `foreign_keys=ON` via `creer_engine`.
    """
    from sqlalchemy.orm import Session

    from archives_tool.api.services.fonds import (
        FormulaireFonds,
        creer_fonds,
        lire_fonds_par_cote,
    )
    from archives_tool.api.services.items import FormulaireItem, creer_item
    from archives_tool.models import AnnotationRegion, Fichier

    with Session(engine) as s:
        creer_fonds(s, FormulaireFonds(cote="RC", titre="RC"))
        fonds = lire_fonds_par_cote(s, "RC")
        item = creer_item(s, FormulaireItem(cote="RC-1", titre="N", fonds_id=fonds.id))
        fichier = Fichier(
            item_id=item.id,
            racine="r",
            chemin_relatif="a.tif",
            nom_fichier="a.tif",
            ordre=1,
            type_page="page",
        )
        s.add(fichier)
        s.flush()
        s.add(
            AnnotationRegion(fichier_id=fichier.id, selecteur="xywh=0,0,1,1", corps=[])
        )
        s.commit()
        item_id, fichier_id = item.id, fichier.id

    # DELETE bulk SQL : ne passe PAS par l'ORM (donc pas de delete-orphan).
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM item WHERE id = :i"), {"i": item_id})

    with engine.connect() as conn:
        nf = conn.execute(
            text("SELECT count(*) FROM fichier WHERE id = :i"), {"i": fichier_id}
        ).scalar()
        na = conn.execute(
            text("SELECT count(*) FROM annotation_region WHERE fichier_id = :i"),
            {"i": fichier_id},
        ).scalar()
    assert nf == 0, "fichier non cascade-supprime au DELETE bulk de l'item (R5)"
    assert na == 0, "annotation_region non cascade-supprimee transitivement (R5)"


# ---------------------------------------------------------------------------
# REF-4 — parité complète et cycle de la migration de départ
# ---------------------------------------------------------------------------


def _config_alembic(db_path: Path) -> Config:
    cfg = Config(str(RACINE / "alembic.ini"))
    cfg.set_main_option("script_location", str(RACINE / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def _colonnes_detaillees(engine: Engine, table: str) -> dict[str, tuple]:
    return {
        c["name"]: (str(c["type"]), c["nullable"], c.get("primary_key", 0))
        for c in inspect(engine).get_columns(table)
    }


def _cles_etrangeres(engine: Engine, table: str) -> set[tuple]:
    """Clés étrangères telles que SQLite les applique.

    `PRAGMA foreign_key_list` plutôt que l'inspecteur : SQLAlchemy lit
    `ondelete` en analysant les clauses `FOREIGN KEY (…)` du DDL et manque
    celui d'un `REFERENCES … ON DELETE` posé en ligne par `ADD COLUMN`
    (TRA-1, `piece.partie_de_id`), que SQLite applique pourtant."""
    with engine.connect() as conn:
        lignes = conn.exec_driver_sql(f"PRAGMA foreign_key_list({table})").all()
    groupes: dict[int, list] = {}
    for ligne in lignes:
        groupes.setdefault(ligne[0], []).append(ligne)
    resultat = set()
    for membres in groupes.values():
        membres.sort(key=lambda m: m[1])
        ondelete = membres[0][6].upper()
        resultat.add(
            (
                tuple(m[3] for m in membres),
                membres[0][2],
                tuple(m[4] for m in membres),
                "" if ondelete == "NO ACTION" else ondelete,
            )
        )
    return resultat


def _index(engine: Engine, table: str) -> set[tuple]:
    return {
        (ix["name"], tuple(ix["column_names"]), bool(ix["unique"]))
        for ix in inspect(engine).get_indexes(table)
    }


def _checks(engine: Engine, table: str) -> set[str]:
    return {c["name"] for c in inspect(engine).get_check_constraints(table)}


def _objets_fts(engine: Engine) -> set[tuple[str, str]]:
    with engine.connect() as conn:
        lignes = conn.execute(
            text(
                "SELECT type, name FROM sqlite_master "
                "WHERE name LIKE '%\\_fts%' ESCAPE '\\' "
                "AND type IN ('table', 'trigger')"
            )
        ).all()
    return {(t, n) for t, n in lignes}


@pytest.mark.parametrize(
    "aspect", [_colonnes_detaillees, _cles_etrangeres, _index, _checks]
)
def test_migration_et_metadata_ont_le_meme_schema(
    engine_alembic: Engine, engine, aspect
) -> None:
    for nom in sorted(_noms_tables(engine_alembic)):
        a, m = aspect(engine_alembic, nom), aspect(engine, nom)
        assert a == m, f"{aspect.__name__} diverge sur {nom} : {a} != {m}"


def test_migration_cree_les_objets_fts(engine_alembic: Engine, engine) -> None:
    fts = _objets_fts(engine_alembic)
    assert {n for t, n in fts if t == "table"} >= {
        "item_fts",
        "fonds_fts",
        "collection_fts",
        "page_fts",
    }
    assert len([n for t, n in fts if t == "trigger"]) == 12
    assert fts == _objets_fts(engine)


def test_la_chaine_part_de_la_migration_de_depart() -> None:
    """Une seule racine (`depart_ref4`), puis une chaîne linéaire : chaque
    migration suivante en révise exactement une, sans branche."""
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_config_alembic(Path("inutile.db")))
    assert script.get_bases() == ["depart_ref4"]
    assert len(script.get_heads()) == 1
    for rev in script.walk_revisions():
        if rev.revision != "depart_ref4":
            assert isinstance(rev.down_revision, str)


def test_titre_nakala_monte_et_descend_sans_perdre_le_fts(tmp_path: Path) -> None:
    """ORG-1 : `collection.titre_nakala` s'ajoute et se retire par ALTER
    TABLE direct ; les triggers FTS de `collection` restent en place."""
    db_path = tmp_path / "titre.db"
    cfg = _config_alembic(db_path)

    # Moteur nu : `creer_engine` refuserait la base en retard d'une migration.
    def etat() -> tuple[set[str], set[tuple[str, str]]]:
        engine = create_engine(f"sqlite:///{db_path.as_posix()}")
        cols = {c["name"] for c in inspect(engine).get_columns("collection")}
        fts = _objets_fts(engine)
        engine.dispose()
        return cols, fts

    command.upgrade(cfg, "depart_ref4")
    cols, fts_depart = etat()
    assert "titre_nakala" not in cols

    command.upgrade(cfg, "org1_titre_nakala")
    cols, fts = etat()
    assert "titre_nakala" in cols
    assert fts == fts_depart

    command.downgrade(cfg, "depart_ref4")
    cols, fts = etat()
    assert "titre_nakala" not in cols
    assert fts == fts_depart


def test_nakala_modifiable_monte_et_descend_sans_perdre_le_fts(
    tmp_path: Path,
) -> None:
    """ORG-1 : `item.nakala_modifiable` s'ajoute et se retire par ALTER
    TABLE direct ; les triggers FTS de `item` restent en place."""
    db_path = tmp_path / "droits.db"
    cfg = _config_alembic(db_path)

    def etat() -> tuple[set[str], set[tuple[str, str]]]:
        engine = create_engine(f"sqlite:///{db_path.as_posix()}")
        cols = {c["name"] for c in inspect(engine).get_columns("item")}
        fts = _objets_fts(engine)
        engine.dispose()
        return cols, fts

    command.upgrade(cfg, "org1_titre_nakala")
    cols, fts_avant = etat()
    assert "nakala_modifiable" not in cols

    command.upgrade(cfg, "org1_nakala_modifiable")
    cols, fts = etat()
    assert "nakala_modifiable" in cols
    assert fts == fts_avant

    command.downgrade(cfg, "org1_titre_nakala")
    cols, fts = etat()
    assert "nakala_modifiable" not in cols
    assert fts == fts_avant


def test_droits_des_collections_montent_et_descendent_sans_perdre_le_fts(
    tmp_path: Path,
) -> None:
    """ORG-1 : `collection.nakala_modifiable` par ALTER TABLE direct ; les
    triggers FTS restent en place."""
    db_path = tmp_path / "droits_collections.db"
    cfg = _config_alembic(db_path)

    def etat() -> tuple[set[str], set[tuple[str, str]]]:
        engine = create_engine(f"sqlite:///{db_path.as_posix()}")
        cols = {c["name"] for c in inspect(engine).get_columns("collection")}
        fts = _objets_fts(engine)
        engine.dispose()
        return cols, fts

    command.upgrade(cfg, "org1_nakala_modifiable")
    cols, fts_avant = etat()
    assert "nakala_modifiable" not in cols

    command.upgrade(cfg, "org1_collection_nakala_modifiable")
    cols, fts = etat()
    assert "nakala_modifiable" in cols
    assert fts == fts_avant

    command.downgrade(cfg, "org1_nakala_modifiable")
    cols, fts = etat()
    assert "nakala_modifiable" not in cols
    assert fts == fts_avant


def test_cible_d_import_monte_et_descend(tmp_path: Path) -> None:
    """ORG-1 : `session_import.cible_data` par ALTER TABLE direct."""
    db_path = tmp_path / "cible_import.db"
    cfg = _config_alembic(db_path)

    def colonnes() -> set[str]:
        engine = create_engine(f"sqlite:///{db_path.as_posix()}")
        cols = {c["name"] for c in inspect(engine).get_columns("session_import")}
        engine.dispose()
        return cols

    command.upgrade(cfg, "org1_collection_nakala_modifiable")
    assert "cible_data" not in colonnes()
    command.upgrade(cfg, "org1_import_cible")
    assert "cible_data" in colonnes()
    command.downgrade(cfg, "org1_collection_nakala_modifiable")
    assert "cible_data" not in colonnes()


def test_texte_des_pages_monte_et_descend(tmp_path: Path) -> None:
    """TRA-1 : `fichier.role` déduit du nom pour les fichiers existants,
    `page_fichier` et `page_fts` créés puis retirés ; les triggers FTS des
    items restent en place."""
    db_path = tmp_path / "texte.db"
    cfg = _config_alembic(db_path)
    command.upgrade(cfg, "org1_import_cible")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO fonds (id, cote, titre, version) VALUES (1, 'F', 'F', 1)")
        )
        conn.execute(
            text(
                "INSERT INTO item (id, fonds_id, cote, etat_catalogage, version, "
                "nakala_modifiable) VALUES (1, 1, 'I', 'brouillon', 1, 1)"
            )
        )
        for i, nom in enumerate(["p_01.jpg", "numero.pdf", "index.xls", "sans_ext"], 1):
            conn.execute(
                text(
                    "INSERT INTO fichier (item_id, nom_fichier, iiif_url_nakala, "
                    "ordre, type_page, etat, derive_genere, version) "
                    "VALUES (1, :n, 'https://x', :o, 'page', 'actif', 0, 1)"
                ),
                {"n": nom, "o": i},
            )
    fts_avant = _objets_fts(engine)
    engine.dispose()

    command.upgrade(cfg, "tra1_texte")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.connect() as conn:
        roles = dict(conn.execute(text("SELECT nom_fichier, role FROM fichier")).all())
    fts = _objets_fts(engine)
    engine.dispose()
    assert roles == {
        "p_01.jpg": "page",
        "numero.pdf": "document",
        "index.xls": "annexe",
        "sans_ext": "page",
    }
    assert ("table", "page_fts") in fts
    assert fts_avant <= fts

    command.downgrade(cfg, "org1_import_cible")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    cols = {c["name"] for c in inspect(engine).get_columns("fichier")}
    tables = _noms_tables(engine)
    fts = _objets_fts(engine)
    engine.dispose()
    assert "role" not in cols
    assert "page_fichier" not in tables
    assert fts == fts_avant


def test_migration_head_base_head(tmp_path: Path) -> None:
    """La descente défait tout (base vide), la remontée refait le même
    schéma : le `downgrade` de la migration de départ est complet."""
    db_path = tmp_path / "cycle.db"
    cfg = _config_alembic(db_path)
    command.upgrade(cfg, "head")
    engine = creer_engine(db_path)
    tables = _noms_tables(engine)
    fts = _objets_fts(engine)
    engine.dispose()

    command.downgrade(cfg, "base")
    engine = creer_engine(db_path)
    assert _noms_tables(engine) == set()
    assert _objets_fts(engine) == set()
    engine.dispose()

    command.upgrade(cfg, "head")
    engine = creer_engine(db_path)
    assert _noms_tables(engine) == tables
    assert _objets_fts(engine) == fts
    engine.dispose()


def test_index_de_personnes_monte_et_descend(tmp_path: Path) -> None:
    """TRA-1, lot Index : les sept tables de l'index créées puis retirées,
    sans toucher aux tables existantes ni aux index plein texte."""
    db_path = tmp_path / "index.db"
    cfg = _config_alembic(db_path)
    command.upgrade(cfg, "tra1_texte")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    tables_avant = set(inspect(engine).get_table_names())
    fts_avant = _objets_fts(engine)
    engine.dispose()

    command.upgrade(cfg, "tra1_index")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    nouvelles = set(inspect(engine).get_table_names()) - tables_avant
    engine.dispose()
    assert nouvelles == {
        "personne",
        "variante_personne",
        "lien_personne",
        "piece",
        "emplacement",
        "participation",
        "lot_index",
    }

    command.downgrade(cfg, "tra1_texte")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    assert set(inspect(engine).get_table_names()) == tables_avant
    assert _objets_fts(engine) == fts_avant
    engine.dispose()


def test_la_piece_parente_monte_et_descend_sans_rien_perdre(tmp_path: Path) -> None:
    """TRA-1, lot 2 bis : `piece.partie_de_id` ajoutée puis retirée sans
    recopier `piece` (ses emplacements et participations restent)."""
    db_path = tmp_path / "partie.db"
    cfg = _config_alembic(db_path)
    command.upgrade(cfg, "tra1_index")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO fonds (id, cote, titre, version) VALUES (1, 'F', 'F', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO item (id, fonds_id, cote, etat_catalogage, version)"
            " VALUES (1, 1, 'F-1', 'brouillon', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO piece (id, item_id, type) VALUES (1, 1, 'dessin')"
        )
        conn.exec_driver_sql(
            "INSERT INTO personne (id, forme_retenue, cle) VALUES (1, 'A', 'a')"
        )
        conn.exec_driver_sql(
            "INSERT INTO participation (piece_id, personne_id, role) VALUES (1, 1, 'dessin')"
        )
    engine.dispose()

    command.upgrade(cfg, "tra1_partie_de")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    colonnes = {c["name"] for c in inspect(engine).get_columns("piece")}
    index = {i["name"] for i in inspect(engine).get_indexes("piece")}
    with engine.connect() as conn:
        n = conn.exec_driver_sql("SELECT count(*) FROM participation").scalar()
    engine.dispose()
    assert "partie_de_id" in colonnes and "ix_piece_partie_de_id" in index
    assert n == 1

    command.downgrade(cfg, "tra1_index")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    assert "partie_de_id" not in {
        c["name"] for c in inspect(engine).get_columns("piece")
    }
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM participation").scalar() == 1
    engine.dispose()


def test_la_page_des_annotations_monte_et_descend_sans_rien_perdre(
    tmp_path: Path,
) -> None:
    """TRA-1, lot 3 bis : `annotation_region.page` ajoutée (1 pour les zones
    existantes) puis retirée, sans recopier la table ni délier l'index."""
    db_path = tmp_path / "page.db"
    cfg = _config_alembic(db_path)
    command.upgrade(cfg, "tra1_partie_de")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO fonds (id, cote, titre, version) VALUES (1, 'F', 'F', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO item (id, fonds_id, cote, etat_catalogage, version)"
            " VALUES (1, 1, 'F-1', 'brouillon', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO fichier (id, item_id, nom_fichier, iiif_url_nakala, ordre,"
            " type_page, role, etat, derive_genere, ajoute_le, version)"
            " VALUES (1, 1, 'a.jpg', 'https://x/info.json', 1, 'page', 'page',"
            " 'actif', 0,"
            " '2026-12-17 00:00:00', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO annotation_region (id, fichier_id, selecteur, selecteur_type,"
            " corps, motivation, cree_le, version)"
            " VALUES (1, 1, 'xywh=pixel:1,2,3,4', 'fragment', '[]', 'identifying',"
            " '2026-12-17 00:00:00', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO piece (id, item_id, type) VALUES (1, 1, 'dessin')"
        )
        conn.exec_driver_sql(
            "INSERT INTO emplacement (piece_id, fichier_id, page, annotation_id)"
            " VALUES (1, 1, 1, 1)"
        )
    engine.dispose()

    command.upgrade(cfg, "tra1_page_annotation")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.connect() as conn:
        page = conn.exec_driver_sql("SELECT page FROM annotation_region").scalar()
        lien = conn.exec_driver_sql("SELECT annotation_id FROM emplacement").scalar()
    engine.dispose()
    assert (page, lien) == (1, 1)

    command.downgrade(cfg, "tra1_partie_de")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    assert "page" not in {
        c["name"] for c in inspect(engine).get_columns("annotation_region")
    }
    with engine.connect() as conn:
        assert (
            conn.exec_driver_sql("SELECT annotation_id FROM emplacement").scalar() == 1
        )
    engine.dispose()


def test_l_ordre_des_zones_monte_et_descend_sans_rien_perdre(tmp_path: Path) -> None:
    """TRA-1, lot 5 : `annotation_region.ordre` ajoutée (vide pour les
    annotations existantes) puis retirée, sans recopier la table."""
    db_path = tmp_path / "ordre.db"
    cfg = _config_alembic(db_path)
    command.upgrade(cfg, "tra1_page_annotation")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO fonds (id, cote, titre, version) VALUES (1, 'F', 'F', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO item (id, fonds_id, cote, etat_catalogage, version)"
            " VALUES (1, 1, 'F-1', 'brouillon', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO fichier (id, item_id, nom_fichier, iiif_url_nakala, ordre,"
            " type_page, role, etat, derive_genere, ajoute_le, version)"
            " VALUES (1, 1, 'a.jpg', 'https://x/info.json', 1, 'page', 'page',"
            " 'actif', 0, '2026-12-17 00:00:00', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO annotation_region (id, fichier_id, selecteur, selecteur_type,"
            " corps, motivation, cree_le, version)"
            " VALUES (1, 1, 'xywh=pixel:1,2,3,4', 'fragment', '[]', 'tagging',"
            " '2026-12-17 00:00:00', 1)"
        )
    engine.dispose()

    command.upgrade(cfg, "tra1_ordre_zone")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.connect() as conn:
        ligne = conn.exec_driver_sql(
            "SELECT ordre, selecteur FROM annotation_region"
        ).one()
    engine.dispose()
    assert tuple(ligne) == (None, "xywh=pixel:1,2,3,4")

    command.downgrade(cfg, "tra1_page_annotation")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    assert "ordre" not in {
        c["name"] for c in inspect(engine).get_columns("annotation_region")
    }
    with engine.connect() as conn:
        assert (
            conn.exec_driver_sql("SELECT count(*) FROM annotation_region").scalar() == 1
        )
    engine.dispose()


def test_l_ordre_des_pages_monte_et_descend_sans_rien_perdre(tmp_path: Path) -> None:
    """ORD-1 : `item.ordre_local_le` (vide pour les items existants) et la
    table `lot_ordre` ajoutées, puis retirées sans toucher aux items."""
    db_path = tmp_path / "ordre_pages.db"
    cfg = _config_alembic(db_path)
    command.upgrade(cfg, "tra1_ordre_zone")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "INSERT INTO fonds (id, cote, titre, version) VALUES (1, 'F', 'F', 1)"
        )
        conn.exec_driver_sql(
            "INSERT INTO item (id, fonds_id, cote, etat_catalogage, version)"
            " VALUES (1, 1, 'F-1', 'brouillon', 1)"
        )
    engine.dispose()

    command.upgrade(cfg, "ord1_ordre_pages")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    assert inspect(engine).has_table("lot_ordre")
    with engine.connect() as conn:
        ligne = conn.exec_driver_sql("SELECT cote, ordre_local_le FROM item").one()
    engine.dispose()
    assert tuple(ligne) == ("F-1", None)

    command.downgrade(cfg, "tra1_ordre_zone")
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    assert not inspect(engine).has_table("lot_ordre")
    assert "ordre_local_le" not in {
        c["name"] for c in inspect(engine).get_columns("item")
    }
    with engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT cote FROM item").scalar() == "F-1"
    engine.dispose()
