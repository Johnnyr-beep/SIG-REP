"""Ventas Montería: las facturas del centro 302, valoradas al costo SIESA del día.

Hace lo mismo que `AgroTatService` sobre otra fuente: el CSV TAT solo trae
Planta, así que Montería se lee del detalle de facturas de la compañía 3
(`app.infrastructure.fuentes.agro_monteria`). Los filtros, la paginación, el
respaldo local y la valoración a costo son los mismos que en TAT, para que las
dos pantallas se lean igual y cuadren con Costos y margen.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, aliased

from app.application.services.agro_tat_service import (
    CostosAcumulados,
    _clave_busqueda,
    _coincide,
    _porcentaje,
    costos_unitarios_por_dia,
)
from app.infrastructure.fuentes.agro_monteria import (
    CENTRO_MONTERIA,
    ErrorFuenteMonteria,
    FuenteVentasMonteria,
    LineaMonteria,
)
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_monteria import AgroMonteriaCorrida, AgroMonteriaVenta
from app.infrastructure.models.agro_venta import AgroVentaLinea, solo_venta
from app.infrastructure.models.agro_vocabulario import TipoDimension, normalizar_clave
from app.schemas.agro_monteria import (
    AgroMonteriaIngestaSalida,
    AgroMonteriaResumen,
    AgroMonteriaVentaSalida,
)

CERO = Decimal(0)
UNO = Decimal(1)
CENTAVO = Decimal("0.01")
MILESIMA = Decimal("0.001")

#: `(fecha, centro, ítem)` → (subtotal sin IVA, total neto con IVA) de la venta
#: ingerida; la clave `(None, None, ítem)` agrega el ítem en todo el rango.
FactoresSinIva = dict[tuple[date | None, str | None, str], tuple[Decimal, Decimal]]


@dataclass(slots=True)
class _Acumulado:
    cantidad: Decimal = CERO
    kilos: Decimal = CERO
    unidades: Decimal = CERO
    subtotal: Decimal = CERO
    neto: Decimal = CERO
    costo: Decimal = CERO
    subtotal_con_costo: Decimal = CERO
    lineas: int = 0
    lineas_con_costo: int = 0


@dataclass(frozen=True, slots=True)
class _Referencias:
    costos: CostosAcumulados
    factores: FactoresSinIva
    por_unidad: frozenset[str]


class AgroMonteriaService:
    def __init__(self, sesion: Session) -> None:
        self.sesion = sesion

    def listar(
        self,
        desde: date,
        hasta: date,
        limite: int | None,
        offset: int,
        fuente: FuenteVentasMonteria | None = None,
        item: str | None = None,
        cliente: str | None = None,
    ) -> AgroMonteriaResumen:
        """Líneas de Montería del rango, filtradas en memoria y valoradas a costo.

        `item` busca por subcadena, sin distinguir mayúsculas ni tildes, sobre
        `referencia - descripcion_item`, así que sirve el código o un trozo de
        la descripción; `cliente` busca igual sobre el nombre y el NIT. Las
        listas `items` y `clientes` se arman antes de filtrar para que los
        selectores no se vacíen al elegir uno. Los totales son de las filas
        filtradas, no de la página.

        El costo es el promedio unitario que SIESA reportó para ese día, el
        centro 302 y el ítem en `/ventas/agropecuaria`, ya ingerido en
        `agro_venta_lineas`. Si el día no está ingerido o SIESA no entregó
        costo, las columnas van en `None`, nunca en cero.

        Los ítems que el negocio marcó **por unidad** (Parametrización → Ítems
        por unidad) salen con `unidad_medida = "UND"` y sin kilos: el
        `Peso_kilo` del CSV es nominal (6 × 225 g), no pesado, igual que
        `KILOS_VENTA` lo anula en el resto de la unidad.

        **IVA.** El CSV solo trae `Valor_neto`, con impuesto. La venta sin IVA
        se obtiene multiplicándolo por la relación subtotal/neto que SIESA
        reportó en `/ventas/agropecuaria` para ese día, centro e ítem (es la
        tarifa del ítem: 102 500 / 107 625 en la butifarra, 1 en la canal); si
        ese día no está ingerido, la del ítem en el rango; si nada, se asume sin
        IVA. Precio unitario, costo % y margen se calculan sobre esa venta sin
        IVA, que es la misma base de Ventas TAT y Costos y margen.
        """
        origen_propio = fuente is None
        origen = fuente or FuenteVentasMonteria()
        filas: list[AgroMonteriaVentaSalida] = []
        items: set[str] = set()
        clientes: set[str] = set()
        acumulado = _Acumulado()
        indice_filtrado = 0
        respaldo_local = False
        busqueda_item = _clave_busqueda(item.strip()) if item and item.strip() else None
        busqueda_cliente = _clave_busqueda(cliente.strip()) if cliente and cliente.strip() else None
        try:
            try:
                registros = list(origen.obtener_ventas(desde, hasta))
            except ErrorFuenteMonteria:
                registros = self._leer_local(desde, hasta)
                if not registros:
                    raise
                respaldo_local = True
        finally:
            if origen_propio:
                origen.cerrar()

        referencias = _Referencias(
            costos=costos_unitarios_por_dia(self.sesion, desde, hasta),
            factores=self._factores_sin_iva(desde, hasta),
            por_unidad=self._items_por_unidad(),
        )

        for fila in registros:
            nombre_item = fila.item
            if nombre_item is not None:
                items.add(nombre_item)
            if fila.cliente is not None:
                clientes.add(fila.cliente)
            if not _coincide(busqueda_item, nombre_item):
                continue
            if not _coincide(busqueda_cliente, fila.cliente, fila.nit_cliente):
                continue

            salida = self._valorar(fila, referencias)
            subtotal = Decimal(salida.valor_subtotal)
            acumulado.cantidad += fila.cantidad
            if salida.unidad_medida == "UND":
                acumulado.unidades += fila.cantidad
            else:
                acumulado.kilos += fila.peso_kilo or CERO
            acumulado.subtotal += subtotal
            acumulado.neto += fila.valor_neto
            acumulado.lineas += 1
            if salida.costo_total is not None:
                acumulado.costo += salida.costo_total
                acumulado.subtotal_con_costo += subtotal
                acumulado.lineas_con_costo += 1
            dentro_de_pagina = indice_filtrado >= offset and (
                limite is None or indice_filtrado < offset + limite
            )
            if dentro_de_pagina:
                filas.append(salida)
            indice_filtrado += 1

        con_costo = acumulado.lineas_con_costo > 0
        total_margen = acumulado.subtotal_con_costo - acumulado.costo if con_costo else None
        return AgroMonteriaResumen(
            filas=filas,
            total_cantidad=acumulado.cantidad.quantize(MILESIMA),
            total_kilos=acumulado.kilos.quantize(MILESIMA),
            total_unidades=acumulado.unidades.quantize(MILESIMA),
            total_subtotal=acumulado.subtotal.quantize(CENTAVO),
            total_impuesto=(acumulado.neto - acumulado.subtotal).quantize(CENTAVO),
            total_neto=acumulado.neto.quantize(CENTAVO),
            total_costo=acumulado.costo.quantize(CENTAVO) if con_costo else None,
            total_margen=total_margen.quantize(CENTAVO) if total_margen is not None else None,
            costo_porcentaje=_porcentaje(acumulado.costo, acumulado.subtotal_con_costo)
            if con_costo
            else None,
            margen_porcentaje=_porcentaje(total_margen, acumulado.subtotal_con_costo)
            if total_margen is not None
            else None,
            lineas=acumulado.lineas,
            lineas_con_costo=acumulado.lineas_con_costo,
            items=sorted(items),
            clientes=sorted(clientes),
            respaldo_local=respaldo_local,
        )

    def _items_por_unidad(self) -> frozenset[str]:
        """Claves de los ítems que el negocio vende por unidad."""
        return frozenset(
            self.sesion.scalars(
                select(AgroDimension.clave).where(
                    AgroDimension.tipo == TipoDimension.ITEM.value,
                    AgroDimension.vendido_por_unidad.is_(True),
                )
            )
        )

    def _factores_sin_iva(self, desde: date, hasta: date) -> FactoresSinIva:
        """Subtotal y total neto de la venta ingerida, por `(fecha, centro, ítem)`
        y agregados por ítem en el rango (clave `(None, None, ítem)`)."""
        centro = aliased(AgroDimension)
        producto = aliased(AgroDimension)
        consulta = (
            select(
                AgroVentaLinea.fecha,
                centro.clave,
                producto.clave,
                func.sum(AgroVentaLinea.valor_subtotal),
                func.sum(AgroVentaLinea.total_neto),
            )
            .join(centro, centro.id == AgroVentaLinea.centro_id)
            .join(producto, producto.id == AgroVentaLinea.item_id)
            .where(AgroVentaLinea.fecha.between(desde, hasta), solo_venta())
            .group_by(AgroVentaLinea.fecha, centro.clave, producto.clave)
        )
        factores: FactoresSinIva = {}
        for fecha, clave_centro, clave_item, subtotal, neto in self.sesion.execute(consulta):
            subtotal_d = Decimal(subtotal)
            neto_d = Decimal(neto)
            factores[(fecha, clave_centro, clave_item)] = (subtotal_d, neto_d)
            previo = factores.get((None, None, clave_item), (CERO, CERO))
            factores[(None, None, clave_item)] = (previo[0] + subtotal_d, previo[1] + neto_d)
        return factores

    @staticmethod
    def _factor_sin_iva(
        factores: FactoresSinIva, fecha: date, centro: str, referencia: str | None
    ) -> Decimal:
        """Cuánto del neto es venta sin IVA; `1` si no hay con qué saberlo."""
        if referencia is None:
            return UNO
        for clave in ((fecha, centro, referencia), (None, None, referencia)):
            par = factores.get(clave)
            if par is not None and par[1] > 0 and par[0] > 0:
                return par[0] / par[1]
        return UNO

    @classmethod
    def _valorar(cls, fila: LineaMonteria, refs: _Referencias) -> AgroMonteriaVentaSalida:
        referencia = (
            normalizar_clave(TipoDimension.ITEM, fila.referencia) if fila.referencia else None
        )
        centro = normalizar_clave(TipoDimension.CENTRO_OPERACION, fila.co_id or CENTRO_MONTERIA)
        en_unidades = referencia is not None and referencia in refs.por_unidad
        factor = cls._factor_sin_iva(refs.factores, fila.fecha_documento, centro, referencia)
        subtotal = (fila.valor_neto * factor).quantize(CENTAVO)
        salida = AgroMonteriaVentaSalida(
            fecha_documento=fila.fecha_documento,
            nro_documento=fila.nro_documento,
            co_id=fila.co_id,
            nit_cliente=fila.nit_cliente,
            cliente=fila.cliente,
            referencia=fila.referencia,
            descripcion_item=fila.descripcion_item,
            item=fila.item,
            unidad_medida="UND" if en_unidades else "KG",
            cantidad=fila.cantidad,
            peso_kilo=None if en_unidades else fila.peso_kilo,
            valor_neto=fila.valor_neto,
            valor_subtotal=subtotal,
            impuesto=(fila.valor_neto - subtotal).quantize(CENTAVO),
            tipo_documento=fila.tipo_documento,
        )
        if fila.cantidad != 0:
            salida.precio_unitario = (subtotal / fila.cantidad).quantize(CENTAVO)
        if referencia is None:
            return salida
        acumulado = refs.costos.get((fila.fecha_documento, centro, referencia))
        if acumulado is None or acumulado[1] == 0:
            return salida
        costo_unitario = acumulado[0] / acumulado[1]
        costo_total = costo_unitario * fila.cantidad
        salida.costo_unitario = costo_unitario.quantize(CENTAVO)
        salida.costo_total = costo_total.quantize(CENTAVO)
        salida.margen = (subtotal - costo_total).quantize(CENTAVO)
        salida.costo_porcentaje = _porcentaje(costo_total, subtotal)
        salida.margen_porcentaje = _porcentaje(subtotal - costo_total, subtotal)
        return salida

    def _leer_local(self, desde: date, hasta: date) -> list[LineaMonteria]:
        filas = self.sesion.execute(
            select(AgroMonteriaVenta)
            .where(AgroMonteriaVenta.fecha_documento.between(desde, hasta))
            .order_by(AgroMonteriaVenta.fecha_documento, AgroMonteriaVenta.nro_documento)
        ).scalars()
        return [
            LineaMonteria(
                fecha_documento=fila.fecha_documento,
                nro_documento=fila.nro_documento,
                nit_cliente=fila.nit_cliente,
                cliente=fila.cliente,
                referencia=fila.referencia,
                descripcion_item=fila.descripcion_item,
                cantidad=Decimal(fila.cantidad),
                peso_kilo=Decimal(fila.peso_kilo) if fila.peso_kilo is not None else None,
                valor_neto=Decimal(fila.valor_neto),
                tipo_documento=fila.tipo_documento,
            )
            for fila in filas
        ]

    def ingerir(
        self, desde: date, hasta: date, fuente: FuenteVentasMonteria | None = None
    ) -> AgroMonteriaIngestaSalida:
        origen = fuente or FuenteVentasMonteria()
        corrida = AgroMonteriaCorrida(desde=desde, hasta=hasta)
        self.sesion.add(corrida)
        self.sesion.flush()
        try:
            filas = list(origen.obtener_ventas(desde, hasta))
        finally:
            if fuente is None:
                origen.cerrar()
        self.sesion.execute(
            delete(AgroMonteriaVenta).where(AgroMonteriaVenta.fecha_documento.between(desde, hasta))
        )
        self.sesion.add_all(
            [
                AgroMonteriaVenta(
                    corrida_id=corrida.id,
                    fecha_documento=fila.fecha_documento,
                    nro_documento=fila.nro_documento,
                    nit_cliente=fila.nit_cliente,
                    cliente=fila.cliente,
                    referencia=fila.referencia,
                    descripcion_item=fila.descripcion_item,
                    cantidad=fila.cantidad,
                    peso_kilo=fila.peso_kilo,
                    valor_neto=fila.valor_neto,
                    tipo_documento=fila.tipo_documento,
                )
                for fila in filas
            ]
        )
        corrida.filas_leidas = len(filas)
        corrida.filas_insertadas = len(filas)
        self.sesion.flush()
        return AgroMonteriaIngestaSalida(
            corrida_id=corrida.id,
            filas_leidas=len(filas),
            filas_insertadas=len(filas),
        )
