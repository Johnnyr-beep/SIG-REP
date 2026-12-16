"""Presupuesto ejecutivo mensual Agro: importe de Montería.

La tabla ejecutiva del negocio cierra con una línea aparte para el centro 302
(Montería), que se suma al total de Planta para dar el gran total de la
compañía. Hasta ahora la captura solo tenía los cuatro importes de Planta.

Revision ID: 0030
Revises: 0029
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agro_ppto_mensual_ejecutivo") as lote:
        lote.add_column(
            sa.Column("monteria", sa.Numeric(18, 2), nullable=False, server_default="0")
        )
        lote.create_check_constraint(
            "ck_agro_ppto_mensual_ejecutivo_monteria_no_negativa", "monteria >= 0"
        )


def downgrade() -> None:
    with op.batch_alter_table("agro_ppto_mensual_ejecutivo") as lote:
        lote.drop_constraint(
            "ck_agro_ppto_mensual_ejecutivo_monteria_no_negativa", type_="check"
        )
        lote.drop_column("monteria")
