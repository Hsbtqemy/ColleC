"""Schéma de départ de la refondation (REF-4).

Remplace les 29 migrations d'avant la refondation (lisibles au tag
`avant-refondation`). Une base créée avant ne se migre pas : l'application
et la CLI la refusent (`archives_tool.db.verifier_schema`) ; elle se
recrée et se re-rapatrie depuis Nakala (refondation § 4,
structure-projet.md § 7).

Nouveau par rapport à la dernière migration d'avant :
- `collection.parent_id` (collections imbriquées, RESTRICT) et la
  contrainte `ck_collection_parent_pas_soi` ;
- retirées de `collection` : `titre_secondaire`, `editeur`,
  `lieu_edition`, `periodicite`, `issn`, `date_debut`, `date_fin`,
  `notes_internes`, `metadonnees`, `doi_collection_nakala_parent` ;
- retirées de `fonds` : `editeur`, `lieu_edition`, `periodicite`, `issn`.

**Figée** : ni les modèles ni le SQL FTS de `archives_tool.db` ne sont
importés ici, pour qu'un changement futur ne réécrive pas le passé. Un
changement de schéma = une nouvelle migration ; le test
`tests/test_migration.py` compare le résultat à `Base.metadata`.

Revision ID: depart_ref4
Revises:
Create Date: 2026-12-11
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "depart_ref4"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


#: Recherche plein texte (FTS5) : tables virtuelles puis triggers de
#: synchronisation. Copie figée de `archives_tool.db` au 2026-12-11.

_SQL_TABLES_FTS: list[str] = [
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

_SQL_TRIGGERS_FTS: list[str] = [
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

_TABLES_FTS: tuple[str, ...] = ("item_fts", "fonds_fts", "collection_fts")
_TRIGGERS_FTS: tuple[str, ...] = tuple(
    f"{table}_{evenement}"
    for table in ("item_fts", "fonds_fts", "collection_fts")
    for evenement in ("insert", "delete", "update")
)


def _creer_fts() -> None:
    for sql in _SQL_TABLES_FTS + _SQL_TRIGGERS_FTS:
        op.execute(sql)


def _supprimer_fts() -> None:
    for nom in _TRIGGERS_FTS:
        op.execute(f"DROP TRIGGER IF EXISTS {nom}")
    for nom in _TABLES_FTS:
        op.execute(f"DROP TABLE IF EXISTS {nom}")


def upgrade() -> None:
    _creer_tables()
    _creer_fts()


def _creer_tables() -> None:
    op.create_table(
        "etiquette",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("libelle", sa.String(length=80), nullable=False),
        sa.Column("couleur", sa.String(length=20), nullable=False),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("cree_par", sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("libelle", name="uq_etiquette_libelle"),
    )
    op.create_table(
        "fonds",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cote", sa.String(length=64), nullable=False),
        sa.Column("titre", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("description_publique", sa.Text(), nullable=True),
        sa.Column("description_interne", sa.Text(), nullable=True),
        sa.Column("personnalite_associee", sa.String(length=255), nullable=True),
        sa.Column("responsable_archives", sa.String(length=255), nullable=True),
        sa.Column("date_debut", sa.String(length=64), nullable=True),
        sa.Column("date_fin", sa.String(length=64), nullable=True),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("cree_par", sa.Text(), nullable=True),
        sa.Column("modifie_le", sa.DateTime(), nullable=True),
        sa.Column("modifie_par", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("cote"),
    )
    with op.batch_alter_table("fonds", schema=None) as batch_op:
        batch_op.create_index("ix_fonds_cote", ["cote"], unique=False)
        batch_op.create_index("ix_fonds_titre", ["titre"], unique=False)

    op.create_table(
        "operation_entite",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("type_entite", sa.String(length=20), nullable=False),
        sa.Column("entite_id", sa.Integer(), nullable=True),
        sa.Column("cote", sa.Text(), nullable=True),
        sa.Column("fonds_cote", sa.Text(), nullable=True),
        sa.Column("titre", sa.Text(), nullable=True),
        sa.Column("snapshot_json", sa.Text(), nullable=True),
        sa.Column("cascade_resume", sa.Text(), nullable=True),
        sa.Column(
            "execute_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("execute_par", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("operation_entite", schema=None) as batch_op:
        batch_op.create_index("ix_op_entite_date", ["execute_le"], unique=False)
        batch_op.create_index("ix_op_entite_type", ["type_entite"], unique=False)

    op.create_table(
        "operation_push_nakala",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(length=36), nullable=False),
        sa.Column("type_operation", sa.String(length=30), nullable=False),
        sa.Column("cote_item", sa.Text(), nullable=False),
        sa.Column("fonds_cote", sa.Text(), nullable=True),
        sa.Column("doi", sa.Text(), nullable=False),
        sa.Column("snapshot_avant", sa.Text(), nullable=True),
        sa.Column("snapshot_apres", sa.Text(), nullable=True),
        sa.Column("sha1s_uploades", sa.Text(), nullable=True),
        sa.Column("sha1s_retires", sa.Text(), nullable=True),
        sa.Column(
            "execute_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("execute_par", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("operation_push_nakala", schema=None) as batch_op:
        batch_op.create_index("ix_op_push_nakala_batch", ["batch_id"], unique=False)
        batch_op.create_index("ix_op_push_nakala_date", ["execute_le"], unique=False)
        batch_op.create_index("ix_op_push_nakala_doi", ["doi"], unique=False)

    op.create_table(
        "profil_import",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nom", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("chemin_yaml", sa.Text(), nullable=False),
        sa.Column("contenu", sa.JSON(), nullable=True),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("modifie_le", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nom"),
    )
    op.create_table(
        "source_externe",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("libelle", sa.String(length=200), nullable=False),
        sa.Column("type_api", sa.String(length=20), nullable=False),
        sa.Column("url_base", sa.Text(), nullable=False),
        sa.Column("ttl_cache_heures", sa.Integer(), nullable=False),
        sa.Column("actif", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_table(
        "utilisateur",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nom", sa.String(length=255), nullable=False),
        sa.Column("actif", sa.Boolean(), nullable=False),
        sa.Column("peut_editer", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nom", name="uq_utilisateur_nom"),
    )
    op.create_table(
        "vocabulaire",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=80), nullable=False),
        sa.Column("libelle", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("description_interne", sa.Text(), nullable=True),
        sa.Column("uri_base", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_table(
        "collaborateur_fonds",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fonds_id", sa.Integer(), nullable=False),
        sa.Column("nom", sa.String(length=255), nullable=False),
        sa.Column("roles", sa.JSON(), nullable=False),
        sa.Column("periode", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "modifie_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["fonds_id"], ["fonds.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("collaborateur_fonds", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_collaborateur_fonds_fonds_id"), ["fonds_id"], unique=False
        )

    op.create_table(
        "collection",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cote", sa.String(length=64), nullable=False),
        sa.Column("titre", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("description_publique", sa.Text(), nullable=True),
        sa.Column("description_interne", sa.Text(), nullable=True),
        sa.Column("type_collection", sa.String(length=20), nullable=False),
        sa.Column("fonds_id", sa.Integer(), nullable=True),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("phase", sa.String(length=20), nullable=False),
        sa.Column("doi_nakala", sa.Text(), nullable=True),
        sa.Column("personnalite_associee", sa.String(length=255), nullable=True),
        sa.Column("responsable_archives", sa.String(length=255), nullable=True),
        sa.Column("profil_import_id", sa.Integer(), nullable=True),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("cree_par", sa.Text(), nullable=True),
        sa.Column("modifie_le", sa.DateTime(), nullable=True),
        sa.Column("modifie_par", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "(type_collection = 'libre') OR (fonds_id IS NOT NULL)",
            name="ck_collection_miroir_a_fonds",
        ),
        sa.CheckConstraint(
            "parent_id IS NULL OR parent_id <> id", name="ck_collection_parent_pas_soi"
        ),
        sa.ForeignKeyConstraint(["fonds_id"], ["fonds.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["parent_id"], ["collection.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["profil_import_id"],
            ["profil_import.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("doi_nakala", name="uq_collection_doi_nakala"),
    )
    with op.batch_alter_table("collection", schema=None) as batch_op:
        batch_op.create_index("ix_collection_cote", ["cote"], unique=False)
        batch_op.create_index("ix_collection_doi_nakala", ["doi_nakala"], unique=False)
        batch_op.create_index(
            "ix_collection_fonds_cote", ["fonds_id", "cote"], unique=True
        )
        batch_op.create_index("ix_collection_fonds_id", ["fonds_id"], unique=False)
        batch_op.create_index("ix_collection_parent_id", ["parent_id"], unique=False)
        batch_op.create_index("ix_collection_titre", ["titre"], unique=False)

    op.create_table(
        "item",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fonds_id", sa.Integer(), nullable=False),
        sa.Column("cote", sa.String(length=128), nullable=False),
        sa.Column("numero", sa.String(length=50), nullable=True),
        sa.Column("numero_tri", sa.Integer(), nullable=True),
        sa.Column("titre", sa.Text(), nullable=True),
        sa.Column("date", sa.String(length=50), nullable=True),
        sa.Column("annee", sa.Integer(), nullable=True),
        sa.Column("type_coar", sa.String(length=200), nullable=True),
        sa.Column("langue", sa.String(length=10), nullable=True),
        sa.Column("doi_nakala", sa.Text(), nullable=True),
        sa.Column("doi_collection_nakala", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("metadonnees", sa.JSON(), nullable=True),
        sa.Column("etat_catalogage", sa.String(length=30), nullable=False),
        sa.Column("notes_internes", sa.Text(), nullable=True),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("cree_par", sa.Text(), nullable=True),
        sa.Column("modifie_le", sa.DateTime(), nullable=True),
        sa.Column("modifie_par", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "etat_catalogage IN ('brouillon', 'a_verifier', 'verifie', 'valide', 'a_corriger')",
            name="ck_item_etat_catalogage",
        ),
        sa.ForeignKeyConstraint(["fonds_id"], ["fonds.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("doi_nakala", name="uq_item_doi_nakala"),
        sa.UniqueConstraint("fonds_id", "cote", name="uq_item_fonds_cote"),
    )
    with op.batch_alter_table("item", schema=None) as batch_op:
        batch_op.create_index("ix_item_annee", ["annee"], unique=False)
        batch_op.create_index(
            "ix_item_doi_collection_nakala", ["doi_collection_nakala"], unique=False
        )
        batch_op.create_index("ix_item_doi_nakala", ["doi_nakala"], unique=False)
        batch_op.create_index("ix_item_etat", ["etat_catalogage"], unique=False)
        batch_op.create_index("ix_item_fonds_id", ["fonds_id"], unique=False)

    op.create_table(
        "ressource_externe",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.Integer(), nullable=False),
        sa.Column("identifiant_externe", sa.String(length=300), nullable=False),
        sa.Column("type", sa.String(length=30), nullable=True),
        sa.Column("titre", sa.Text(), nullable=True),
        sa.Column("auteurs", sa.JSON(), nullable=True),
        sa.Column("date", sa.String(length=50), nullable=True),
        sa.Column("metadonnees_brutes", sa.JSON(), nullable=True),
        sa.Column("manifeste_iiif", sa.Text(), nullable=True),
        sa.Column(
            "recupere_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("statut", sa.String(length=20), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["source_externe.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "source_id", "identifiant_externe", name="uq_ressource_source_ident"
        ),
    )
    op.create_table(
        "session_import",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utilisateur", sa.Text(), nullable=False),
        sa.Column("etape", sa.String(length=20), nullable=False),
        sa.Column("chemin_tableur", sa.Text(), nullable=True),
        sa.Column("nom_tableur_original", sa.String(length=500), nullable=True),
        sa.Column("feuille", sa.String(length=200), nullable=True),
        sa.Column("colonnes_detectees", sa.JSON(), nullable=True),
        sa.Column("colonnes_echantillon", sa.JSON(), nullable=True),
        sa.Column("fonds_data", sa.JSON(), nullable=True),
        sa.Column("collection_miroir_data", sa.JSON(), nullable=True),
        sa.Column("mappings", sa.JSON(), nullable=True),
        sa.Column("granularite", sa.String(length=20), nullable=False),
        sa.Column("configuration_fichiers", sa.JSON(), nullable=True),
        sa.Column("fonds_cree_id", sa.Integer(), nullable=True),
        sa.Column("statut", sa.String(length=20), nullable=False),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("modifie_le", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "etape IN ('tableur', 'fonds', 'mapping', 'fichiers', 'apercu')",
            name="ck_session_import_etape",
        ),
        sa.CheckConstraint(
            "granularite IN ('item', 'fichier')", name="ck_session_import_granularite"
        ),
        sa.CheckConstraint(
            "statut IN ('en_cours', 'validee', 'abandonnee')",
            name="ck_session_import_statut",
        ),
        sa.ForeignKeyConstraint(["fonds_cree_id"], ["fonds.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("session_import", schema=None) as batch_op:
        batch_op.create_index("ix_session_import_statut", ["statut"], unique=False)
        batch_op.create_index(
            "ix_session_import_utilisateur", ["utilisateur"], unique=False
        )

    op.create_table(
        "valeur_controlee",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("vocabulaire_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=120), nullable=False),
        sa.Column("libelle", sa.String(length=300), nullable=False),
        sa.Column("uri", sa.Text(), nullable=True),
        sa.Column("description_interne", sa.Text(), nullable=True),
        sa.Column("parent_id", sa.Integer(), nullable=True),
        sa.Column("ordre", sa.Integer(), nullable=True),
        sa.Column("actif", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["valeur_controlee.id"],
        ),
        sa.ForeignKeyConstraint(
            ["vocabulaire_id"],
            ["vocabulaire.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("vocabulaire_id", "code", name="uq_valeur_vocab_code"),
    )
    op.create_table(
        "vocabulaire_fonds",
        sa.Column("vocabulaire_id", sa.Integer(), nullable=False),
        sa.Column("fonds_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["fonds_id"], ["fonds.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["vocabulaire_id"], ["vocabulaire.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("vocabulaire_id", "fonds_id"),
    )
    op.create_table(
        "champ_personnalise",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=True),
        sa.Column("cle", sa.String(length=80), nullable=False),
        sa.Column("libelle", sa.String(length=200), nullable=False),
        sa.Column("type", sa.String(length=30), nullable=False),
        sa.Column("obligatoire", sa.Boolean(), nullable=False),
        sa.Column("valeurs_controlees_id", sa.Integer(), nullable=True),
        sa.Column("ordre", sa.Integer(), nullable=False),
        sa.Column("aide", sa.Text(), nullable=True),
        sa.Column("description_interne", sa.Text(), nullable=True),
        sa.Column("actif", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["collection_id"],
            ["collection.id"],
        ),
        sa.ForeignKeyConstraint(
            ["valeurs_controlees_id"],
            ["vocabulaire.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("collection_id", "cle", name="uq_champ_collection_cle"),
    )
    op.create_table(
        "collaborateur_collection",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=False),
        sa.Column("nom", sa.String(length=255), nullable=False),
        sa.Column("roles", sa.JSON(), nullable=False),
        sa.Column("periode", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column(
            "modifie_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["collection_id"], ["collection.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("collaborateur_collection", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_collaborateur_collection_collection_id"),
            ["collection_id"],
            unique=False,
        )

    op.create_table(
        "fichier",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("racine", sa.String(length=100), nullable=True),
        sa.Column("chemin_relatif", sa.Text(), nullable=True),
        sa.Column("nom_fichier", sa.String(length=500), nullable=False),
        sa.Column("apercu_chemin", sa.Text(), nullable=True),
        sa.Column("vignette_chemin", sa.Text(), nullable=True),
        sa.Column("dzi_chemin", sa.Text(), nullable=True),
        sa.Column("iiif_url_nakala", sa.Text(), nullable=True),
        sa.Column("hash_sha256", sa.String(length=64), nullable=True),
        sa.Column("sha1_nakala", sa.String(length=40), nullable=True),
        sa.Column("taille_octets", sa.Integer(), nullable=True),
        sa.Column("format", sa.String(length=20), nullable=True),
        sa.Column("largeur_px", sa.Integer(), nullable=True),
        sa.Column("hauteur_px", sa.Integer(), nullable=True),
        sa.Column("ordre", sa.Integer(), nullable=False),
        sa.Column("type_page", sa.String(length=30), nullable=False),
        sa.Column("folio", sa.String(length=20), nullable=True),
        sa.Column("etat", sa.String(length=20), nullable=False),
        sa.Column("derive_genere", sa.Boolean(), nullable=False),
        sa.Column("notes_techniques", sa.Text(), nullable=True),
        sa.Column("description_externe", sa.Text(), nullable=True),
        sa.Column("metadonnees", sa.JSON(), nullable=True),
        sa.Column(
            "ajoute_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("ajoute_par", sa.Text(), nullable=True),
        sa.Column("modifie_le", sa.DateTime(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "chemin_relatif IS NOT NULL OR iiif_url_nakala IS NOT NULL",
            name="ck_fichier_source_au_moins_une",
        ),
        sa.ForeignKeyConstraint(["item_id"], ["item.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("item_id", "ordre", name="uq_fichier_item_ordre"),
        sa.UniqueConstraint("racine", "chemin_relatif", name="uq_fichier_chemin"),
    )
    with op.batch_alter_table("fichier", schema=None) as batch_op:
        batch_op.create_index("ix_fichier_etat", ["etat"], unique=False)
        batch_op.create_index("ix_fichier_hash", ["hash_sha256"], unique=False)
        batch_op.create_index("ix_fichier_item", ["item_id"], unique=False)
        batch_op.create_index("ix_fichier_nom", ["nom_fichier"], unique=False)
        batch_op.create_index("ix_fichier_sha1_nakala", ["sha1_nakala"], unique=False)

    op.create_table(
        "item_collection",
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=False),
        sa.Column(
            "ajoute_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("ajoute_par", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(
            ["collection_id"], ["collection.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["item_id"], ["item.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("item_id", "collection_id"),
    )
    op.create_table(
        "item_etiquette",
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("etiquette_id", sa.Integer(), nullable=False),
        sa.Column(
            "ajoute_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("ajoute_par", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["etiquette_id"], ["etiquette.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["item_id"], ["item.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("item_id", "etiquette_id"),
    )
    with op.batch_alter_table("item_etiquette", schema=None) as batch_op:
        batch_op.create_index(
            "ix_item_etiquette_etiquette", ["etiquette_id"], unique=False
        )

    op.create_table(
        "lien_externe_item",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("ressource_externe_id", sa.Integer(), nullable=False),
        sa.Column("type_relation", sa.String(length=30), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("cree_par", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["item.id"],
        ),
        sa.ForeignKeyConstraint(
            ["ressource_externe_id"],
            ["ressource_externe.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "item_id",
            "ressource_externe_id",
            "type_relation",
            name="uq_lien_item_ressource_type",
        ),
    )
    op.create_table(
        "modification_item",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("champ", sa.String(length=120), nullable=False),
        sa.Column("valeur_avant", sa.Text(), nullable=True),
        sa.Column("valeur_apres", sa.Text(), nullable=True),
        sa.Column(
            "modifie_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("modifie_par", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["item.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("modification_item", schema=None) as batch_op:
        batch_op.create_index("ix_mod_date", ["modifie_le"], unique=False)
        batch_op.create_index("ix_mod_item", ["item_id"], unique=False)

    op.create_table(
        "operation_import",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(length=36), nullable=False),
        sa.Column("profil_chemin", sa.Text(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=True),
        sa.Column("items_crees", sa.Integer(), nullable=False),
        sa.Column("items_mis_a_jour", sa.Integer(), nullable=False),
        sa.Column("items_inchanges", sa.Integer(), nullable=False),
        sa.Column("fichiers_ajoutes", sa.Integer(), nullable=False),
        sa.Column(
            "execute_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("execute_par", sa.Text(), nullable=True),
        sa.Column("rapport_json", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["collection_id"],
            ["collection.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id", name="uq_op_import_batch_id"),
    )
    with op.batch_alter_table("operation_import", schema=None) as batch_op:
        batch_op.create_index("ix_op_import_batch", ["batch_id"], unique=False)

    op.create_table(
        "preferences_affichage",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("utilisateur", sa.Text(), nullable=False),
        sa.Column("collection_id", sa.Integer(), nullable=True),
        sa.Column("vue", sa.String(length=40), nullable=False),
        sa.Column("colonnes_ordonnees", sa.JSON(), nullable=False),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("modifie_le", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["collection_id"], ["collection.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "utilisateur", "collection_id", "vue", name="uq_preferences_affichage"
        ),
    )
    with op.batch_alter_table("preferences_affichage", schema=None) as batch_op:
        batch_op.create_index(
            "ix_preferences_collection", ["collection_id"], unique=False
        )
        batch_op.create_index(
            "ix_preferences_utilisateur", ["utilisateur"], unique=False
        )

    op.create_table(
        "annotation_region",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fichier_id", sa.Integer(), nullable=False),
        sa.Column("selecteur", sa.Text(), nullable=False),
        sa.Column("selecteur_type", sa.String(length=16), nullable=False),
        sa.Column("corps", sa.JSON(), nullable=False),
        sa.Column("motivation", sa.String(length=32), nullable=False),
        sa.Column(
            "cree_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("cree_par", sa.Text(), nullable=True),
        sa.Column("modifie_le", sa.DateTime(), nullable=True),
        sa.Column("modifie_par", sa.Text(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["fichier_id"], ["fichier.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("annotation_region", schema=None) as batch_op:
        batch_op.create_index(
            "ix_annotation_region_fichier_cree", ["fichier_id", "cree_le"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_annotation_region_fichier_id"), ["fichier_id"], unique=False
        )

    op.create_table(
        "operation_fichier",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.String(length=36), nullable=False),
        sa.Column("fichier_id", sa.Integer(), nullable=True),
        sa.Column("type_operation", sa.String(length=20), nullable=False),
        sa.Column("racine_avant", sa.String(length=100), nullable=True),
        sa.Column("chemin_avant", sa.Text(), nullable=True),
        sa.Column("racine_apres", sa.String(length=100), nullable=True),
        sa.Column("chemin_apres", sa.Text(), nullable=True),
        sa.Column("hash_avant", sa.String(length=64), nullable=True),
        sa.Column("hash_apres", sa.String(length=64), nullable=True),
        sa.Column("statut", sa.String(length=20), nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column(
            "execute_le",
            sa.DateTime(),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("execute_par", sa.Text(), nullable=True),
        sa.Column("annule_par_batch_id", sa.String(length=36), nullable=True),
        sa.ForeignKeyConstraint(
            ["fichier_id"],
            ["fichier.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("operation_fichier", schema=None) as batch_op:
        batch_op.create_index("ix_op_batch", ["batch_id"], unique=False)
        batch_op.create_index("ix_op_date", ["execute_le"], unique=False)
        batch_op.create_index("ix_op_fichier", ["fichier_id"], unique=False)


def downgrade() -> None:
    _supprimer_fts()
    with op.batch_alter_table("operation_fichier", schema=None) as batch_op:
        batch_op.drop_index("ix_op_fichier")
        batch_op.drop_index("ix_op_date")
        batch_op.drop_index("ix_op_batch")

    op.drop_table("operation_fichier")
    with op.batch_alter_table("annotation_region", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_annotation_region_fichier_id"))
        batch_op.drop_index("ix_annotation_region_fichier_cree")

    op.drop_table("annotation_region")
    with op.batch_alter_table("preferences_affichage", schema=None) as batch_op:
        batch_op.drop_index("ix_preferences_utilisateur")
        batch_op.drop_index("ix_preferences_collection")

    op.drop_table("preferences_affichage")
    with op.batch_alter_table("operation_import", schema=None) as batch_op:
        batch_op.drop_index("ix_op_import_batch")

    op.drop_table("operation_import")
    with op.batch_alter_table("modification_item", schema=None) as batch_op:
        batch_op.drop_index("ix_mod_item")
        batch_op.drop_index("ix_mod_date")

    op.drop_table("modification_item")
    op.drop_table("lien_externe_item")
    with op.batch_alter_table("item_etiquette", schema=None) as batch_op:
        batch_op.drop_index("ix_item_etiquette_etiquette")

    op.drop_table("item_etiquette")
    op.drop_table("item_collection")
    with op.batch_alter_table("fichier", schema=None) as batch_op:
        batch_op.drop_index("ix_fichier_sha1_nakala")
        batch_op.drop_index("ix_fichier_nom")
        batch_op.drop_index("ix_fichier_item")
        batch_op.drop_index("ix_fichier_hash")
        batch_op.drop_index("ix_fichier_etat")

    op.drop_table("fichier")
    with op.batch_alter_table("collaborateur_collection", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_collaborateur_collection_collection_id"))

    op.drop_table("collaborateur_collection")
    op.drop_table("champ_personnalise")
    op.drop_table("vocabulaire_fonds")
    op.drop_table("valeur_controlee")
    with op.batch_alter_table("session_import", schema=None) as batch_op:
        batch_op.drop_index("ix_session_import_utilisateur")
        batch_op.drop_index("ix_session_import_statut")

    op.drop_table("session_import")
    op.drop_table("ressource_externe")
    with op.batch_alter_table("item", schema=None) as batch_op:
        batch_op.drop_index("ix_item_fonds_id")
        batch_op.drop_index("ix_item_etat")
        batch_op.drop_index("ix_item_doi_nakala")
        batch_op.drop_index("ix_item_doi_collection_nakala")
        batch_op.drop_index("ix_item_annee")

    op.drop_table("item")
    with op.batch_alter_table("collection", schema=None) as batch_op:
        batch_op.drop_index("ix_collection_titre")
        batch_op.drop_index("ix_collection_parent_id")
        batch_op.drop_index("ix_collection_fonds_id")
        batch_op.drop_index("ix_collection_fonds_cote")
        batch_op.drop_index("ix_collection_doi_nakala")
        batch_op.drop_index("ix_collection_cote")

    op.drop_table("collection")
    with op.batch_alter_table("collaborateur_fonds", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_collaborateur_fonds_fonds_id"))

    op.drop_table("collaborateur_fonds")
    op.drop_table("vocabulaire")
    op.drop_table("utilisateur")
    op.drop_table("source_externe")
    op.drop_table("profil_import")
    with op.batch_alter_table("operation_push_nakala", schema=None) as batch_op:
        batch_op.drop_index("ix_op_push_nakala_doi")
        batch_op.drop_index("ix_op_push_nakala_date")
        batch_op.drop_index("ix_op_push_nakala_batch")

    op.drop_table("operation_push_nakala")
    with op.batch_alter_table("operation_entite", schema=None) as batch_op:
        batch_op.drop_index("ix_op_entite_type")
        batch_op.drop_index("ix_op_entite_date")

    op.drop_table("operation_entite")
    with op.batch_alter_table("fonds", schema=None) as batch_op:
        batch_op.drop_index("ix_fonds_titre")
        batch_op.drop_index("ix_fonds_cote")

    op.drop_table("fonds")
    op.drop_table("etiquette")
