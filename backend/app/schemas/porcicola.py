"""Contrato de `/porcicola`: tablero de producción porcina desde Agriness.

El tablero viaja como un solo JSON (`payload`) ya construido por el mart; la
pantalla filtra por período y unidad en el cliente, igual que hacía el
dashboard HTML que validó la gerencia. Sus claves y fórmulas están descritas
en `docs/API.md` y en `porcicola_mart_service.py`.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import DecimalStr, EsquemaBase


class TableroPorcicola(EsquemaBase):
    disponible: bool
    #: Cuándo se construyó el JSON (UTC) y hasta qué mes hay datos.
    generado_en: datetime | None = None
    datos_hasta: str | None = None
    mensaje: str | None = None
    payload: dict[str, Any] | None = None


class MetaPorcicola(EsquemaBase):
    clave: str
    meta: DecimalStr
    tolerancia: DecimalStr
    mayor_es_mejor: bool
    actualizado_en: datetime
    actualizado_por: str | None = None


class MetaPorcicolaEntrada(BaseModel):
    meta: Decimal = Field(ge=0)
    tolerancia: Decimal = Field(ge=0)
    mayor_es_mejor: bool


class CorridaEtlPorcicola(EsquemaBase):
    id: int
    endpoint: str
    mode: str
    start_date: str | None
    end_date: str | None
    rows: int
    ok: bool
    error: str | None
    started_at: datetime
    finished_at: datetime | None
    usuario: str | None


class IngestaPorcicolaEntrada(BaseModel):
    #: `diaria`: incremental + foto de ayer + KPIs de 3 meses. `historico`:
    #: eventos por fecha desde `desde`, foto y KPIs del rango.
    modo: Literal["diaria", "historico"] = "diaria"
    desde: date | None = None
    hasta: date | None = None


class EstadoIngestaPorcicola(EsquemaBase):
    en_curso: bool
    #: Qué se está corriendo o qué terminó por última vez.
    modo: str | None = None
    iniciada_en: datetime | None = None
    terminada_en: datetime | None = None
    filas: dict[str, int] = Field(default_factory=dict)
    fallidos: list[str] = Field(default_factory=list)
    error: str | None = None
    agriness_configurado: bool
    corridas: list[CorridaEtlPorcicola]
