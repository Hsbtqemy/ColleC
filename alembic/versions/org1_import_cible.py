"""Cible d'une session d'import (ORG-1).

`session_import.cible_data` (JSON, facultatif) : le fonds existant visé
(`fonds_existant`) et la collection cible (`collection_cible` : cote,
titre, parent). Vide : l'assistant crée un nouveau fonds depuis
`fonds_data`, comme avant.

`ALTER TABLE ADD/DROP COLUMN` direct : `session_import` n'a pas de
triggers FTS. DROP COLUMN demande SQLite 3.35 ou plus.

Revision ID: org1_import_cible
Revises: org1_collection_nakala_modifiable
Create Date: 2026-12-16
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "org1_import_cible"
down_revision: Union[str, None] = "org1_collection_nakala_modifiable"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _a_la_colonne() -> bool:
    colonnes = sa.inspect(op.get_bind()).get_columns("session_import")
    return any(c["name"] == "cible_data" for c in colonnes)


def upgrade() -> None:
    if not _a_la_colonne():
        op.add_column("session_import", sa.Column("cible_data", sa.JSON()))


def downgrade() -> None:
    if _a_la_colonne():
        op.drop_column("session_import", "cible_data")
