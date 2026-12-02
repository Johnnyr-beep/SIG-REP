"""Ítems de Agropecuaria vendidos por unidad (no por kilo).

Revision ID: 0026
Revises: 0025
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Los tres que el negocio confirmó el 2-dic-2026: SIESA los mueve en `U` y
#: les asigna un peso nominal por unidad (23 kg la víscera de res, 4,5 kg la de
#: cerdo). Los demás ítems en unidades se activan desde Parametrización.
_CLAVES_INICIALES = ("1700", "1618", "2413")


def upgrade() -> None:
    op.add_column(
        "agro_dimensiones",
        sa.Column("vendido_por_unidad", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute(
        sa.text(
            "UPDATE agro_dimensiones SET vendido_por_unidad = :si "
            "WHERE tipo = 'item' AND clave IN :claves"
        )
        .bindparams(sa.bindparam("claves", expanding=True))
        .bindparams(si=True, claves=list(_CLAVES_INICIALES))
    )


def downgrade() -> None:
    op.drop_column("agro_dimensiones", "vendido_por_unidad")
