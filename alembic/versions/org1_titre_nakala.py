"""Titre Nakala d'une collection (ORG-1).

`collection.titre_nakala`, facultatif : vide, le titre envoyé à Nakala se
calcule depuis l'arbre (« Fonds / Série – Sous-série ») et suit les
renommages ; rempli, il est envoyé tel quel (structure-projet.md § 3,
décidé le 2026-12-15).

`ALTER TABLE ADD/DROP COLUMN` direct, sans `batch_alter_table` : la table
n'est pas recopiée, les triggers FTS de `collection` restent en place (la
colonne n'est pas indexée). DROP COLUMN demande SQLite 3.35 ou plus.

Revision ID: org1_titre_nakala
Revises: depart_ref4
Create Date: 2026-12-15
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "org1_titre_nakala"
down_revision: Union[str, None] = "depart_ref4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _a_la_colonne() -> bool:
    colonnes = sa.inspect(op.get_bind()).get_columns("collection")
    return any(c["name"] == "titre_nakala" for c in colonnes)


def upgrade() -> None:
    if not _a_la_colonne():
        op.add_column("collection", sa.Column("titre_nakala", sa.String(length=500)))


def downgrade() -> None:
    if _a_la_colonne():
        op.drop_column("collection", "titre_nakala")
