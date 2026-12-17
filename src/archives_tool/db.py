"""Session SQLAlchemy et configuration SQLite (pragmas WAL, FK)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker


class SchemaIncompatible(RuntimeError):
    """Le schéma de la base ne correspond pas au code : l'application et la
    CLI refusent de l'ouvrir, avec un message qui dit quoi faire."""


class BaseAnterieureRefondation(SchemaIncompatible):
    """La base a été créée avant la migration de départ de la refondation
    (REF-4) : son schéma ne se migre pas."""

    def __init__(self) -> None:
        super().__init__(
            "Cette base a été créée avant la refondation (REF-4) : son schéma "
            "ne se migre pas. La mettre de côté (la renommer) et en créer une "
            "neuve : `uv run alembic upgrade head` pour une base vide, puis "
            "re-rapatrier les fonds depuis Nakala ; `archives-tool demo init` "
            "pour la base de démonstration."
        )


class BaseAMettreAJour(SchemaIncompatible):
    """La base date d'après REF-4 mais une migration suivante n'y est pas
    appliquée."""

    def __init__(self, colonne: str, *, table: bool = False) -> None:
        """`colonne` : « table.colonne », ou le nom d'une table si `table`."""
        manque = f"table {colonne}" if table else f"colonne {colonne}"
        super().__init__(
            f"Le schéma de cette base n'est pas à jour ({manque} "
            "absente) : la mettre à jour avec `uv run "
            "alembic -x db=<chemin de la base> upgrade head`. Une base de "
            "démonstration se recrée avec `archives-tool demo init --force`."
        )


#: Colonnes (table, colonne) ajoutées par les migrations postérieures à la
#: migration de départ : leur absence signale une base à mettre à jour.
_COLONNES_POSTERIEURES: tuple[tuple[str, str], ...] = (
    ("collection", "titre_nakala"),
    ("item", "nakala_modifiable"),
    ("collection", "nakala_modifiable"),
    ("session_import", "cible_data"),
    ("fichier", "role"),
    ("piece", "partie_de_id"),
)

#: Tables créées par les migrations postérieures (sans colonne ajoutée à
#: une table existante) : leur absence signale aussi une base à mettre à jour.
_TABLES_POSTERIEURES: tuple[str, ...] = ("personne",)


def verifier_schema(
    dbapi_connection,  # noqa: ANN001
    *,
    accepter_retard: bool = False,
) -> None:
    """Lève `BaseAnterieureRefondation` si la base date d'avant REF-4,
    `BaseAMettreAJour` si une migration suivante manque — sauf avec
    `accepter_retard`, que pose Alembic : c'est lui qui la met à jour.

    Signe distinctif d'une base d'avant : une table `collection` sans
    `parent_id` (qu'elle vienne d'Alembic ou de `create_all`). Une base
    vide, ou en cours de création, passe.
    """
    colonnes = _colonnes(dbapi_connection, "collection")
    if not colonnes:
        return
    if "parent_id" not in colonnes:
        raise BaseAnterieureRefondation()
    if accepter_retard:
        return
    for table, colonne in _COLONNES_POSTERIEURES:
        presentes = (
            colonnes if table == "collection" else _colonnes(dbapi_connection, table)
        )
        if presentes and colonne not in presentes:
            raise BaseAMettreAJour(f"{table}.{colonne}")
    for table in _TABLES_POSTERIEURES:
        if not _colonnes(dbapi_connection, table):
            raise BaseAMettreAJour(table, table=True)


def _colonnes(dbapi_connection, table: str) -> set[str]:  # noqa: ANN001
    cursor = dbapi_connection.cursor()
    try:
        return {ligne[1] for ligne in cursor.execute(f"PRAGMA table_info({table})")}
    finally:
        cursor.close()


