"""Obsequios en la venta de Agropecuaria: se marcan y dejan de sumar.

Revision ID: 0027
Revises: 0026
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agro_venta_lineas",
        sa.Column("es_obsequio", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # Lo ya cargado: valor cero con cantidad o kilos es producto regalado.
    # Misma regla que `es_obsequio()` en `agro_vocabulario.py`.
    op.execute(
        sa.text(
            "UPDATE agro_venta_lineas SET es_obsequio = :si "
            "WHERE es_impuesto = :no AND valor_bruto = 0 AND valor_subtotal = 0 "
            "AND (cantidad_inv > 0 OR kilos_total > 0)"
        ).bindparams(si=True, no=False)
    )


def downgrade() -> None:
    op.drop_column("agro_venta_lineas", "es_obsequio")
