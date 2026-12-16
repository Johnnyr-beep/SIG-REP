"""Ventas Montería de Agropecuaria: respaldo local de las facturas del centro 302.

Revision ID: 0029
Revises: 0028
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agro_monteria_corridas",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("desde", sa.Date(), nullable=False),
        sa.Column("hasta", sa.Date(), nullable=False),
        sa.Column("filas_leidas", sa.Integer(), nullable=False),
        sa.Column("filas_insertadas", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "agro_monteria_ventas",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
        ),
        sa.Column("corrida_id", sa.Integer(), nullable=False),
        sa.Column("fecha_documento", sa.Date(), nullable=False),
        sa.Column("nro_documento", sa.String(length=80), nullable=False),
        sa.Column("nit_cliente", sa.String(length=80), nullable=True),
        sa.Column("cliente", sa.String(length=240), nullable=True),
        sa.Column("referencia", sa.String(length=80), nullable=True),
        sa.Column("descripcion_item", sa.String(length=240), nullable=True),
        sa.Column("cantidad", sa.Numeric(precision=18, scale=3), nullable=False),
        sa.Column("peso_kilo", sa.Numeric(precision=18, scale=3), nullable=True),
        sa.Column("valor_neto", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("tipo_documento", sa.String(length=40), nullable=True),
        sa.ForeignKeyConstraint(["corrida_id"], ["agro_monteria_corridas.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_agro_monteria_fecha", "agro_monteria_ventas", ["fecha_documento"])
    op.create_index("ix_agro_monteria_documento", "agro_monteria_ventas", ["nro_documento"])


def downgrade() -> None:
    op.drop_index("ix_agro_monteria_documento", table_name="agro_monteria_ventas")
    op.drop_index("ix_agro_monteria_fecha", table_name="agro_monteria_ventas")
    op.drop_table("agro_monteria_ventas")
    op.drop_table("agro_monteria_corridas")
