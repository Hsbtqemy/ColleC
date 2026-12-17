"""Ordre des zones de transcription (TRA-1, lot 5 « Mode transcription »).

`annotation_region.ordre`, facultatif : le rang d'une zone de transcription
(motivation `supplementing`) dans l'ordre de lecture de sa page, celui de
`Tab` et de la recomposition du texte. Calculé à la création d'après la
position, corrigé à la main ensuite. Les autres annotations le laissent vide.

`ALTER TABLE ADD/DROP COLUMN` direct, sans `batch_alter_table` : recopier
`annotation_region` sous `foreign_keys=ON` délierait en cascade ses
emplacements (même raison que `tra1_page_annotation`). DROP COLUMN demande
SQLite 3.35 ou plus.

Revision ID: tra1_ordre_zone
Revises: tra1_page_annotation
Create Date: 2026-12-17
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "tra1_ordre_zone"
down_revision: Union[str, None] = "tra1_page_annotation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _a_la_colonne() -> bool:
    colonnes = sa.inspect(op.get_bind()).get_columns("annotation_region")
    return any(c["name"] == "ordre" for c in colonnes)


def upgrade() -> None:
    if not _a_la_colonne():
        op.execute("ALTER TABLE annotation_region ADD COLUMN ordre INTEGER")


def downgrade() -> None:
    if _a_la_colonne():
        op.execute("ALTER TABLE annotation_region DROP COLUMN ordre")
