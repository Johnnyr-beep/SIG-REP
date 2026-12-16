from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, aliased

from app.domain.indicadores import redondear_porcentaje
from app.domain.normalizacion import sin_acentos
from app.infrastructure.fuentes.agro_tat import ErrorFuenteTat, FuenteVentasTat, LineaTat
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_tat import AgroTatCorrida, AgroTatVenta
from app.infrastructure.models.agro_venta import AgroVentaLinea, solo_venta
from app.infrastructure.models.agro_vocabulario import TipoDimension, normalizar_clave
from app.schemas.agro_tat import AgroTatIngestaSalida, AgroTatResumen, AgroTatVentaSalida

CERO = Decimal(0)
CENTAVO = Decimal("0.01")


def _porcentaje(parte: Decimal | None, total: Decimal) -> Decimal | None:
    if parte is None or total == 0:
        return None
    return redondear_porcentaje(parte / total)


def _clave_busqueda(texto: str) -> str:
    return sin_acentos(texto).casefold()


def _coincide(busqueda: str | None, *campos: str | None) -> bool:
    if busqueda is None:
        return True
    return any(campo is not None and busqueda in _clave_busqueda(campo) for campo in campos)


def _referencia_item(item: str | None) -> str | None:
    """`1331` de `1331 - LOMO FINO* SI - 71391`: la clave del ítem en `agro_dimensiones`."""
    if not item:
        return None
    referencia = item.split(" - ", 1)[0].strip()
    return normalizar_clave(TipoDimension.ITEM, referencia) if referencia else None


def _centro(co_id: str | None) -> str | None:
    return normalizar_clave(TipoDimension.CENTRO_OPERACION, co_id) if co_id else None


#: `(fecha, centro, ítem)` → (costo acumulado, cantidad acumulada).
CostosAcumulados = dict[tuple[date, str | None, str], tuple[Decimal, Decimal]]


def costos_unitarios_por_dia(sesion: Session, desde: date, hasta: date) -> CostosAcumulados:
    """Costo y cantidad de la venta ingerida por `(fecha, centro, ítem)`.

    Solo líneas de venta con costo conocido (`solo_venta()` y
    `total_costo IS NOT NULL`); la ausencia de clave significa «sin costo».
    La clave con centro `None` agrega los centros, para líneas que no traen
    `co_id`. Lo comparten Ventas TAT y Ventas Montería, que valoran al mismo
    costo con el que Costos y margen publica el margen.
    """
    centro = aliased(AgroDimension)
    producto = aliased(AgroDimension)
    consulta = (
        select(
            AgroVentaLinea.fecha,
            centro.clave,
            producto.clave,
            func.sum(AgroVentaLinea.total_costo),
            func.sum(AgroVentaLinea.cantidad_inv),
        )
        .join(centro, centro.id == AgroVentaLinea.centro_id)
        .join(producto, producto.id == AgroVentaLinea.item_id)
        .where(
            AgroVentaLinea.fecha.between(desde, hasta),
            solo_venta(),
            AgroVentaLinea.total_costo.is_not(None),
        )
        .group_by(AgroVentaLinea.fecha, centro.clave, producto.clave)
    )
    costos: CostosAcumulados = {}
    for fecha, clave_centro, clave_item, costo, cantidad in sesion.execute(consulta):
        costo_d = Decimal(costo)
        cantidad_d = Decimal(cantidad)
        costos[(fecha, clave_centro, clave_item)] = (costo_d, cantidad_d)
        previo = costos.get((fecha, None, clave_item), (CERO, CERO))
        costos[(fecha, None, clave_item)] = (previo[0] + costo_d, previo[1] + cantidad_d)
    return costos


@dataclass(slots=True)
class _Acumulado:
    cantidad: Decimal = CERO
    subtotal: Decimal = CERO
    costo: Decimal = CERO
    subtotal_con_costo: Decimal = CERO
    lineas: int = 0
    lineas_con_costo: int = 0


