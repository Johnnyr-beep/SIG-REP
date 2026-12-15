from __future__ import annotations

from datetime import date, time

from pydantic import Field

from app.schemas.common import DecimalStr, EsquemaBase


class AgroTatVentaSalida(EsquemaBase):
    fecha_documento: date
    hora_documento: time | None = None
    nro_documento: str
    #: Centro de operación que emitió la factura (`301`, `302`); `None` si el
    #: CSV no lo trajo o la fila viene del respaldo local.
    co_id: str | None = None
    tipo_comercial: str | None
    cliente_factura: str | None
    razon_social_cliente: str | None
    codigo_sucursal: str | None
    descripcion_sucursal: str | None
    direccion_sucursal: str | None
    cantidad_inv: DecimalStr
    valor_subtotal: DecimalStr
    #: `valor_subtotal / cantidad_inv`; `None` si la cantidad es cero.
    precio_unitario: DecimalStr | None = None
    #: Costo promedio unitario del movimiento según SIESA para ese día, centro
    #: e ítem, tomado de `agro_venta_lineas` (costo / cantidad). `None` cuando el
    #: día no está ingerido o SIESA no entregó costo: entonces las cuatro
    #: columnas siguientes también van en `None`, nunca en cero.
    costo_unitario: DecimalStr | None = None
    costo_total: DecimalStr | None = None
    margen: DecimalStr | None = None
    costo_porcentaje: DecimalStr | None = None
    margen_porcentaje: DecimalStr | None = None


class AgroTatResumen(EsquemaBase):
    filas: list[AgroTatVentaSalida]
    total_cantidad: DecimalStr
    total_subtotal: DecimalStr
    #: Suma de costo y margen de las filas filtradas **que tienen costo**;
    #: `lineas_con_costo` de `lineas` dice cuánto cubren. `None` si ninguna.
    total_costo: DecimalStr | None = None
    total_margen: DecimalStr | None = None
    costo_porcentaje: DecimalStr | None = None
    margen_porcentaje: DecimalStr | None = None
    lineas: int = 0
    lineas_con_costo: int = 0
    #: Valores distintos de la columna `tipo_comercial` en el rango (sin filtrar).
    tipos_comerciales: list[str]
    #: Ítems de factura distintos del rango, en la forma `1331 - LOMO FINO ...`;
    #: es la misma columna, que SIESA rotula `tipo_comercial`.
    items: list[str] = Field(default_factory=list)
    #: Razones sociales distintas del rango, sin filtrar, para el selector.
    clientes: list[str] = Field(default_factory=list)
    respaldo_local: bool = False


class AgroTatIngestaSalida(EsquemaBase):
    corrida_id: int
    filas_leidas: int
    filas_insertadas: int
