"""Contratos para consultas de inventario."""

from datetime import date, datetime

from pydantic import Field

from app.schemas.common import DecimalStr, EsquemaBase


class FilaInventarioPdv(EsquemaBase):
    compania: int | None = None
    punto_venta: str | None = None
    codigo_producto: str | None = None
    referencia: str | None = None
    producto: str | None = None
    unidad: str | None = None
    #: `Cant_Existencia` sumada entre las bodegas del punto: la existencia al
    #: último cierre acumulado en SIESA. Es la base del costo promedio.
    existencia: DecimalStr | None = None
    #: `Cant_Salida_Sin_Conf`: salidas de los días que SIESA todavía no
    #: acumuló. `existencia − salida_sin_confirmar = existencia_actual`.
    salida_sin_confirmar: DecimalStr | None = None
    #: `Existencia_Actual`: la existencia real a la hora de la foto, la misma
    #: «Existencia actual» de la pantalla de SIESA. Puede ser negativa.
    existencia_actual: DecimalStr | None = None
    disponible: DecimalStr | None = None
    comprometida: DecimalStr | None = None
    pendiente_entrada: DecimalStr | None = None
    pendiente_salida: DecimalStr | None = None
    #: Costo promedio por unidad del inventario **del punto de venta**:
    #: `Σ Costo_Prom_Total ÷ Σ Cant_Existencia` sobre sus bodegas. Es el
    #: ponderado real, no el de una bodega cualquiera; `null` sin existencia
    #: positiva o sin columnas de costo en la fuente.
    costo_promedio_instalacion: DecimalStr | None = None
    #: Último costo de ingreso de la referencia al punto según el kardex
    #: (`ultimo_costo_entrada`); `null` sin captura o sin entrada registrada.
    ultimo_costo_unitario: DecimalStr | None = None
    ultimo_costo_fecha: date | None = None
    datos: dict[str, str | None] = Field(default_factory=dict)


class RespuestaInventarioPdv(EsquemaBase):
    columnas: list[str]
    filas: list[FilaInventarioPdv]
    total: int = Field(ge=0)
    #: Cuándo se descargó de SIESA la foto que se está publicando (UTC).
    actualizado_en: datetime | None = None


class RespuestaMovimientosInventario(EsquemaBase):
    columnas: list[str]
    filas: list[dict[str, str | None]]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    count: int = Field(ge=0)
    has_more: bool
    next_offset: int | None = Field(default=None, ge=0)


class RespuestaExistenciasBodega(EsquemaBase):
    """CSV de existencias SIESA, conservando sus columnas de origen."""

    columnas: list[str]
    filas: list[dict[str, str | None]]
    total: int = Field(ge=0)
