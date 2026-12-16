"""Droits Nakala d'une collection (ORG-1).

`collection.nakala_modifiable`, facultatif : vrai si la clé Nakala peut
modifier la collection, faux sinon (collection d'un autre déposant : ColleC
n'y corrige pas le titre et n'y range ni n'en retire aucune donnée) ; vide
pour une collection non liée ou dont on ne sait rien (traitée comme
modifiable). Posé au rapatriement (drapeaux de `GET /collections/{id}`) et à
la création par ColleC. Ranger une donnée dépend des droits sur la
collection, pas sur la donnée (sonde
`scripts/explorer_rattachement_tiers_nakala.py`, 2026-12-16).

`ALTER TABLE ADD/DROP COLUMN` direct : la table n'est pas recopiée, ses
triggers FTS restent en place. DROP COLUMN demande SQLite 3.35 ou plus.

Revision ID: org1_collection_nakala_modifiable
Revises: org1_nakala_modifiable
Create Date: 2026-12-16
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "org1_collection_nakala_modifiable"
down_revision: Union[str, None] = "org1_nakala_modifiable"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _a_la_colonne() -> bool:
    colonnes = sa.inspect(op.get_bind()).get_columns("collection")
    return any(c["name"] == "nakala_modifiable" for c in colonnes)


def upgrade() -> None:
    if not _a_la_colonne():
        op.add_column("collection", sa.Column("nakala_modifiable", sa.Boolean()))


def downgrade() -> None:
    if _a_la_colonne():
        op.drop_column("collection", "nakala_modifiable")
