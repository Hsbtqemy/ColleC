"""Texte des pages et rôle des fichiers (TRA-1, lot Texte).

- `fichier.role` (`page`, `document`, `annexe`), déduit du nom pour les
  fichiers existants : une image est une page, un PDF un document, le reste
  une annexe (`deduire_role`, réimplémenté ici sans import applicatif).
- `page_fichier` : la page d'un fichier et son texte (cadrage § 3).
- `page_fts` et ses triggers : copie figée de `archives_tool.db`
  (`_SQL_TABLE_PAGE_FTS`, `_SQL_TRIGGERS_PAGE_FTS`) ; si le schéma de l'index
  change, modifier les deux et ajouter une migration.

`ALTER TABLE ADD/DROP COLUMN` direct sur `fichier`, qui n'a pas de trigger
FTS. DROP COLUMN demande SQLite 3.35 ou plus.

Revision ID: tra1_texte
Revises: org1_import_cible
Create Date: 2026-12-16
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "tra1_texte"
down_revision: Union[str, None] = "org1_import_cible"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_EXTENSIONS_IMAGE = {"jpg", "jpeg", "png", "tif", "tiff", "gif", "webp", "bmp", "jp2"}

_TRIGGERS = ("page_fts_insert", "page_fts_delete", "page_fts_update")

_SQL_PAGE_FTS = [
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS page_fts USING fts5(
        texte,
        tokenize='unicode61 remove_diacritics 2'
    )
    """,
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


def _role(nom: str | None) -> str:
    if not nom or "." not in nom:
        return "page"
    ext = nom.rsplit(".", 1)[-1].lower()
    if ext in _EXTENSIONS_IMAGE:
        return "page"
    return "document" if ext == "pdf" else "annexe"


def _a_la_colonne_role() -> bool:
    colonnes = sa.inspect(op.get_bind()).get_columns("fichier")
    return any(c["name"] == "role" for c in colonnes)


def _a_la_table(nom: str) -> bool:
    return nom in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    bind = op.get_bind()
    if not _a_la_colonne_role():
        op.add_column(
            "fichier",
            sa.Column(
                "role", sa.String(length=20), nullable=False, server_default="page"
            ),
        )
        lignes = bind.execute(sa.text("SELECT id, nom_fichier FROM fichier")).all()
        for id_, nom in lignes:
            role = _role(nom)
            if role != "page":
                bind.execute(
                    sa.text("UPDATE fichier SET role = :r WHERE id = :i"),
                    {"r": role, "i": id_},
                )
    if not _a_la_table("page_fichier"):
        op.create_table(
            "page_fichier",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column(
                "fichier_id",
                sa.Integer(),
                sa.ForeignKey("fichier.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("numero", sa.Integer(), nullable=False),
            sa.Column("largeur_px", sa.Integer()),
            sa.Column("hauteur_px", sa.Integer()),
            sa.Column("texte", sa.Text()),
            sa.Column("texte_source", sa.String(length=30)),
            sa.Column("texte_moteur", sa.Text()),
            sa.Column("texte_touche", sa.Boolean(), nullable=False),
            sa.Column("verrouillee_le", sa.DateTime()),
            sa.Column("verrouillee_par", sa.Text()),
            sa.Column(
                "cree_le", sa.DateTime(), nullable=False, server_default=sa.func.now()
            ),
            sa.Column("cree_par", sa.Text()),
            sa.Column("modifie_le", sa.DateTime()),
            sa.Column("modifie_par", sa.Text()),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.UniqueConstraint("fichier_id", "numero", name="uq_page_fichier_numero"),
            sa.CheckConstraint("numero >= 1", name="ck_page_fichier_numero_positif"),
        )
    for trigger in _TRIGGERS:
        bind.execute(sa.text(f"DROP TRIGGER IF EXISTS {trigger}"))
    for sql in _SQL_PAGE_FTS:
        bind.execute(sa.text(sql))


def downgrade() -> None:
    bind = op.get_bind()
    for trigger in _TRIGGERS:
        bind.execute(sa.text(f"DROP TRIGGER IF EXISTS {trigger}"))
    bind.execute(sa.text("DROP TABLE IF EXISTS page_fts"))
    if _a_la_table("page_fichier"):
        op.drop_table("page_fichier")
    if _a_la_colonne_role():
        op.drop_column("fichier", "role")
