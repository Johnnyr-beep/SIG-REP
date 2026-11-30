"""Facturación de Transantacruz: líneas por remesa, catálogo, bitácora y parámetros.

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

from collections.abc import Sequence

import app.infrastructure.models.mixins
import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UTC = app.infrastructure.models.mixins.UtcDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "tsc_clientes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("nit", sa.String(length=30), nullable=False),
        sa.Column("nombre", sa.String(length=200), nullable=False),
        sa.Column("creado_en", _UTC, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nit"),
    )
    op.create_table(
        "tsc_vehiculos",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("placa", sa.String(length=40), nullable=False),
        sa.Column("descripcion", sa.String(length=120), nullable=True),
        sa.Column("activo", sa.Boolean(), nullable=False),
        sa.Column("creado_en", _UTC, nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("placa"),
    )
    op.create_table(
        "tsc_remesas_vehiculo",
        sa.Column("remesa", sa.String(length=40), nullable=False),
        sa.Column("vehiculo_id", sa.Integer(), nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=True),
        sa.Column("actualizado_en", _UTC, nullable=False),
        sa.ForeignKeyConstraint(["vehiculo_id"], ["tsc_vehiculos.id"]),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("remesa"),
    )
    op.create_table(
        "tsc_corridas_ingesta",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cuando", _UTC, nullable=False),
        sa.Column("usuario_id", sa.Integer(), nullable=True),
        sa.Column("archivo", sa.String(length=200), nullable=True),
        sa.Column("desde", sa.Date(), nullable=True),
        sa.Column("hasta", sa.Date(), nullable=True),
        sa.Column("estado", sa.String(length=30), nullable=False),
        sa.Column("filas_leidas", sa.Integer(), nullable=False),
        sa.Column("aceptadas", sa.Integer(), nullable=False),
        sa.Column("rechazadas", sa.Integer(), nullable=False),
        sa.Column("facturas", sa.Integer(), nullable=False),
        sa.Column("duracion_ms", sa.Integer(), nullable=True),
        sa.Column("mensaje", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tsc_corridas_cuando", "tsc_corridas_ingesta", ["cuando"])
    op.create_table(
        "tsc_rechazos_ingesta",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("corrida_id", sa.Integer(), nullable=False),
        sa.Column("fila", sa.Integer(), nullable=True),
        sa.Column("campo", sa.String(length=60), nullable=True),
        sa.Column("valor", sa.String(length=300), nullable=True),
        sa.Column("motivo", sa.String(length=300), nullable=False),
        sa.ForeignKeyConstraint(["corrida_id"], ["tsc_corridas_ingesta.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tsc_rechazos_corrida", "tsc_rechazos_ingesta", ["corrida_id"])
    op.create_table(
        "tsc_facturas_lineas",
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column("corrida_id", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("cliente_id", sa.Integer(), nullable=False),
        sa.Column("factura", sa.String(length=40), nullable=False),
        sa.Column("consecutivo", sa.Integer(), nullable=True),
        sa.Column("remesa", sa.String(length=40), nullable=False),
        sa.Column("es_reversion", sa.Boolean(), nullable=False),
        sa.Column("debito", sa.Numeric(18, 2), nullable=False),
        sa.Column("credito", sa.Numeric(18, 2), nullable=False),
        sa.Column("neto", sa.Numeric(18, 2), nullable=False),
        sa.ForeignKeyConstraint(["corrida_id"], ["tsc_corridas_ingesta.id"]),
        sa.ForeignKeyConstraint(["cliente_id"], ["tsc_clientes.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tsc_lineas_fecha", "tsc_facturas_lineas", ["fecha"])
    op.create_index("ix_tsc_lineas_factura", "tsc_facturas_lineas", ["factura"])
    op.create_index("ix_tsc_lineas_cliente_fecha", "tsc_facturas_lineas", ["cliente_id", "fecha"])
    op.create_index("ix_tsc_lineas_remesa", "tsc_facturas_lineas", ["remesa"])
    op.create_table(
        "tsc_parametros_anio",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False),
        sa.Column("meta_anual", sa.Numeric(18, 2), nullable=False),
        sa.Column("descuento_conservador", sa.Numeric(5, 4), nullable=False),
        sa.Column("nota", sa.String(length=300), nullable=True),
        sa.Column("usuario_id", sa.Integer(), nullable=True),
        sa.Column("actualizado_en", _UTC, nullable=False),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuarios.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("anio", name="uq_tsc_parametros_anio"),
    )


def downgrade() -> None:
    op.drop_table("tsc_parametros_anio")
    op.drop_index("ix_tsc_lineas_remesa", table_name="tsc_facturas_lineas")
    op.drop_index("ix_tsc_lineas_cliente_fecha", table_name="tsc_facturas_lineas")
    op.drop_index("ix_tsc_lineas_factura", table_name="tsc_facturas_lineas")
    op.drop_index("ix_tsc_lineas_fecha", table_name="tsc_facturas_lineas")
    op.drop_table("tsc_facturas_lineas")
    op.drop_index("ix_tsc_rechazos_corrida", table_name="tsc_rechazos_ingesta")
    op.drop_table("tsc_rechazos_ingesta")
    op.drop_index("ix_tsc_corridas_cuando", table_name="tsc_corridas_ingesta")
    op.drop_table("tsc_corridas_ingesta")
    op.drop_table("tsc_remesas_vehiculo")
    op.drop_table("tsc_vehiculos")
    op.drop_table("tsc_clientes")
