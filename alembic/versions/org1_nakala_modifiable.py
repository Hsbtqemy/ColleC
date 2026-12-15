"""Droits Nakala d'un item (ORG-1).

`item.nakala_modifiable`, facultatif : vrai si la clé Nakala peut modifier
la donnée de l'item, faux sinon (couche Nakala en lecture seule : ni
édition des métadonnées Nakala, ni push, ni rattachement) ; vide pour un
item qui n'est pas lié à Nakala, ou dont on ne sait rien (traité comme
modifiable). Posé au rapatriement et au dépôt (décision « droits par
donnée » du 2026-12-15, sonde `scripts/explorer_droits_nakala.py`).

`ALTER TABLE ADD/DROP COLUMN` direct : la table `item` n'est pas recopiée,
ses triggers FTS restent en place (la colonne n'est pas indexée). DROP
COLUMN demande SQLite 3.35 ou plus.

Revision ID: org1_nakala_modifiable
Revises: org1_titre_nakala
Create Date: 2026-12-15
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "org1_nakala_modifiable"
down_revision: Union[str, None] = "org1_titre_nakala"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _a_la_colonne() -> bool:
    colonnes = sa.inspect(op.get_bind()).get_columns("item")
    return any(c["name"] == "nakala_modifiable" for c in colonnes)


def upgrade() -> None:
    if not _a_la_colonne():
        op.add_column("item", sa.Column("nakala_modifiable", sa.Boolean()))


def downgrade() -> None:
    if _a_la_colonne():
        op.drop_column("item", "nakala_modifiable")