def configurer_sqlite(engine: Engine, *, pour_migration: bool = False) -> None:
    """Active WAL, FK, et réglages perf sur chaque connexion SQLite, et
    refuse une base d'avant la refondation ou pas à jour
    (`verifier_schema`). `pour_migration` (Alembic) laisse passer une base
    en retard d'une migration, puisqu'il vient la mettre à jour.

    Note : si la base est un jour mise sur partage réseau, repasser en
    mode journal DELETE (plus fiable sur SMB/NFS).
    """

    @event.listens_for(engine, "connect")
    def _set_pragmas(dbapi_connection, connection_record):  # noqa: ANN001
        try:
            verifier_schema(dbapi_connection, accepter_retard=pour_migration)
        except SchemaIncompatible:
            # Ne pas laisser le fichier ouvert (verrou sous Windows).
            dbapi_connection.close()
            raise
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA temp_store=MEMORY")
        cursor.execute("PRAGMA mmap_size=268435456")
        cursor.close()


def creer_engine(chemin_db: Path | str, *, echo: bool = False) -> Engine:
    """Crée un engine SQLite et applique les pragmas."""
    url = f"sqlite:///{Path(chemin_db).as_posix()}"
    engine = create_engine(url, echo=echo, future=True)
    configurer_sqlite(engine)
    return engine


def creer_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


# ---------------------------------------------------------------------------
# Helper public d'ouverture de session pour les notebooks / scripts
# ---------------------------------------------------------------------------

#: Chemin par défaut de la base si `ARCHIVES_DB` n'est pas posée.
#: Aligné sur `api/deps.py::CHEMIN_DB_DEFAUT` (même valeur).
_CHEMIN_DB_DEFAUT = "data/archives.db"


@lru_cache(maxsize=4)
def _factory_pour(chemin_resolu: str) -> sessionmaker[Session]:
    """Engine + factory cachés par chemin pour ne pas re-créer à chaque
    ouverture. Borné à 4 entrées (l'usage notebook typique alterne entre
    base de prod + base de demo au pire).

    Note : la fonction homonyme dans ``api/deps.py`` est dédiée aux
    requêtes FastAPI et reste séparée. Toute déduplication entraînerait
    une dépendance non-désirée services métier → couche routes.
    """
    return creer_session_factory(creer_engine(chemin_resolu))


@contextmanager
def obtenir_session(chemin_db: Path | str | None = None) -> Iterator[Session]:
    """Ouvre une session SQLAlchemy en context manager — pratique pour
    les scripts ad-hoc et les notebooks Jupyter (cf.
    ``docs/guide/notebook.md``).

    Args:
        chemin_db: Chemin vers le fichier SQLite. Si ``None`` (défaut),
            utilise ``ARCHIVES_DB`` (variable d'env) ou
            ``data/archives.db`` en dernier recours.

    Yields:
        Une session SQLAlchemy fermée automatiquement à la sortie du
        ``with``. L'engine sous-jacent est **réutilisé** entre les
        appels (cache par chemin) — pas besoin de le disposer dans les
        notebooks.

    Exemple :
        >>> from archives_tool.db import obtenir_session
        >>> from archives_tool.api.services.fonds import lister_fonds
        >>> with obtenir_session() as db:
        ...     for f in lister_fonds(db):
        ...         print(f.cote, f.titre)

    Pour cibler une base spécifique :
        >>> with obtenir_session("data/demo.db") as db:
        ...     ...

    Garde : `with obtenir_session() as db:` à chaque opération — ne pas
    laisser une session ouverte sur la durée du notebook (verrous
    résiduels). cf. ``notebooks-sdk-future.md`` section *Pièges*.
    """
    if chemin_db is None:
        chemin_db = os.environ.get("ARCHIVES_DB", _CHEMIN_DB_DEFAUT)
    factory = _factory_pour(str(chemin_db))
    with factory() as session:
        yield session


