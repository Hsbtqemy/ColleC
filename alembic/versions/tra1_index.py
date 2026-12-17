"""Index de personnes (TRA-1, lot Index).

Tables `personne`, `variante_personne`, `lien_personne`, `piece`,
`emplacement`, `participation` et `lot_index` (note de cadrage § 6). Copie
figée de `archives_tool.models.index` : si le modèle change, ajouter une
migration. Aucune table existante n'est touchée.

Revision ID: tra1_index
Revises: tra1_texte
Create Date: 2026-12-17
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "tra1_index"
down_revision: Union[str, None] = "tra1_texte"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = (
    "personne",
    "variante_personne",
    "lien_personne",
    "piece",
    "emplacement",
    "participation",
    "lot_index",
)


def _tracabilite() -> list[sa.Column]:
    return [
        sa.Column(
            "cree_le", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("cree_par", sa.Text()),
        sa.Column("modifie_le", sa.DateTime()),
        sa.Column("modifie_par", sa.Text()),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    ]


def _creer_personnes() -> None:
    op.create_table(
        "personne",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("forme_retenue", sa.Text(), nullable=False),
        sa.Column("cle", sa.String(300), nullable=False),
        sa.Column("genre", sa.String(20), nullable=False, server_default="personne"),
        sa.Column("naissance", sa.String(30)),
        sa.Column("mort", sa.String(30)),
        sa.Column("notes", sa.Text()),
        sa.Column("uri_idref", sa.Text()),
        sa.Column("uri_bnf", sa.Text()),
        sa.Column("uri_viaf", sa.Text()),
        sa.Column("uri_wikidata", sa.Text()),
        sa.Column("liens", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("lot_id", sa.String(36)),
        *_tracabilite(),
    )
    op.create_index("ix_personne_cle", "personne", ["cle"])
    op.create_index("ix_personne_lot_id", "personne", ["lot_id"])
    op.create_table(
        "variante_personne",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "personne_id",
            sa.Integer(),
            sa.ForeignKey("personne.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("forme", sa.Text(), nullable=False),
        sa.Column("cle", sa.String(300), nullable=False),
        sa.Column("genre", sa.String(20), nullable=False, server_default="graphie"),
        sa.Column("lot_id", sa.String(36)),
        sa.Column(
            "cree_le", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("personne_id", "cle", name="uq_variante_personne_cle"),
    )
    for colonne in ("personne_id", "cle", "lot_id"):
        op.create_index(
            f"ix_variante_personne_{colonne}", "variante_personne", [colonne]
        )
    op.create_table(
        "lien_personne",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "personne_id",
            sa.Integer(),
            sa.ForeignKey("personne.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "liee_id",
            sa.Integer(),
            sa.ForeignKey("personne.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "type", sa.String(30), nullable=False, server_default="pseudonyme_de"
        ),
        sa.Column(
            "cree_le", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("personne_id", "liee_id", "type", name="uq_lien_personne"),
        sa.CheckConstraint("personne_id <> liee_id", name="ck_lien_personne_distinct"),
    )
    op.create_index("ix_lien_personne_personne_id", "lien_personne", ["personne_id"])
    op.create_index("ix_lien_personne_liee_id", "lien_personne", ["liee_id"])


def _creer_pieces() -> None:
    op.create_table(
        "piece",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "item_id",
            sa.Integer(),
            sa.ForeignKey("item.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("type", sa.String(120), nullable=False),
        sa.Column("titre", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("lot_id", sa.String(36)),
        sa.Column("origine", sa.Text()),
        *_tracabilite(),
        sa.UniqueConstraint("item_id", "origine", name="uq_piece_origine"),
    )
    op.create_index("ix_piece_item_id", "piece", ["item_id"])
    op.create_index("ix_piece_lot_id", "piece", ["lot_id"])
    op.create_table(
        "emplacement",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "piece_id",
            sa.Integer(),
            sa.ForeignKey("piece.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ordre", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "fichier_id",
            sa.Integer(),
            sa.ForeignKey("fichier.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "annotation_id",
            sa.Integer(),
            sa.ForeignKey("annotation_region.id", ondelete="SET NULL"),
        ),
        sa.Column("page_imprimee", sa.String(30)),
        sa.CheckConstraint("page >= 1", name="ck_emplacement_page_positive"),
    )
    op.create_index("ix_emplacement_piece_id", "emplacement", ["piece_id"])
    op.create_index("ix_emplacement_fichier_id", "emplacement", ["fichier_id"])
    op.create_table(
        "participation",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "piece_id",
            sa.Integer(),
            sa.ForeignKey("piece.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "personne_id",
            sa.Integer(),
            sa.ForeignKey("personne.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "variante_id",
            sa.Integer(),
            sa.ForeignKey("variante_personne.id", ondelete="SET NULL"),
        ),
        sa.Column("role", sa.String(120), nullable=False),
        sa.Column(
            "certitude", sa.String(20), nullable=False, server_default="attribuee"
        ),
        sa.Column("lot_id", sa.String(36)),
        *_tracabilite(),
        sa.UniqueConstraint("piece_id", "personne_id", "role", name="uq_participation"),
    )
    for colonne in ("piece_id", "personne_id", "lot_id"):
        op.create_index(f"ix_participation_{colonne}", "participation", [colonne])


def _creer_lots() -> None:
    op.create_table(
        "lot_index",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("forme", sa.String(20), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("bilan", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("donnees", sa.JSON()),
        sa.Column(
            "cree_le", sa.DateTime(), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("cree_par", sa.Text()),
        sa.Column("annule_le", sa.DateTime()),
        sa.Column("annule_par", sa.Text()),
    )


def upgrade() -> None:
    existantes = set(sa.inspect(op.get_bind()).get_table_names())
    if "personne" not in existantes:
        _creer_personnes()
    if "piece" not in existantes:
        _creer_pieces()
    if "lot_index" not in existantes:
        _creer_lots()


def downgrade() -> None:
    existantes = set(sa.inspect(op.get_bind()).get_table_names())
    for table in reversed(_TABLES):
        if table in existantes:
            op.drop_table(table)
