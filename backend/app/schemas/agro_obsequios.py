"""Obsequios de Agropecuaria: lo entregado a clientes sin cobrar, a costo.

Los importes son **costo** de lo obsequiado (no hubo venta). Las cantidades
viajan separadas por unidad de medida —kilos y unidades— porque sumarlas
sería mezclar peras con canales. `porcentaje_venta` compara ese costo con la
venta facturada del mismo rango y centro: es la lectura gerencial de cuánto
«cuesta» el obsequio relativo a lo que se vendió.
"""

from __future__ import annotations

from app.schemas.common import DecimalStr, EsquemaBase


class CentroObsequios(EsquemaBase):
    clave: str
    nombre: str


class FilaObsequiosMes(EsquemaBase):
    #: `AAAA-MM`.
    periodo: str
    costo: DecimalStr
    kilos: DecimalStr
    unidades: DecimalStr
    clientes: int
    items: int
    #: Venta facturada del mes (subtotal sin impuestos); `null` si no hay ingesta.
    venta: DecimalStr | None = None
    #: `costo / venta`, en fracción; `null` sin venta.
    porcentaje_venta: DecimalStr | None = None


class FilaObsequiosRanking(EsquemaBase):
    clave: str
    nombre: str
    #: Unidad de medida del ítem (`KG`, `U`); `null` en rankings de clientes.
    unidad: str | None = None
    costo: DecimalStr
    kilos: DecimalStr
    unidades: DecimalStr
    #: Clientes distintos (ranking de ítems) o ítems distintos (ranking de clientes).
    contrapartes: int
    #: Participación en el costo total del rango, en fracción.
    participacion: DecimalStr


class FilaObsequiosDetalle(EsquemaBase):
    periodo: str
    item: str
    descripcion: str
    unidad: str
    nit: str
    cliente: str
    centro: str
    centro_nombre: str
    cantidad: DecimalStr
    costo: DecimalStr


class ResumenObsequios(EsquemaBase):
    periodo_inicio: str
    periodo_fin: str
    centro: str | None = None
    centros: list[CentroObsequios]
    total_costo: DecimalStr
    total_kilos: DecimalStr
    total_unidades: DecimalStr
    clientes: int
    items: int
    venta: DecimalStr | None = None
    #: Costo de los meses **con venta ingerida** sobre esa venta; `null` sin venta.
    porcentaje_venta: DecimalStr | None = None
    #: Meses del rango sin venta ingerida: su costo no entra en `porcentaje_venta`.
    meses_sin_venta: int = 0
    por_mes: list[FilaObsequiosMes]
    por_item: list[FilaObsequiosRanking]
    por_cliente: list[FilaObsequiosRanking]
    por_centro: list[FilaObsequiosRanking]
    detalle: list[FilaObsequiosDetalle]