#: SQL des 3 tables virtuelles FTS5 + triggers de synchro. Centralisé
#: ici pour pouvoir être réutilisé par `assurer_tables_fts()`
#: (startup app + tests qui partent de zéro via `Base.metadata.create_all`).
#: La migration de départ `depart_ref4` en porte une copie figée — si on
#: change le schéma FTS, modifier ici ET ajouter une migration ;
#: tests/test_migration.py compare les deux.
_SQL_TABLES_FTS: list[str] = [
    # Mode "standard" (pas de content=) : FTS5 stocke l'index ET le
    # texte original. Permet `snippet()` qui surligne les matchs
    # dans le texte indexé. Le mode "external content" (content='item')
    # plante sur `metadonnees_text` (colonne DÉRIVÉE flatten JSON
    # qui n'existe pas dans la table `item`). Le mode "contentless"
    # (content='') évite ce plantage mais perd `snippet()`.
    # Coût stockage acceptable : on duplique les champs textuels
    # courts (titres, descriptions) — pas un souci aux volumes
    # ColleC (quelques milliers d'items).
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS item_fts USING fts5(
        cote, titre, description, notes_internes, metadonnees_text,
        tokenize='unicode61 remove_diacritics 2'
    )
    """,
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS fonds_fts USING fts5(
        cote, titre, description, description_publique, description_interne,
        tokenize='unicode61 remove_diacritics 2'
    )
    """,
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS collection_fts USING fts5(
        cote, titre, description, description_publique,
        tokenize='unicode61 remove_diacritics 2'
    )
    """,
]


#: SQL des triggers FTS5 — synchronisent l'index avec la table source
#: (pattern external content). Réimporté par `assurer_tables_fts()` et
#: par `alembic/helpers.py` (`create_fts_triggers`, pour une migration
#: qui reconstruit une table) ; copie figée dans la migration de départ.
#: Le dossier `alembic/` ne peut pas contenir d'imports applicatifs
#: (conflit nom avec la lib alembic installée — l'import
#: `from alembic.helpers` résout vers la lib).
_SQL_TRIGGERS_FTS: list[str] = [
    # item_fts — pattern DELETE+INSERT classique (mode FTS5 standard,
    # pas external content). COALESCE pour ne pas planter sur les
    # champs NULL (Item.metadonnees peut être null). GROUP_CONCAT
    # flatten les valeurs top-level du JSON metadonnees pour
    # l'indexation full-text.
    """
    CREATE TRIGGER item_fts_insert AFTER INSERT ON item BEGIN
      INSERT INTO item_fts(rowid, cote, titre, description, notes_internes, metadonnees_text)
      VALUES (new.id,
              COALESCE(new.cote, ''), COALESCE(new.titre, ''),
              COALESCE(new.description, ''), COALESCE(new.notes_internes, ''),
              COALESCE((SELECT GROUP_CONCAT(value, ' ') FROM json_each(new.metadonnees)), ''));
    END
    """,
    """
    CREATE TRIGGER item_fts_delete AFTER DELETE ON item BEGIN
      DELETE FROM item_fts WHERE rowid = old.id;
    END
    """,
    """
    CREATE TRIGGER item_fts_update AFTER UPDATE ON item BEGIN
      DELETE FROM item_fts WHERE rowid = old.id;
      INSERT INTO item_fts(rowid, cote, titre, description, notes_internes, metadonnees_text)
      VALUES (new.id,
              COALESCE(new.cote, ''), COALESCE(new.titre, ''),
              COALESCE(new.description, ''), COALESCE(new.notes_internes, ''),
              COALESCE((SELECT GROUP_CONCAT(value, ' ') FROM json_each(new.metadonnees)), ''));
    END
    """,
    # fonds_fts
    """
    CREATE TRIGGER fonds_fts_insert AFTER INSERT ON fonds BEGIN
      INSERT INTO fonds_fts(rowid, cote, titre, description, description_publique, description_interne)
      VALUES (new.id,
              COALESCE(new.cote, ''), COALESCE(new.titre, ''),
              COALESCE(new.description, ''),
              COALESCE(new.description_publique, ''),
              COALESCE(new.description_interne, ''));
    END
    """,
    """
    CREATE TRIGGER fonds_fts_delete AFTER DELETE ON fonds BEGIN
      DELETE FROM fonds_fts WHERE rowid = old.id;
    END
    """,
    """
    CREATE TRIGGER fonds_fts_update AFTER UPDATE ON fonds BEGIN
      DELETE FROM fonds_fts WHERE rowid = old.id;
      INSERT INTO fonds_fts(rowid, cote, titre, description, description_publique, description_interne)
      VALUES (new.id,
              COALESCE(new.cote, ''), COALESCE(new.titre, ''),
              COALESCE(new.description, ''),
              COALESCE(new.description_publique, ''),
              COALESCE(new.description_interne, ''));
    END
    """,
    # collection_fts
    """
    CREATE TRIGGER collection_fts_insert AFTER INSERT ON collection BEGIN
      INSERT INTO collection_fts(rowid, cote, titre, description, description_publique)
      VALUES (new.id,
              COALESCE(new.cote, ''), COALESCE(new.titre, ''),
              COALESCE(new.description, ''),
              COALESCE(new.description_publique, ''));
    END
    """,
    """
    CREATE TRIGGER collection_fts_delete AFTER DELETE ON collection BEGIN
      DELETE FROM collection_fts WHERE rowid = old.id;
    END
    """,
    """
    CREATE TRIGGER collection_fts_update AFTER UPDATE ON collection BEGIN
      DELETE FROM collection_fts WHERE rowid = old.id;
      INSERT INTO collection_fts(rowid, cote, titre, description, description_publique)
      VALUES (new.id,
              COALESCE(new.cote, ''), COALESCE(new.titre, ''),
              COALESCE(new.description, ''),
              COALESCE(new.description_publique, ''));
    END
    """,
]


#: SQL de peuplement initial des tables FTS depuis les tables source.
#: Source unique réutilisée par `reindexer_fts()` (réindex manuel
#: d'une base existante). Cohérent avec les triggers
#: `_SQL_TRIGGERS_FTS` qui font la même chose en INSERT/UPDATE.
_SQL_PEUPLEMENT_FTS: list[str] = [
    """
    INSERT INTO item_fts(rowid, cote, titre, description, notes_internes, metadonnees_text)
    SELECT id,
           COALESCE(cote, ''), COALESCE(titre, ''),
           COALESCE(description, ''), COALESCE(notes_internes, ''),
           COALESCE((SELECT GROUP_CONCAT(value, ' ') FROM json_each(item.metadonnees)), '')
    FROM item
    """,
    """
    INSERT INTO fonds_fts(rowid, cote, titre, description, description_publique, description_interne)
    SELECT id,
           COALESCE(cote, ''), COALESCE(titre, ''),
           COALESCE(description, ''),
           COALESCE(description_publique, ''),
           COALESCE(description_interne, '')
    FROM fonds
    """,
    """
    INSERT INTO collection_fts(rowid, cote, titre, description, description_publique)
    SELECT id,
           COALESCE(cote, ''), COALESCE(titre, ''),
           COALESCE(description, ''),
           COALESCE(description_publique, '')
    FROM collection
    """,
]


#: Index du texte des pages (TRA-1, cadrage § 5) : une ligne par page qui a
#: du texte, `rowid` = `page_fichier.id`. À part de `item_fts` : modifier un
#: item ne rebalaie pas ses pages, et le texte ne noie pas le titre dans le
#: classement. Mode standard (texte stocké) pour `snippet()`. Distinct des
#: listes ci-dessus : `alembic/helpers.py` ne recrée que les triggers des
#: tables `item`, `fonds` et `collection`. La migration `tra1_texte` en porte
#: une copie figée.
_SQL_TABLE_PAGE_FTS = """
    CREATE VIRTUAL TABLE IF NOT EXISTS page_fts USING fts5(
        texte,
        tokenize='unicode61 remove_diacritics 2'
    )
"""

_NOMS_TRIGGERS_PAGE_FTS: tuple[str, ...] = (
    "page_fts_insert",
    "page_fts_delete",
    "page_fts_update",
)

_SQL_TRIGGERS_PAGE_FTS: list[str] = [
    """
    CREATE TRIGGER page_fts_insert AFTER INSERT ON page_fichier
    WHEN new.texte IS NOT NULL BEGIN
      INSERT INTO page_fts(rowid, texte) VALUES (new.id, new.texte);
    END
    """,
    """
    CREATE TRIGGER page_fts_delete AFTER DELETE ON page_fichier BEGIN
      DELETE FROM page_fts WHERE rowid = old.id;
    END
    """,
    """
    CREATE TRIGGER page_fts_update AFTER UPDATE OF texte ON page_fichier BEGIN
      DELETE FROM page_fts WHERE rowid = old.id;
      INSERT INTO page_fts(rowid, texte)
      SELECT new.id, new.texte WHERE new.texte IS NOT NULL;
    END
    """,
]

_SQL_PEUPLEMENT_PAGE_FTS = """
    INSERT INTO page_fts(rowid, texte)
    SELECT id, texte FROM page_fichier WHERE texte IS NOT NULL
"""


def assurer_tables_fts(engine: Engine) -> None:
    """Crée les tables virtuelles FTS5 + leurs triggers de synchro si
    pas déjà présentes. Idempotent (CREATE TABLE IF NOT EXISTS,
    DROP TRIGGER IF EXISTS + CREATE).

    À appeler après `Base.metadata.create_all(engine)` dans les tests
    et au startup de l'app (la migration Alembic le fait aussi mais
    ne couvre pas les bases créées à zéro hors d'Alembic).

    Ne peuple pas les tables FTS avec les données existantes — utile
    seulement quand on crée la base de toutes pièces (où les tables
    source sont vides). Pour une réindexation manuelle d'une base
    avec données, utiliser `reindexer_fts(engine)`.
    """
    with engine.begin() as conn:
        for sql in _SQL_TABLES_FTS:
            conn.execute(text(sql))
        for trigger in (
            "item_fts_insert",
            "item_fts_delete",
            "item_fts_update",
            "fonds_fts_insert",
            "fonds_fts_delete",
            "fonds_fts_update",
            "collection_fts_insert",
            "collection_fts_delete",
            "collection_fts_update",
        ):
            conn.execute(text(f"DROP TRIGGER IF EXISTS {trigger}"))
        for sql in _SQL_TRIGGERS_FTS:
            conn.execute(text(sql))
        conn.execute(text(_SQL_TABLE_PAGE_FTS))
        for trigger in _NOMS_TRIGGERS_PAGE_FTS:
            conn.execute(text(f"DROP TRIGGER IF EXISTS {trigger}"))
        for sql in _SQL_TRIGGERS_PAGE_FTS:
            conn.execute(text(sql))


def reindexer_fts(engine: Engine) -> dict[str, int]:
    """Vide puis repeuple les tables FTS (items, fonds, collections, texte
    des pages) depuis les tables source.

    À appeler :
    - après un upgrade qui ajoute le FTS sur une base existante
      pré-FTS (la migration le fait, mais si quelqu'un a créé la
      base via `create_all` puis ajouté du contenu avant d'appliquer
      la migration FTS, il faut réindexer)
    - en CLI `archives-tool reindex` (TODO V0.9.x)
    - en cas de corruption suspectée de l'index

    Idempotent et atomique (1 transaction). Les triggers ne se
    déclenchent pas pendant INSERT INTO ... SELECT (ils sont AFTER
    INSERT sur la table SOURCE — ici on insère directement dans FTS).

    Retourne le nombre d'entrées indexées par table.
    """
    counts: dict[str, int] = {}
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM item_fts"))
        conn.execute(text("DELETE FROM fonds_fts"))
        conn.execute(text("DELETE FROM collection_fts"))
        conn.execute(text("DELETE FROM page_fts"))
        for sql in _SQL_PEUPLEMENT_FTS:
            conn.execute(text(sql))
        conn.execute(text(_SQL_PEUPLEMENT_PAGE_FTS))
        counts["item"] = conn.execute(
            text("SELECT COUNT(*) FROM item_fts")
        ).scalar_one()
        counts["fonds"] = conn.execute(
            text("SELECT COUNT(*) FROM fonds_fts")
        ).scalar_one()
        counts["collection"] = conn.execute(
            text("SELECT COUNT(*) FROM collection_fts")
        ).scalar_one()
        counts["page"] = conn.execute(
            text("SELECT COUNT(*) FROM page_fts")
        ).scalar_one()
    return counts