class AgroTatService:
    def __init__(self, sesion: Session) -> None:
        self.sesion = sesion

    def listar(
        self,
        desde: date,
        hasta: date,
        tipo_comercial: str | None,
        limite: int | None,
        offset: int,
        fuente: FuenteVentasTat | None = None,
        item: str | None = None,
        cliente: str | None = None,
    ) -> AgroTatResumen:
        """Líneas del rango, filtradas en memoria y valoradas a costo.

        `tipo_comercial` exige coincidencia exacta con la columna; `item` busca
        por subcadena, sin distinguir mayúsculas ni tildes, sobre esa misma
        columna, que es donde SIESA entrega el ítem (`1331 - LOMO FINO ...`), así
        que sirve tanto el código como un trozo de la descripción. `cliente`
        busca igual sobre razón social, NIT y sucursal. Las listas `items` y
        `clientes` se arman antes de filtrar para que los selectores no se
        vacíen al elegir uno.

        El costo no viene en el CSV TAT: la factura `1FE` no mueve inventario
        en SIESA (lo mueve la remisión) y el t470 no se puede cruzar por
        documento. Se toma el costo promedio unitario que SIESA reportó para
        ese **día, centro e ítem** en `/ventas/agropecuaria`, ya ingerido en
        `agro_venta_lineas`, y se multiplica por la cantidad de la línea. Es el
        mismo costo con el que Costos y margen publica el margen, así que las
        dos pantallas cuadran entre sí. Si el día no está ingerido o SIESA no
        entregó costo, las columnas van en `None`, nunca en cero.
        """
        origen_propio = fuente is None
        origen = fuente or FuenteVentasTat()
        filas: list[AgroTatVentaSalida] = []
        tipos_comerciales: set[str] = set()
        clientes: set[str] = set()
        acumulado = _Acumulado()
        indice_filtrado = 0
        respaldo_local = False
        busqueda_item = _clave_busqueda(item.strip()) if item and item.strip() else None
        busqueda_cliente = _clave_busqueda(cliente.strip()) if cliente and cliente.strip() else None
        try:
            try:
                filas_fuente = origen.obtener_ventas(desde, hasta)
                registros = list(filas_fuente)
            except ErrorFuenteTat:
                registros = self._leer_local(desde, hasta)
                if not registros:
                    raise
                respaldo_local = True
        finally:
            if origen_propio:
                origen.cerrar()

        costos = self._costos_unitarios(desde, hasta)

        for fila in registros:
            if fila.tipo_comercial is not None:
                tipos_comerciales.add(fila.tipo_comercial)
            if fila.razon_social_cliente is not None:
                clientes.add(fila.razon_social_cliente)
            if tipo_comercial is not None and fila.tipo_comercial != tipo_comercial:
                continue
            if not _coincide(busqueda_item, fila.tipo_comercial):
                continue
            if not _coincide(
                busqueda_cliente,
                fila.razon_social_cliente,
                fila.cliente_factura,
                fila.descripcion_sucursal,
            ):
                continue

            salida = self._valorar(fila, costos)
            acumulado.cantidad += fila.cantidad_inv
            acumulado.subtotal += fila.valor_subtotal
            acumulado.lineas += 1
            if salida.costo_total is not None:
                acumulado.costo += salida.costo_total
                acumulado.subtotal_con_costo += fila.valor_subtotal
                acumulado.lineas_con_costo += 1
            dentro_de_pagina = indice_filtrado >= offset and (
                limite is None or indice_filtrado < offset + limite
            )
            if dentro_de_pagina:
                filas.append(salida)
            indice_filtrado += 1

        items = sorted(tipos_comerciales)
        con_costo = acumulado.lineas_con_costo > 0
        total_margen = acumulado.subtotal_con_costo - acumulado.costo if con_costo else None
        return AgroTatResumen(
            filas=filas,
            total_cantidad=acumulado.cantidad.quantize(Decimal("0.001")),
            total_subtotal=acumulado.subtotal.quantize(Decimal("0.01")),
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
            tipos_comerciales=items,
            items=items,
            clientes=sorted(clientes),
            respaldo_local=respaldo_local,
        )

    def _costos_unitarios(self, desde: date, hasta: date) -> CostosAcumulados:
        return costos_unitarios_por_dia(self.sesion, desde, hasta)

    @staticmethod
    def _valorar(fila: LineaTat, costos: CostosAcumulados) -> AgroTatVentaSalida:
        salida = AgroTatVentaSalida.model_validate(fila)
        if fila.cantidad_inv != 0:
            salida.precio_unitario = (fila.valor_subtotal / fila.cantidad_inv).quantize(CENTAVO)
        referencia = _referencia_item(fila.tipo_comercial)
        if referencia is None:
            return salida
        clave = (fila.fecha_documento, _centro(fila.co_id), referencia)
        acumulado = costos.get(clave)
        if acumulado is None and clave[1] is not None:
            acumulado = costos.get((fila.fecha_documento, None, referencia))
        if acumulado is None or acumulado[1] == 0:
            return salida
        costo_unitario = acumulado[0] / acumulado[1]
        costo_total = costo_unitario * fila.cantidad_inv
        salida.costo_unitario = costo_unitario.quantize(CENTAVO)
        salida.costo_total = costo_total.quantize(CENTAVO)
        salida.margen = (fila.valor_subtotal - costo_total).quantize(CENTAVO)
        salida.costo_porcentaje = _porcentaje(costo_total, fila.valor_subtotal)
        salida.margen_porcentaje = _porcentaje(
            fila.valor_subtotal - costo_total, fila.valor_subtotal
        )
        return salida

    def _leer_local(self, desde: date, hasta: date) -> list[LineaTat]:
        filas = self.sesion.execute(
            select(AgroTatVenta)
            .where(AgroTatVenta.fecha_documento.between(desde, hasta))
            .order_by(AgroTatVenta.fecha_documento, AgroTatVenta.nro_documento)
        ).scalars()
        return [
            LineaTat(
                fecha_documento=fila.fecha_documento,
                hora_documento=fila.hora_documento,
                nro_documento=fila.nro_documento,
                tipo_comercial=fila.tipo_comercial,
                cliente_factura=fila.cliente_factura,
                razon_social_cliente=fila.razon_social_cliente,
                codigo_sucursal=fila.codigo_sucursal,
                descripcion_sucursal=fila.descripcion_sucursal,
                direccion_sucursal=fila.direccion_sucursal,
                cantidad_inv=Decimal(fila.cantidad_inv),
                valor_subtotal=Decimal(fila.valor_subtotal),
            )
            for fila in filas
        ]

    def ingerir(
        self, desde: date, hasta: date, fuente: FuenteVentasTat | None = None
    ) -> AgroTatIngestaSalida:
        origen = fuente or FuenteVentasTat()
        corrida = AgroTatCorrida(desde=desde, hasta=hasta)
        self.sesion.add(corrida)
        self.sesion.flush()
        try:
            filas = list(origen.obtener_ventas(desde, hasta))
        finally:
            if fuente is None:
                origen.cerrar()
        self.sesion.execute(
            delete(AgroTatVenta).where(AgroTatVenta.fecha_documento.between(desde, hasta))
        )
        self.sesion.add_all(
            [
                AgroTatVenta(
                    corrida_id=corrida.id,
                    fecha_documento=fila.fecha_documento,
                    hora_documento=fila.hora_documento,
                    nro_documento=fila.nro_documento,
                    tipo_comercial=fila.tipo_comercial,
                    cliente_factura=fila.cliente_factura,
                    razon_social_cliente=fila.razon_social_cliente,
                    codigo_sucursal=fila.codigo_sucursal,
                    descripcion_sucursal=fila.descripcion_sucursal,
                    direccion_sucursal=fila.direccion_sucursal,
                    cantidad_inv=fila.cantidad_inv,
                    valor_subtotal=fila.valor_subtotal,
                )
                for fila in filas
            ]
        )
        corrida.filas_leidas = len(filas)
        corrida.filas_insertadas = len(filas)
        self.sesion.flush()
        return AgroTatIngestaSalida(
            corrida_id=corrida.id,
            filas_leidas=len(filas),
            filas_insertadas=len(filas),
        )
