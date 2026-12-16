from __future__ import annotations

from datetime import date

from pydantic import Field

from app.schemas.common import DecimalStr, EsquemaBase


class AgroMonteriaVentaSalida(EsquemaBase):
    fecha_documento: date
    #: Tal como lo entrega SIESA: `302-1FE-13631`.
    nro_documento: str
    #: Siempre `302`: la fuente solo deja pasar las líneas de Montería.
    co_id: str
    nit_cliente: str | None
    cliente: str | None
    referencia: str | None
    descripcion_item: str | None
    #: `2003 - CANAL DE CERDO`, en la misma forma que el ítem de Ventas TAT.
    item: str | None
    cantidad: DecimalStr
    peso_kilo: DecimalStr | None
    valor_neto: DecimalStr
    tipo_documento: str | None
    #: `valor_neto / cantidad`; `None` si la cantidad es cero.
    precio_unitario: DecimalStr | None = None
    #: Costo promedio unitario del movimiento según SIESA para ese día, el
    #: centro 302 y el ítem, tomado de `agro_venta_lineas` (costo / cantidad).
    #: `None` cuando el día no está ingerido o SIESA no entregó costo: entonces
    #: las cuatro columnas siguientes también van en `None`, nunca en cero.
    costo_unitario: DecimalStr | None = None
    costo_total: DecimalStr | None = None
    margen: DecimalStr | None = None
    costo_porcentaje: DecimalStr | None = None
    margen_porcentaje: DecimalStr | None = None


class AgroMonteriaResumen(EsquemaBase):
    filas: list[AgroMonteriaVentaSalida]
    total_cantidad: DecimalStr
    total_kilos: DecimalStr
    total_valor: DecimalStr
    #: Suma de costo y margen de las filas filtradas **que tienen costo**;
    #: `lineas_con_costo` de `lineas` dice cuánto cubren. `None` si ninguna.
    total_costo: DecimalStr | None = None
    total_margen: DecimalStr | None = None
    costo_porcentaje: DecimalStr | None = None
    margen_porcentaje: DecimalStr | None = None
    lineas: int = 0
    lineas_con_costo: int = 0
    #: Ítems distintos del rango (`2003 - CANAL DE CERDO`), sin aplicar filtros.
    items: list[str] = Field(default_factory=list)
    #: Clientes distintos del rango, sin aplicar filtros, para el selector.
    clientes: list[str] = Field(default_factory=list)
    respaldo_local: bool = False


class AgroMonteriaIngestaSalida(EsquemaBase):
    corrida_id: int
    filas_leidas: int
    filas_insertadas: int
