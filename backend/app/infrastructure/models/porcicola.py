"""Agroporcícola: lo que llega de Agriness S4 Farm y lo que se calcula encima.

Cuatro tablas, todas en la base propia de la unidad:

**`porcicola_raw`**: una fila por registro que entregó la API, con el JSON tal
cual (`payload`) y una clave natural por endpoint. Es el equivalente del
esquema `raw` del diseño: permite recalcular los indicadores sin volver a
llamar a Agriness y auditar exactamente qué envió. El borrado es lógico
(`is_deleted`): Agriness devuelve los eventos eliminados con esa marca y aquí
se conserva la evidencia.

**`porcicola_corridas_etl`**: bitácora por endpoint y corrida (modo, rango,
filas, error). Con ella el incremental sabe desde cuándo pedir y la pantalla de
Alertas publica el estado de la carga.

**`porcicola_metas`**: la meta de cada indicador con su tolerancia y su
sentido. Arrancan con los valores del documento de diseño (§6.4) y Zootecnia
las ajusta desde Parametrización; el tablero las lee de aquí, nunca del código.

**`porcicola_tablero`**: el JSON del tablero ya construido al final de cada
carga. Construirlo lee todo `porcicola_raw` y toma segundos; servirlo debe
tomar milisegundos, y la pantalla lo pide entero porque filtra en el cliente.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.infrastructure.models.mixins import UtcDateTime, ahora_utc


class PorcicolaRaw(Base):
    __tablename__ = "porcicola_raw"
    __table_args__ = (
        UniqueConstraint("endpoint", "natural_key", name="uq_porcicola_raw_clave"),
        Index("ix_porcicola_raw_endpoint_fecha", "endpoint", "event_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    #: Nombre del endpoint del catálogo (`s1_farrowing`, `lote_input`, `kpi_s1`…).
    endpoint: Mapped[str] = mapped_column(String(40), nullable=False)
    natural_key: Mapped[str] = mapped_column(String(255), nullable=False)
    farm_uuid: Mapped[str | None] = mapped_column(String(64))
    #: `AAAA-MM-DD` del evento (o `AAAA-MM` en KPIs); texto para no depender
    #: del formato que cada endpoint usa para su fecha.
    event_date: Mapped[str | None] = mapped_column(String(10))
    last_modified: Mapped[str | None] = mapped_column(String(32))
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, server_default=false()
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    loaded_at: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)


class PorcicolaCorridaEtl(Base):
    __tablename__ = "porcicola_corridas_etl"
    __table_args__ = (Index("ix_porcicola_corridas_endpoint", "endpoint", "ok", "finished_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    endpoint: Mapped[str] = mapped_column(String(40), nullable=False)
    #: `initial` | `incremental` | `snapshot` | `kpi`.
    mode: Mapped[str] = mapped_column(String(16), nullable=False)
    start_date: Mapped[str | None] = mapped_column(String(10))
    end_date: Mapped[str | None] = mapped_column(String(10))
    rows: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default="0")
    ok: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default=true())
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    #: Quién la lanzó; `None` en la corrida programada.
    usuario: Mapped[str | None] = mapped_column(String(80))


class PorcicolaMeta(Base):
    __tablename__ = "porcicola_metas"

    #: Clave del indicador tal como la usa el tablero (`dha`, `finishing_ca`…).
    clave: Mapped[str] = mapped_column(String(40), primary_key=True)
    meta: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    #: Ancho de la franja amarilla a partir de la meta.
    tolerancia: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    #: `True` si un valor mayor es mejor (D/H/A); `False` si menor es mejor (CA).
    mayor_es_mejor: Mapped[bool] = mapped_column(Boolean, nullable=False)
    actualizado_en: Mapped[datetime] = mapped_column(
        UtcDateTime, default=ahora_utc, onupdate=ahora_utc, nullable=False
    )
    actualizado_por: Mapped[str | None] = mapped_column(String(80))


class PorcicolaTablero(Base):
    __tablename__ = "porcicola_tablero"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    generado_en: Mapped[datetime] = mapped_column(UtcDateTime, default=ahora_utc, nullable=False)
    #: Último mes con datos (`AAAA-MM`), para el sello de frescura.
    datos_hasta: Mapped[str | None] = mapped_column(String(7))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
