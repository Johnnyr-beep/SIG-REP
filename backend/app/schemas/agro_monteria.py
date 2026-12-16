from __future__ import annotations

from datetime import date
from decimal import Decimal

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
    #: `UND` si el negocio marcó el ítem como vendido por unidad (Parametrización
    #: → Ítems por unidad); `KG` en el resto. Igual que en Costos y margen.
    unidad_medida: str = "KG"
    cantidad: DecimalStr
    #: Kilos de la línea. **`None` en los ítems por unidad**: ahí SIESA pone un
    #: peso nominal por unidad (6 × 225 g) que no es un kilo pesado.
    peso_kilo: DecimalStr | None
    #: `Valor_neto` del CSV: **incluye el IVA** del ítem (5 % en procesados).
    valor_neto: DecimalStr
    #: Venta **sin IVA**: `valor_neto` descontado con la relación subtotal/neto
    #: que SIESA reportó en `/ventas/agropecuaria` para ese día, centro e ítem
    #: (o para el ítem en el rango). Si no hay referencia, igual a `valor_neto`.
    #: Es la medida comparable con Ventas TAT y Costos y margen.
    valor_subtotal: DecimalStr
    #: `valor_neto - valor_subtotal`.
    impuesto: DecimalStr
    tipo_documento: str | None
    #: `valor_subtotal / cantidad`; `None` si la cantidad es cero.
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
    #: Suma de `cantidad` de todas las filas filtradas (kilos y unidades mezclados,
    #: como en TAT); `total_kilos` y `total_unidades` las separan.
    total_cantidad: DecimalStr
    #: Kilos pesados: solo las filas de ítems en `KG`.
    total_kilos: DecimalStr
    #: Unidades vendidas: `cantidad` de las filas de ítems en `UND`.
    total_unidades: DecimalStr = Field(default=Decimal(0))
    #: Venta sin IVA de las filas filtradas; es la base de costo y margen.
    total_subtotal: DecimalStr
    total_impuesto: DecimalStr
    #: Venta con IVA (`Valor_neto` del CSV), para conciliar con la factura.
    total_neto: DecimalStr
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
