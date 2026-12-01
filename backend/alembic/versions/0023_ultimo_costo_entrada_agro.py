"""Último costo de ingreso por producto y centro (Agropecuaria).

Revision ID: 0023
Revises: 0022
"""

from __future__ import annotations

from collections.abc import Sequence

import app.infrastructure.models.mixins
import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UTC = app.infrastructure.models.mixins.UtcDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "agro_ultimo_costo_entrada",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("centro_id", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("bodega", sa.String(length=20), nullable=False),
        sa.Column("tipo_docto", sa.String(length=10), nullable=False),
        sa.Column("nro_docto", sa.Integer(), nullable=False),
        sa.Column("cantidad", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("costo_total", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("costo_unitario", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("actualizado_en", _UTC, nullable=False),
        sa.ForeignKeyConstraint(["item_id"], ["agro_dimensiones.id"]),
        sa.ForeignKeyConstraint(["centro_id"], ["agro_dimensiones.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("item_id", "centro_id", name="uq_agro_ultimo_costo_item_centro"),
    )


def downgrade() -> None:
    op.drop_table("agro_ultimo_costo_entrada")
