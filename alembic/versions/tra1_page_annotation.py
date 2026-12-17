"""Page d'une annotation (TRA-1, lot 3 bis « Pages de PDF et cache »).

`annotation_region.page`, 1 par défaut : la page du fichier que vise la zone.
Une image n'a qu'une page ; une page de PDF sans image reçoit désormais des
zones, en pixels de référence de la page (300 dpi, cadrage § 3).

`ALTER TABLE ADD/DROP COLUMN` direct, sans `batch_alter_table` : recopier
`annotation_region` sous `foreign_keys=ON` délierait en cascade ses
emplacements. Les annotations existantes prennent la page 1, la seule qu'elles
pouvaient viser. DROP COLUMN demande SQLite 3.35 ou plus.

Revision ID: tra1_page_annotation
Revises: tra1_partie_de
Create Date: 2026-12-17
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "tra1_page_annotation"
down_revision: Union[str, None] = "tra1_partie_de"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _a_la_colonne() -> bool:
    colonnes = sa.inspect(op.get_bind()).get_columns("annotation_region")
    return any(c["name"] == "page" for c in colonnes)


def upgrade() -> None:
    if not _a_la_colonne():
        op.execute(
            "ALTER TABLE annotation_region ADD COLUMN page INTEGER NOT NULL DEFAULT 1"
        )


def downgrade() -> None:
    if _a_la_colonne():
        op.execute("ALTER TABLE annotation_region DROP COLUMN page")
