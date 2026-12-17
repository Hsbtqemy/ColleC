"""Pièce parente (TRA-1, lot 2 bis « Parcourir et compléter l'index »).

`piece.partie_de_id`, facultatif : la pièce dont celle-ci fait partie (un
dessin dans un article, les photos d'un entretien), dans le même item. Décidé
le 2026-12-17 après la saisie de pièces composées de Por Favor (note de
cadrage § 11 et § 12) : les participations restent sur la pièce.

`ALTER TABLE ADD/DROP COLUMN` direct, sans `batch_alter_table` : recopier
`piece` sous `foreign_keys=ON` effacerait en cascade ses emplacements et ses
participations. La clé étrangère vers `piece` (ON DELETE SET NULL) est
déclarée avec la colonne, ce que SQLite accepte pour une colonne nulle par
défaut ; DROP COLUMN demande SQLite 3.35 ou plus.

Revision ID: tra1_partie_de
Revises: tra1_index
Create Date: 2026-12-17
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "tra1_partie_de"
down_revision: Union[str, None] = "tra1_index"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INDEX = "ix_piece_partie_de_id"


def _a_la_colonne() -> bool:
    colonnes = sa.inspect(op.get_bind()).get_columns("piece")
    return any(c["name"] == "partie_de_id" for c in colonnes)


def _a_l_index() -> bool:
    return any(
        i["name"] == _INDEX for i in sa.inspect(op.get_bind()).get_indexes("piece")
    )


def upgrade() -> None:
    if not _a_la_colonne():
        op.execute(
            "ALTER TABLE piece ADD COLUMN partie_de_id INTEGER "
            "REFERENCES piece (id) ON DELETE SET NULL"
        )
    if not _a_l_index():
        op.create_index(_INDEX, "piece", ["partie_de_id"])


def downgrade() -> None:
    if _a_l_index():
        op.drop_index(_INDEX, table_name="piece")
    if _a_la_colonne():
        op.execute("ALTER TABLE piece DROP COLUMN partie_de_id")
