"""Ordre des pages tenu dans ColleC (ORD-1).

- `item.ordre_local_le`, facultatif : posé quand ColleC remet les pages d'un
  item dans l'ordre ; la mise à jour depuis Nakala n'impose plus alors
  l'ordre de Nakala.
- `lot_ordre` : une remise en ordre confirmée, annulable en bloc (ordre
  d'avant et d'après de chaque item, en ids de fichiers).

`ALTER TABLE ADD/DROP COLUMN` direct sur `item`, sans `batch_alter_table` :
pas de reconstruction de la table, donc ni triggers FTS à encadrer ni
cascade à craindre. DROP COLUMN demande SQLite 3.35 ou plus.

Revision ID: ord1_ordre_pages
Revises: tra1_ordre_zone
Create Date: 2026-12-17
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "ord1_ordre_pages"
down_revision: Union[str, None] = "tra1_ordre_zone"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspecteur() -> sa.engine.reflection.Inspector:
    return sa.inspect(op.get_bind())


def _a_la_colonne() -> bool:
    colonnes = _inspecteur().get_columns("item")
    return any(c["name"] == "ordre_local_le" for c in colonnes)


def upgrade() -> None:
    if not _a_la_colonne():
        op.execute("ALTER TABLE item ADD COLUMN ordre_local_le DATETIME")
    if not _inspecteur().has_table("lot_ordre"):
        op.create_table(
            "lot_ordre",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("portee", sa.Text(), nullable=False),
            sa.Column("donnees", sa.JSON(), nullable=False),
            sa.Column(
                "cree_le", sa.DateTime(), nullable=False, server_default=sa.func.now()
            ),
            sa.Column("cree_par", sa.Text()),
            sa.Column("annule_le", sa.DateTime()),
            sa.Column("annule_par", sa.Text()),
        )
        op.create_index("ix_lot_ordre_cree_le", "lot_ordre", ["cree_le"])


def downgrade() -> None:
    if _inspecteur().has_table("lot_ordre"):
        op.drop_index("ix_lot_ordre_cree_le", table_name="lot_ordre")
        op.drop_table("lot_ordre")
    if _a_la_colonne():
        op.execute("ALTER TABLE item DROP COLUMN ordre_local_le")
