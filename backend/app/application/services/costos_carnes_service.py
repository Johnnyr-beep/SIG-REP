"""Último costo de ingreso por producto y punto de venta (Carnes Santacruz).

Lee el kardex de SIESA de las compañías de carnes y guarda, por `(punto de
venta, referencia)` vendido en el rango, la entrada más reciente con costo
nuevo. Es el mismo criterio que en Agropecuaria —ver `AgroCostosService`— con
dos diferencias que vienen del dato: la clave es el punto de venta (el
`CO_Docto` del kardex **es** su `codigo_co`) y la referencia (la misma de
`venta_lineas`), así que no hace falta traducir códigos; y el kardex de
carnes es diez veces mayor, por lo que se piden solo los tipos de documento
que son ingreso (`EIN`, `EXC`, `EAC`), uno por petición, en vez del kardex
entero.

Solo **avanza**: una fila guardada con fecha posterior no se pisa, para que
recapturar un mes viejo no retroceda el costo vigente.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.core.config import obtener_settings
from app.core.logging import obtener_logger
from app.infrastructure.fuentes.agro_costos import (
    FuenteCostosAgro,
    FuenteCostosSiesa,
    MovimientoInventario,
)
from app.infrastructure.fuentes.agropecuaria import ConfiguracionAgro
from app.infrastructure.models.mixins import ahora_utc
from app.infrastructure.models.organizacion import PuntoVenta
from app.infrastructure.models.ultimo_costo import UltimoCostoEntrada
from app.infrastructure.models.venta import VentaLinea
from app.schemas.reportes import EstadoUltimoCostoSalida, ResultadoUltimoCostoSalida

logger = obtener_logger(__name__)

#: Tipos de documento del kardex que son un ingreso con costo nuevo en el
#: punto de venta: entrada de inventario, entrada por compra y entrada por
#: ajuste de compra. Los traslados (`TRA`/`TRE`), los ajustes (`AJS`/`AIF`) y
#: las devoluciones no cambian el costo al que el producto **entró**.
TIPOS_INGRESO_CARNES: tuple[str, ...] = ("EIN", "EXC", "EAC")


class UltimoCostoCarnesService:
    """Captura y lectura del último costo de ingreso de Carnes."""

    def __init__(self, sesion: Session, fuente: FuenteCostosAgro | None = None) -> None:
        self._sesion = sesion
        self._settings = obtener_settings()
        self._fuente = fuente

    # ── Captura ───────────────────────────────────────────────────────────────

    def actualizar(self, desde: date, hasta: date) -> ResultadoUltimoCostoSalida:
        """Actualiza el último costo de todo lo vendido entre `desde` y `hasta`.

        Lee el kardex desde **un mes antes** de `desde`: el último ingreso de un
        producto suele ser anterior al día en que se vende, y un rango de un
        solo día no lo encontraría.
        """
        inicio_kardex = (desde.replace(day=1) - timedelta(days=1)).replace(day=1)
        fuente = self._fuente_efectiva()
        companias = tuple(self._settings.siesa_companias)
        movimientos: list[MovimientoInventario] = []
        for tipo in TIPOS_INGRESO_CARNES:
            movimientos.extend(
                fuente.movimientos(inicio_kardex, hasta, companias=companias, tipo_docto=tipo)
            )

        por_co_referencia: dict[tuple[str, str], MovimientoInventario] = {}
        for mov in movimientos:
            if (
                not mov.es_ingreso_real
                or mov.tipo_docto not in TIPOS_INGRESO_CARNES
                or mov.costo_unitario is None
                or mov.costo_unitario <= 0
            ):
                continue
            clave = (mov.co, mov.referencia)
            actual = por_co_referencia.get(clave)
            if actual is None or (mov.fecha, mov.nro_docto) > (actual.fecha, actual.nro_docto):
                por_co_referencia[clave] = mov

        puntos = {p.id: p.codigo_co for p in self._sesion.execute(select(PuntoVenta)).scalars()}
        pendientes = self._pares_vendidos(desde, hasta)
        existentes = {
            (fila.punto_venta_id, fila.referencia): fila
            for fila in self._sesion.execute(select(UltimoCostoEntrada)).scalars()
        }
        ahora = ahora_utc()
        con_costo = 0
        actualizados = 0
        sin_entrada = 0
        for punto_id, referencia in pendientes:
            co = puntos.get(punto_id)
            ultimo = por_co_referencia.get((co or "", referencia))
            if ultimo is None or ultimo.costo_unitario is None:
                sin_entrada += 1
                continue
            con_costo += 1
            fila = existentes.get((punto_id, referencia))
            if fila is not None and (fila.fecha, fila.nro_docto) >= (
                ultimo.fecha,
                ultimo.nro_docto,
            ):
                continue
            if fila is None:
                fila = UltimoCostoEntrada(punto_venta_id=punto_id, referencia=referencia)
                self._sesion.add(fila)
                existentes[(punto_id, referencia)] = fila
            fila.fecha = ultimo.fecha
            fila.bodega = ultimo.bodega[:20]
            fila.tipo_docto = ultimo.tipo_docto[:10]
            fila.nro_docto = ultimo.nro_docto
            fila.cantidad = ultimo.cantidad
            fila.costo_total = ultimo.costo_total
            fila.costo_unitario = ultimo.costo_unitario.quantize(Decimal("0.01"))
            fila.actualizado_en = ahora
            actualizados += 1
        self._sesion.flush()
        logger.info(
            "ultimo_costo_carnes_actualizado",
            desde=str(desde),
            hasta=str(hasta),
            movimientos=len(movimientos),
            con_costo=con_costo,
            actualizados=actualizados,
            sin_entrada=sin_entrada,
        )
        return ResultadoUltimoCostoSalida(
            desde_kardex=inicio_kardex,
            hasta=hasta,
            movimientos_leidos=len(movimientos),
            pares_con_costo=con_costo,
            pares_actualizados=actualizados,
            pares_sin_entrada=sin_entrada,
            actualizado_en=ahora,
        )

    def _pares_vendidos(self, desde: date, hasta: date) -> list[tuple[int, str]]:
        consulta = (
            select(VentaLinea.punto_venta_id, VentaLinea.referencia)
            .where(
                VentaLinea.fecha >= desde,
                VentaLinea.fecha <= hasta,
                VentaLinea.referencia.is_not(None),
            )
            .distinct()
        )
        return [
            (int(punto_id), str(referencia))
            for punto_id, referencia in self._sesion.execute(consulta)
            if referencia
        ]

    def _fuente_efectiva(self) -> FuenteCostosAgro:
        if self._fuente is not None:
            return self._fuente
        configuracion = ConfiguracionAgro.desde_settings(self._settings)
        return FuenteCostosSiesa(configuracion, self._settings.agro_costos_lista)

    # ── Lectura ───────────────────────────────────────────────────────────────

    def estado(self) -> EstadoUltimoCostoSalida:
        fila = self._sesion.execute(
            select(
                func.count(UltimoCostoEntrada.id),
                func.count(distinct(UltimoCostoEntrada.referencia)),
                func.count(distinct(UltimoCostoEntrada.punto_venta_id)),
                func.max(UltimoCostoEntrada.fecha),
                func.max(UltimoCostoEntrada.actualizado_en),
            )
        ).one()
        registros, referencias, puntos, fecha_maxima, actualizado = fila
        return EstadoUltimoCostoSalida(
            actualizado_en=actualizado,
            registros=int(registros or 0),
            referencias=int(referencias or 0),
            puntos_venta=int(puntos or 0),
            fecha_maxima=fecha_maxima,
            tipos_documento=list(TIPOS_INGRESO_CARNES),
        )

    def ultima_actualizacion(self) -> datetime | None:
        return self._sesion.scalar(select(func.max(UltimoCostoEntrada.actualizado_en)))

    def ultimos_costos(self) -> dict[tuple[int, str], UltimoCostoEntrada]:
        """`{(punto_venta_id, referencia): fila}` de todo lo guardado."""
        return {
            (fila.punto_venta_id, fila.referencia): fila
            for fila in self._sesion.execute(select(UltimoCostoEntrada)).scalars()
        }
