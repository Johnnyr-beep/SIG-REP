"""Contrato de inteligencia comercial de Agropecuaria."""

from __future__ import annotations

from datetime import date

from pydantic import Field

from app.schemas.common import DecimalStr, EsquemaBase


class ProductoAfectado(EsquemaBase):
    """Un producto del cliente con su compra en los dos cortes comparados."""

    producto: str
    venta_anterior: DecimalStr
    venta_actual: DecimalStr


class AlertaComercial(EsquemaBase):
    """Una señal sobre un cliente, con lo que hace falta para actuar.

    `tipo`: `suspendio` (nada en el corte actual), `disminuyo` (por debajo del
    umbral frente al mismo corte del mes anterior), `devolucion_neta` (la
    venta del corte es negativa: devoluciones por encima de lo vendido) o
    `producto_no_solicitado` (en la lista por producto).

    `venta_anterior` y `venta_actual` son **al mismo día del mes**: diciembre
    1-3 contra noviembre 1-3, nunca un mes corrido contra uno completo.
    """

    tipo: str
    cliente: str
    producto: str | None = None
    venta_anterior: DecimalStr
    venta_actual: DecimalStr
    variacion: DecimalStr | None = None
    #: Qué pasó, en una frase con los números.
    detalle: str
    #: Qué hacer, concreto: a quién llamar, qué confirmar, qué ofrecer.
    accion: str | None = None
    vendedor: str | None = None
    ultima_compra: date | None = None
    #: Días transcurridos desde la última compra hasta el corte.
    dias_sin_comprar: int | None = None
    #: Cada cuántos días compraba en los tres meses previos (mediana).
    ritmo_dias: int | None = None
    #: Lo que dejó de llevar o lo que más cayó, de mayor a menor impacto.
    productos: list[ProductoAfectado] = Field(default_factory=list)


class OportunidadComercial(EsquemaBase):
    cliente: str
    producto: str
    venta_producto: DecimalStr
    detalle: str


class RecomendacionComercial(EsquemaBase):
    prioridad: str
    titulo: str
    detalle: str


class RespuestaInteligencia(EsquemaBase):
    periodo: str
    periodo_anterior: str
    #: Corte del período actual y día equivalente del anterior.
    fecha_corte: date | None = None
    fecha_corte_anterior: date | None = None
    disponible: bool
    mensaje: str | None = None
    #: Totales reales por tipo de señal; las listas van recortadas a 100.
    conteo_alertas: dict[str, int] = Field(default_factory=dict)
    alertas: list[AlertaComercial]
    productos_no_solicitados: list[AlertaComercial]
    oportunidades: list[OportunidadComercial]
    recomendaciones: list[RecomendacionComercial]
