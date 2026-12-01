"""Último costo de ingreso por producto y punto de venta (Carnes).

Revision ID: 0024
Revises: 0023
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

import app.infrastructure.models.mixins
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UTC = app.infrastructure.models.mixins.UtcDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "ultimo_costo_entrada",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("punto_venta_id", sa.Integer(), nullable=False),
        sa.Column("referencia", sa.String(length=60), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("bodega", sa.String(length=20), nullable=False),
        sa.Column("tipo_docto", sa.String(length=10), nullable=False),
        sa.Column("nro_docto", sa.Integer(), nullable=False),
        sa.Column("cantidad", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("costo_total", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("costo_unitario", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("actualizado_en", _UTC, nullable=False),
        sa.ForeignKeyConstraint(["punto_venta_id"], ["puntos_venta.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("punto_venta_id", "referencia", name="uq_ultimo_costo_pdv_referencia"),
    )
    op.create_index(
        "ix_ultimo_costo_entrada_punto_venta_id",
        "ultimo_costo_entrada",
        ["punto_venta_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_ultimo_costo_entrada_punto_venta_id", table_name="ultimo_costo_entrada")
    op.drop_table("ultimo_costo_entrada")
