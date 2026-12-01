"""Costo promedio de inventario y precio de lista por producto (Agropecuaria).

Revision ID: 0022
Revises: 0021
"""

from __future__ import annotations

from collections.abc import Sequence

import app.infrastructure.models.mixins
import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UTC = app.infrastructure.models.mixins.UtcDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "agro_items_siesa",
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("codigo", sa.String(length=30), nullable=False),
        sa.Column("descripcion", sa.String(length=200), nullable=True),
        sa.Column("unidad", sa.String(length=10), nullable=True),
        sa.Column("actualizado_en", _UTC, nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["agro_dimensiones.id"]),
        sa.PrimaryKeyConstraint("item_id"),
    )
    op.create_table(
        "agro_costos_inventario",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("centro_id", sa.Integer(), nullable=False),
        sa.Column("bodega", sa.String(length=20), nullable=False),
        sa.Column("tiene_costo", sa.Boolean(), nullable=False),
        sa.Column("costo_promedio", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("precio_lista", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("existencia", sa.Numeric(precision=18, scale=3), nullable=True),
        sa.Column("lista", sa.String(length=10), nullable=False),
        sa.Column("capturado_en", _UTC, nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["agro_dimensiones.id"]),
        sa.ForeignKeyConstraint(["centro_id"], ["agro_dimensiones.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "fecha", "item_id", "centro_id", name="uq_agro_costo_inv_fecha_item_centro"
        ),
    )
    op.create_index(
        "ix_agro_costo_inv_item_centro_fecha",
        "agro_costos_inventario",
        ["item_id", "centro_id", "fecha"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_agro_costo_inv_item_centro_fecha", table_name="agro_costos_inventario")
    op.drop_table("agro_costos_inventario")
    op.drop_table("agro_items_siesa")
