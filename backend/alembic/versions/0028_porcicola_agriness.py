"""Agroporcícola: raw de Agriness, bitácora ETL, metas y tablero.

Revision ID: 0028
Revises: 0027
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op
from app.infrastructure.models.mixins import UtcDateTime

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Metas iniciales del documento de diseño (§6.4): (meta, tolerancia, mayor es
#: mejor). Zootecnia las ajusta desde Parametrización.
METAS_INICIALES: dict[str, tuple[float, float, bool]] = {
    "madres": (640, 20, True),
    "dha": (24, 2, True),
    "partos_hembra_anio": (2.3, 0.1, True),
    "nacidos_totales": (13, 1, True),
    "nacidos_vivos": (12, 1, True),
    "pct_nacidos_muertos": (6, 1.5, False),
    "pct_momias": (2, 0.8, False),
    "pct_perdidas_nac": (8, 2, False),
    "destetados_hembra": (10.5, 0.8, True),
    "pct_mort_predestete": (10, 2, False),
    "peso_nacimiento": (1.4, 0.1, True),
    "peso_destete": (5.5, 0.5, True),
    "gdp_lactancia": (190, 20, True),
    "edad_destete": (21, 2, False),
    "peso_camada_destete": (55, 6, True),
    "tasa_paricion": (85, 5, True),
    "pct_repeticion": (10, 3, False),
    "pct_aborto": (2, 0.7, False),
    "pct_detectada_vacia": (2, 1, False),
    "dnp": (35, 10, False),
    "ids": (6, 1.5, False),
    "dias_gestacion": (115, 1.5, False),
    "dias_lactancia": (21, 2, False),
    "pct_reposicion": (45, 8, False),
    "pct_mortalidad_hembras": (6, 2, False),
    "nursery_gdp": (400, 40, True),
    "nursery_ca": (1.6, 0.15, False),
    "nursery_mort": (2.5, 1.5, False),
    "finishing_gdp": (800, 50, True),
    "finishing_ca": (2.7, 0.2, False),
    "finishing_mort": (3, 2, False),
}


def upgrade() -> None:
    op.create_table(
        "porcicola_raw",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("endpoint", sa.String(40), nullable=False),
        sa.Column("natural_key", sa.String(255), nullable=False),
        sa.Column("farm_uuid", sa.String(64)),
        sa.Column("event_date", sa.String(10)),
        sa.Column("last_modified", sa.String(32)),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("loaded_at", UtcDateTime(), nullable=False),
        sa.UniqueConstraint("endpoint", "natural_key", name="uq_porcicola_raw_clave"),
    )
    op.create_index("ix_porcicola_raw_endpoint_fecha", "porcicola_raw", ["endpoint", "event_date"])
    op.create_table(
        "porcicola_corridas_etl",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("endpoint", sa.String(40), nullable=False),
        sa.Column("mode", sa.String(16), nullable=False),
        sa.Column("start_date", sa.String(10)),
        sa.Column("end_date", sa.String(10)),
        sa.Column("rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("error", sa.Text()),
        sa.Column("started_at", UtcDateTime(), nullable=False),
        sa.Column("finished_at", UtcDateTime()),
        sa.Column("usuario", sa.String(80)),
    )
    op.create_index(
        "ix_porcicola_corridas_endpoint",
        "porcicola_corridas_etl",
        ["endpoint", "ok", "finished_at"],
    )
    metas = op.create_table(
        "porcicola_metas",
        sa.Column("clave", sa.String(40), primary_key=True),
        sa.Column("meta", sa.Numeric(12, 3), nullable=False),
        sa.Column("tolerancia", sa.Numeric(12, 3), nullable=False),
        sa.Column("mayor_es_mejor", sa.Boolean(), nullable=False),
        sa.Column("actualizado_en", UtcDateTime(), nullable=False),
        sa.Column("actualizado_por", sa.String(80)),
    )
    op.create_table(
        "porcicola_tablero",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("generado_en", UtcDateTime(), nullable=False),
        sa.Column("datos_hasta", sa.String(7)),
        sa.Column("payload", sa.JSON(), nullable=False),
    )
    from datetime import UTC, datetime

    ahora = datetime.now(UTC)
    op.bulk_insert(
        metas,
        [
            {
                "clave": clave,
                "meta": meta,
                "tolerancia": tolerancia,
                "mayor_es_mejor": mayor,
                "actualizado_en": ahora,
                "actualizado_por": None,
            }
            for clave, (meta, tolerancia, mayor) in METAS_INICIALES.items()
        ],
    )


def downgrade() -> None:
    op.drop_table("porcicola_tablero")
    op.drop_table("porcicola_metas")
    op.drop_index("ix_porcicola_corridas_endpoint", table_name="porcicola_corridas_etl")
    op.drop_table("porcicola_corridas_etl")
    op.drop_index("ix_porcicola_raw_endpoint_fecha", table_name="porcicola_raw")
    op.drop_table("porcicola_raw")
