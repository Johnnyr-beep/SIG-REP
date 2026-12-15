from __future__ import annotations

from datetime import date, time

from pydantic import Field

from app.schemas.common import DecimalStr, EsquemaBase


class AgroTatVentaSalida(EsquemaBase):
    fecha_documento: date
    hora_documento: time | None = None
    nro_documento: str
    tipo_comercial: str | None
    cliente_factura: str | None
    razon_social_cliente: str | None
    codigo_sucursal: str | None
    descripcion_sucursal: str | None
    direccion_sucursal: str | None
    cantidad_inv: DecimalStr
    valor_subtotal: DecimalStr


class AgroTatResumen(EsquemaBase):
    filas: list[AgroTatVentaSalida]
    total_cantidad: DecimalStr
    total_subtotal: DecimalStr
    #: Valores distintos de la columna `tipo_comercial` en el rango (sin filtrar).
    tipos_comerciales: list[str]
    #: Ítems de factura distintos del rango, en la forma `1331 - LOMO FINO ...`;
    #: es la misma columna, que SIESA rotula `tipo_comercial`.
    items: list[str] = Field(default_factory=list)
    respaldo_local: bool = False


class AgroTatIngestaSalida(EsquemaBase):
    corrida_id: int
    filas_leidas: int
    filas_insertadas: int
