"""Foto diaria del costo promedio de inventario y precio de lista por producto.

Complementa —no reemplaza— el costo de facturación (`TotalCosto` de la t470):
ese es el que SIESA asignó al facturar y a veces sale de una bodega sin costo
registrado; este es el costo promedio del inventario a una fecha, y ponerlos
lado a lado es lo que deja ver dónde SIESA tiene el costo mal.

**Qué se captura.** Para cada producto (`TipoItem` distinto de SERVICIOS, que
no tiene inventario) vendido en el rango en cada centro de operación, el
`detalle-item` de la **bodega preferida** del centro (`SIGREP_AGRO_COSTOS_BODEGAS`)
y, si esa no registra costo positivo, de la primera bodega del centro que sí
lo registre. Se guarda la bodega usada: la cifra tiene que ser auditable
aunque la regla cambie.

**Cuándo.** Al terminar cada ingesta —con la fecha del último día cargado— y
por acción manual desde la pantalla de ingesta. La foto de un día se
reemplaza si se vuelve a capturar ese mismo día; las de otros días no se
tocan. Así el histórico crece hacia adelante sin reescribirse.

**Cómo se lee.** Para un corte, manda la última foto igual o anterior a él; si
el corte es anterior a toda foto, la primera que exista. Un corte de octubre
leído en diciembre usa la foto de octubre si la hay, y si no la más antigua.

La captura **no bloquea la ingesta**: un fallo de la API de costos deja la
corrida completada y anota el problema; la venta vale igual sin esta columna.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from time import perf_counter

from sqlalchemy import delete, func, or_, select, tuple_
from sqlalchemy.orm import Session

from app.core.config import Settings, obtener_settings
from app.core.errors import ErrorNoEncontrado
from app.core.logging import obtener_logger
from app.infrastructure.fuentes.agro_costos import (
    DetalleItemSiesa,
    FuenteCostosAgro,
    FuenteCostosSiesa,
    MovimientoInventario,
    ProductoSiesa,
)
from app.infrastructure.fuentes.agropecuaria import ConfiguracionAgro, ErrorFuenteAgro
from app.infrastructure.models.agro_costos import (
    AgroCostoInventario,
    AgroItemSiesa,
    AgroUltimoCostoEntrada,
)
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension, normalizar_clave
from app.infrastructure.models.mixins import ahora_utc
from app.schemas.agro import (
    EstadoCostosAgroSalida,
    ItemUnidadSalida,
    ResultadoCapturaCostosSalida,
)

logger = obtener_logger(__name__)

CERO = Decimal("0")

#: Tipos de ítem que no tienen inventario y por tanto no se consultan.
TIPOS_SIN_INVENTARIO = frozenset({"SERVICIOS", "IMPUESTO"})

#: Motivos de error que se devuelven en la respuesta, como mucho.
MAX_DETALLE_ERRORES = 10


@dataclass(slots=True)
class _Pendiente:
    item_id: int
    referencia: str
    centro_id: int
    co: str


@dataclass(slots=True)
class _Capturado:
    pendiente: _Pendiente
    bodega: str
    detalle: DetalleItemSiesa | None
    error: str | None = None


@dataclass(slots=True)
class _Conteo:
    productos: int = 0
    con_costo: int = 0
    sin_costo: int = 0
    sin_codigo: int = 0
    ultimo_costo: int = 0
    errores: int = 0
    detalle_errores: list[str] = field(default_factory=list)

    def anotar_error(self, motivo: str) -> None:
        self.errores += 1
        if len(self.detalle_errores) < MAX_DETALLE_ERRORES:
            self.detalle_errores.append(motivo[:300])


class AgroCostosService:
    """Captura y lectura de la foto de costos de inventario."""

    def __init__(
        self,
        sesion: Session,
        fuente: FuenteCostosAgro | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._sesion = sesion
        self._settings = settings or obtener_settings()
        self._fuente = fuente

    # ── Captura ───────────────────────────────────────────────────────────────

    def capturar(self, fecha: date, desde: date, hasta: date) -> ResultadoCapturaCostosSalida:
        """Toma la foto de `fecha` para lo vendido entre `desde` y `hasta`, y
        actualiza el último costo de ingreso de esos productos con el kardex.

        Las dos lecturas son independientes: si una falla, la otra se guarda
        igual y el motivo queda en `detalle_errores`. La foto solo se puede
        tomar **hoy** (`detalle-item` no responde para fechas pasadas); el
        kardex sí acepta cualquier rango.
        """
        inicio = perf_counter()
        bodegas_preferidas = self._settings.agro_bodegas_por_centro
        lista = self._settings.agro_costos_lista
        conteo = _Conteo()

        pendientes = self._pendientes(desde, hasta)
        conteo.productos = len({p.item_id for p in pendientes})
        if not pendientes:
            return self._resultado(fecha, desde, hasta, conteo, inicio)

        fuente = self._fuente_efectiva()
        try:
            try:
                conteo.ultimo_costo = self._actualizar_ultimo_costo(
                    fuente, pendientes, desde, hasta
                )
            except ErrorFuenteAgro as exc:
                conteo.anotar_error(f"kardex: {exc.mensaje}")

            if fecha < date.today():
                conteo.anotar_error(
                    "foto: detalle-item solo responde al corte de hoy; "
                    f"no se tomó la foto del {fecha.isoformat()}"
                )
                capturados: list[_Capturado] = []
            else:
                codigos = self._resolver_codigos(fuente, pendientes, fecha, conteo)
                orden_bodegas = self._orden_bodegas(
                    fuente, {p.co for p in pendientes}, bodegas_preferidas
                )
                con_codigo = [p for p in pendientes if p.item_id in codigos]

                def consultar(p: _Pendiente) -> _Capturado:
                    return self._consultar(
                        fuente, p, codigos[p.item_id], orden_bodegas.get(p.co, []), fecha
                    )

                with ThreadPoolExecutor(max_workers=self._settings.agro_costos_hilos) as hilos:
                    capturados = list(hilos.map(consultar, con_codigo))
        finally:
            cerrar = getattr(fuente, "cerrar", None)
            if self._fuente is None and callable(cerrar):
                cerrar()

        if capturados:
            self._guardar(fecha, capturados, lista, conteo)
        resultado = self._resultado(fecha, desde, hasta, conteo, inicio)
        logger.info(
            "agro_costos_capturados",
            fecha=fecha.isoformat(),
            productos=resultado.productos,
            con_costo=resultado.con_costo,
            sin_costo=resultado.sin_costo,
            sin_codigo=resultado.sin_codigo,
            ultimo_costo=resultado.ultimo_costo,
            errores=resultado.errores,
            duracion_ms=resultado.duracion_ms,
        )
        return resultado

    def _actualizar_ultimo_costo(
        self, fuente: FuenteCostosAgro, pendientes: list[_Pendiente], desde: date, hasta: date
    ) -> int:
        """Guarda el último ingreso real de cada (producto, centro) vendido.

        Lee el kardex desde **un mes antes** de `desde` hasta `hasta`: el último
        ingreso de un producto suele ser anterior al día en que se vende, y un
        rango de un solo día no lo encontraría. Se queda, por producto y
        centro, con la entrada más reciente que no sea traslado. Solo
        **avanza**: una fila guardada con fecha posterior no se pisa, para que
        recapturar un mes viejo no retroceda el costo vigente. Devuelve cuántos
        productos quedaron con último costo.
        """
        inicio_kardex = (desde.replace(day=1) - timedelta(days=1)).replace(day=1)
        movimientos = fuente.movimientos(inicio_kardex, hasta)
        por_co_item: dict[tuple[str, str], MovimientoInventario] = {}
        for mov in movimientos:
            if not mov.es_ingreso_real or mov.costo_unitario is None or mov.costo_unitario <= 0:
                continue
            clave = (mov.co, mov.referencia)
            actual = por_co_item.get(clave)
            if actual is None or (mov.fecha, mov.nro_docto) > (actual.fecha, actual.nro_docto):
                por_co_item[clave] = mov

        existentes = {
            (fila.item_id, fila.centro_id): fila
            for fila in self._sesion.execute(select(AgroUltimoCostoEntrada)).scalars()
        }
        ahora = ahora_utc()
        items_con_costo: set[int] = set()
        for p in pendientes:
            ultimo = por_co_item.get((p.co, p.referencia))
            if ultimo is None or ultimo.costo_unitario is None:
                continue
            items_con_costo.add(p.item_id)
            fila = existentes.get((p.item_id, p.centro_id))
            if fila is not None and (fila.fecha, fila.nro_docto) >= (
                ultimo.fecha,
                ultimo.nro_docto,
            ):
                continue
            if fila is None:
                fila = AgroUltimoCostoEntrada(item_id=p.item_id, centro_id=p.centro_id)
                self._sesion.add(fila)
                existentes[(p.item_id, p.centro_id)] = fila
            fila.fecha = ultimo.fecha
            fila.bodega = ultimo.bodega[:20]
            fila.tipo_docto = ultimo.tipo_docto[:10]
            fila.nro_docto = ultimo.nro_docto
            fila.cantidad = ultimo.cantidad
            fila.costo_total = ultimo.costo_total
            fila.costo_unitario = ultimo.costo_unitario.quantize(Decimal("0.01"))
            fila.actualizado_en = ahora
        self._sesion.flush()
        return len(items_con_costo)

    def _fuente_efectiva(self) -> FuenteCostosAgro:
        if self._fuente is not None:
            return self._fuente
        configuracion = ConfiguracionAgro.desde_settings(self._settings)
        return FuenteCostosSiesa(configuracion, self._settings.agro_costos_lista)

    def _pendientes(self, desde: date, hasta: date) -> list[_Pendiente]:
        """Pares (producto, centro) con venta en el rango, sin servicios."""
        item = AgroDimension
        centro = AgroDimension.__table__.alias("centro")
        tipo = AgroDimension.__table__.alias("tipo")
        filas = self._sesion.execute(
            select(item.id, item.clave, centro.c.id, centro.c.clave)
            .select_from(AgroVentaLinea)
            .join(item, item.id == AgroVentaLinea.item_id)
            .join(centro, centro.c.id == AgroVentaLinea.centro_id)
            .join(tipo, tipo.c.id == AgroVentaLinea.tipo_item_id)
            .where(
                AgroVentaLinea.fecha >= desde,
                AgroVentaLinea.fecha <= hasta,
                AgroVentaLinea.es_impuesto.is_(False),
                func.upper(tipo.c.nombre).not_in(TIPOS_SIN_INVENTARIO),
            )
            .group_by(item.id, item.clave, centro.c.id, centro.c.clave)
        ).all()
        return [
            _Pendiente(item_id=int(f[0]), referencia=str(f[1]), centro_id=int(f[2]), co=str(f[3]))
            for f in filas
        ]

    def _resolver_codigos(
        self,
        fuente: FuenteCostosAgro,
        pendientes: list[_Pendiente],
        fecha: date,
        conteo: _Conteo,
    ) -> dict[int, str]:
        """`item_id → codigo SIESA`, resolviendo por `/productos` lo que no esté cacheado."""
        por_item = {p.item_id: p.referencia for p in pendientes}
        cacheados = {
            fila.item_id: fila.codigo
            for fila in self._sesion.execute(
                select(AgroItemSiesa).where(AgroItemSiesa.item_id.in_(por_item.keys()))
            ).scalars()
        }
        faltantes = [
            (item_id, ref) for item_id, ref in por_item.items() if item_id not in cacheados
        ]

        def buscar(par: tuple[int, str]) -> tuple[int, str, ProductoSiesa | ErrorFuenteAgro | None]:
            item_id, referencia = par
            try:
                exactos = [
                    p for p in fuente.productos(referencia, fecha) if p.referencia == referencia
                ]
            except ErrorFuenteAgro as exc:
                return item_id, referencia, exc
            return item_id, referencia, (exactos[0] if exactos else None)

        with ThreadPoolExecutor(max_workers=self._settings.agro_costos_hilos) as hilos:
            resueltos = list(hilos.map(buscar, faltantes))

        for item_id, referencia, encontrado in resueltos:
            if isinstance(encontrado, ErrorFuenteAgro):
                conteo.anotar_error(f"{referencia}: {encontrado.mensaje}")
                continue
            if encontrado is None:
                conteo.sin_codigo += 1
                continue
            self._sesion.add(
                AgroItemSiesa(
                    item_id=item_id,
                    codigo=encontrado.codigo,
                    descripcion=encontrado.descripcion[:200] or None,
                    unidad=encontrado.unidad[:10] if encontrado.unidad else None,
                )
            )
            cacheados[item_id] = encontrado.codigo
        self._sesion.flush()
        return cacheados

    @staticmethod
    def _orden_bodegas(
        fuente: FuenteCostosAgro, centros: Iterable[str], preferidas: dict[str, str]
    ) -> dict[str, list[str]]:
        """Por centro, la bodega preferida primero y después las demás."""
        orden: dict[str, list[str]] = {}
        for co in sorted(centros):
            codigos = [b.codigo for b in fuente.bodegas(co)]
            preferida = preferidas.get(co)
            if preferida:
                codigos = [preferida] + [c for c in codigos if c != preferida]
            orden[co] = codigos
        return orden

    @staticmethod
    def _consultar(
        fuente: FuenteCostosAgro,
        pendiente: _Pendiente,
        codigo: str,
        bodegas: list[str],
        fecha: date,
    ) -> _Capturado:
        """La preferida y, si no registra costo, la primera que sí; nunca `lote`."""
        if not bodegas:
            return _Capturado(pendiente, "", None, "el centro no tiene bodegas")
        primero: DetalleItemSiesa | None = None
        try:
            for bodega in bodegas:
                detalle = fuente.detalle_item(pendiente.co, bodega, codigo, fecha)
                if primero is None:
                    primero = detalle
                if detalle.costo_valido:
                    return _Capturado(pendiente, bodega, detalle)
        except ErrorFuenteAgro as exc:
            return _Capturado(pendiente, bodegas[0], primero, exc.mensaje)
        # Ninguna bodega con costo: se guarda la preferida para conservar el
        # precio de lista y la existencia, con `tiene_costo = False`.
        return _Capturado(pendiente, bodegas[0], primero)

    def _guardar(
        self, fecha: date, capturados: list[_Capturado], lista: str, conteo: _Conteo
    ) -> None:
        pares = [(c.pendiente.item_id, c.pendiente.centro_id) for c in capturados if c.detalle]
        if pares:
            self._sesion.execute(
                delete(AgroCostoInventario).where(
                    AgroCostoInventario.fecha == fecha,
                    tuple_(AgroCostoInventario.item_id, AgroCostoInventario.centro_id).in_(pares),
                )
            )
        ahora = ahora_utc()
        # Los conteos son por producto, como `productos`: un producto vendido en
        # los dos centros cuenta una vez, con costo si lo tiene en alguno.
        items_con_costo: set[int] = set()
        items_vistos: set[int] = set()
        for capturado in capturados:
            if capturado.error:
                conteo.anotar_error(f"{capturado.pendiente.referencia}: {capturado.error}")
            detalle = capturado.detalle
            if detalle is None:
                continue
            valido = detalle.costo_valido
            items_vistos.add(capturado.pendiente.item_id)
            if valido:
                items_con_costo.add(capturado.pendiente.item_id)
            self._sesion.add(
                AgroCostoInventario(
                    fecha=fecha,
                    item_id=capturado.pendiente.item_id,
                    centro_id=capturado.pendiente.centro_id,
                    bodega=capturado.bodega[:20],
                    tiene_costo=valido,
                    costo_promedio=detalle.costo_promedio if valido else Decimal("0"),
                    precio_lista=detalle.precio_venta,
                    existencia=detalle.existencia,
                    lista=lista[:10],
                    capturado_en=ahora,
                )
            )
        conteo.con_costo = len(items_con_costo)
        conteo.sin_costo = len(items_vistos - items_con_costo)
        self._sesion.flush()

    def _resultado(
        self, fecha: date, desde: date, hasta: date, conteo: _Conteo, inicio: float
    ) -> ResultadoCapturaCostosSalida:
        return ResultadoCapturaCostosSalida(
            fecha=fecha,
            desde=desde,
            hasta=hasta,
            productos=conteo.productos,
            con_costo=conteo.con_costo,
            sin_costo=conteo.sin_costo,
            sin_codigo=conteo.sin_codigo,
            ultimo_costo=conteo.ultimo_costo,
            errores=conteo.errores,
            duracion_ms=int((perf_counter() - inicio) * 1000),
            bodegas=self._settings.agro_bodegas_por_centro,
            lista=self._settings.agro_costos_lista,
            detalle_errores=conteo.detalle_errores,
        )

    # ── Lectura ───────────────────────────────────────────────────────────────

    def estado(self) -> EstadoCostosAgroSalida:
        ultima = self._sesion.execute(select(func.max(AgroCostoInventario.fecha))).scalar()
        if ultima is None:
            return EstadoCostosAgroSalida(
                fecha=None,
                capturado_en=None,
                productos=0,
                con_costo=0,
                bodegas=self._settings.agro_bodegas_por_centro,
                lista=self._settings.agro_costos_lista,
            )
        fila = self._sesion.execute(
            select(
                func.max(AgroCostoInventario.capturado_en),
                func.count(func.distinct(AgroCostoInventario.item_id)),
            ).where(AgroCostoInventario.fecha == ultima)
        ).one()
        con_costo = self._sesion.execute(
            select(func.count(func.distinct(AgroCostoInventario.item_id))).where(
                AgroCostoInventario.fecha == ultima, AgroCostoInventario.tiene_costo.is_(True)
            )
        ).scalar()
        return EstadoCostosAgroSalida(
            fecha=ultima,
            capturado_en=fila[0],
            productos=int(fila[1] or 0),
            con_costo=int(con_costo or 0),
            bodegas=self._settings.agro_bodegas_por_centro,
            lista=self._settings.agro_costos_lista,
        )

    def fecha_foto(self, corte: date) -> date | None:
        """La foto que manda para un corte: última ≤ corte, o la primera si no hay."""
        anterior = self._sesion.execute(
            select(func.max(AgroCostoInventario.fecha)).where(AgroCostoInventario.fecha <= corte)
        ).scalar()
        if anterior is not None:
            return anterior
        return self._sesion.execute(select(func.min(AgroCostoInventario.fecha))).scalar()

    def costos_de_foto(self, fecha: date) -> dict[tuple[int, int], AgroCostoInventario]:
        """`(item_id, centro_id) → fila` de la foto de `fecha`."""
        filas = self._sesion.execute(
            select(AgroCostoInventario).where(AgroCostoInventario.fecha == fecha)
        ).scalars()
        return {(f.item_id, f.centro_id): f for f in filas}

    @staticmethod
    def agrupar_por_item(
        costos: dict[tuple[int, int], AgroCostoInventario],
    ) -> dict[int, dict[int, AgroCostoInventario]]:
        """`item_id → {centro_id → fila}`, para cruzar con los agregados del reporte."""
        por_item: dict[int, dict[int, AgroCostoInventario]] = defaultdict(dict)
        for (item_id, centro_id), fila in costos.items():
            por_item[item_id][centro_id] = fila
        return por_item

    def ultimos_costos(self) -> dict[int, dict[int, AgroUltimoCostoEntrada]]:
        """`item_id → {centro_id → último ingreso}` de todos los productos."""
        por_item: dict[int, dict[int, AgroUltimoCostoEntrada]] = defaultdict(dict)
        for fila in self._sesion.execute(select(AgroUltimoCostoEntrada)).scalars():
            por_item[fila.item_id][fila.centro_id] = fila
        return por_item

    # ── Ítems vendidos por unidad ─────────────────────────────────────────────

    def items_por_unidad(self, desde: date, hasta: date) -> list[ItemUnidadSalida]:
        """Los ítems candidatos a venderse por unidad, con lo que dice SIESA.

        Entran los que SIESA mueve en una UM distinta de kilos
        (`agro_items_siesa.unidad`) y los que el negocio ya marcó, con sus
        unidades y los kilos nominales que SIESA les puso entre `desde` y
        `hasta`; el cociente es el peso por unidad que SIESA asume (23 kg por
        víscera de res), que es lo que la pantalla deja ver para decidir.
        """
        ventas = {
            int(item_id): (Decimal(str(unidades or 0)), Decimal(str(kilos or 0)))
            for item_id, unidades, kilos in self._sesion.execute(
                select(
                    AgroVentaLinea.item_id,
                    func.sum(AgroVentaLinea.cantidad_inv),
                    func.sum(AgroVentaLinea.kilos_total),
                )
                .where(
                    AgroVentaLinea.fecha >= desde,
                    AgroVentaLinea.fecha <= hasta,
                    AgroVentaLinea.es_impuesto.is_(False),
                )
                .group_by(AgroVentaLinea.item_id)
            )
        }
        filas = self._sesion.execute(
            select(AgroDimension, AgroItemSiesa.unidad)
            .outerjoin(AgroItemSiesa, AgroItemSiesa.item_id == AgroDimension.id)
            .where(
                AgroDimension.tipo == TipoDimension.ITEM.value,
                or_(
                    AgroDimension.vendido_por_unidad.is_(True),
                    func.upper(func.coalesce(AgroItemSiesa.unidad, "KG")).notin_(
                        ("KG", "KGS", "KILO", "KILOS")
                    ),
                ),
            )
            .order_by(AgroDimension.nombre)
        ).all()
        salida: list[ItemUnidadSalida] = []
        for item, unidad_siesa in filas:
            unidades, kilos = ventas.get(item.id, (CERO, CERO))
            salida.append(
                ItemUnidadSalida(
                    clave=item.clave,
                    nombre=item.nombre,
                    unidad_siesa=unidad_siesa,
                    vendido_por_unidad=item.vendido_por_unidad,
                    unidades_vendidas=unidades,
                    kilos_siesa=kilos,
                    kilos_por_unidad=(
                        (kilos / unidades).quantize(Decimal("0.001")) if unidades else None
                    ),
                )
            )
        return salida

    def marcar_por_unidad(self, clave: str, vendido_por_unidad: bool) -> ItemUnidadSalida:
        """Activa o desactiva la venta por unidad de un ítem del catálogo."""
        item = self._sesion.scalar(
            select(AgroDimension).where(
                AgroDimension.tipo == TipoDimension.ITEM.value,
                AgroDimension.clave == normalizar_clave(TipoDimension.ITEM, clave),
            )
        )
        if item is None:
            raise ErrorNoEncontrado(f"No existe el ítem {clave!r} en el catálogo de Agropecuaria.")
        item.vendido_por_unidad = vendido_por_unidad
        self._sesion.flush()
        unidad_siesa = self._sesion.scalar(
            select(AgroItemSiesa.unidad).where(AgroItemSiesa.item_id == item.id)
        )
        return ItemUnidadSalida(
            clave=item.clave,
            nombre=item.nombre,
            unidad_siesa=unidad_siesa,
            vendido_por_unidad=item.vendido_por_unidad,
        )
