"""Reportes de la unidad Agropecuaria: resumen, cruces y venta diaria (§4 y §6).

Su trabajo es siempre el mismo en los tres reportes: agregar el detalle de
venta, cruzarlo con el presupuesto de **su** dimensión y con el calendario, y
entregarle al dominio los insumos para que calcule los indicadores. **Aquí no se
calcula ningún indicador a mano**: todos salen de `app.domain.indicadores`, que
es donde están escritos, probados y documentados. Las fórmulas de agropecuaria
son exactamente las mismas que las de carnes —cumplimiento, ideal, brecha,
proyección, venta diaria requerida, margen ponderado— y reescribirlas sería
crear una segunda verdad.

── Las cinco reglas que gobiernan este archivo ───────────────────────────────

**1. El impuesto no suma, nunca.** Toda consulta lleva
`es_impuesto IS FALSE`, y la lleva porque está en `_filtros_base`, que es el
único sitio donde se construye el `WHERE`. Las filas de `TipoItem = IMPUESTO`
están guardadas —para poder conciliar con el origen— y no son venta: son
recaudo a nombre de terceros. Lo excluido se publica aparte, en
`ConciliacionAgro`, para que la diferencia contra el ERP tenga explicación.

**2. El cumplimiento se calcula DENTRO de una dimensión.** El presupuesto llega
como un `PlanPresupuesto` de una sola dimensión y nunca como un número suelto;
ver `agro_presupuesto_service`. Los ejes que no se presupuestan —cliente, grupo,
tipo de ítem— publican venta, kilos y margen, y todo lo que depende de la meta
viaja vacío. Vacío es información: dice que ahí no hay vara.

**3. Los porcentajes se recalculan sobre los totales, jamás se promedian** (§7).
Cada nivel vuelve a llamar a `calcular_indicadores` con sus propias sumas.

**4. Una sola línea sin costo deja al agregado sin margen calculable** (§4.4).
`SUM(total_costo)` ignora los nulos en silencio, así que la suma sola no
distingue «costó 100» de «no sé cuánto costó». `COUNT(*)` frente a
`COUNT(total_costo)` sí, y esa comparación se resuelve en la misma pasada.

**5. Lo que llega vacío se publica, no se descarta.** `SIN GRUPO` es una fila
más del reporte y sale con el 22 % de la venta que le corresponde. Filtrarla
haría que el eje «grupo» sumara menos que el eje «especie» y nadie sabría por
qué.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import cast

from sqlalchemy import ColumnElement, Select, case, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.application.services.agro_calendario_service import AgroCalendarioService, DiasCentro
from app.application.services.agro_costos_service import AgroCostosService
from app.application.services.agro_ingesta_service import totales_impuesto
from app.application.services.agro_presupuesto_service import (
    AgroPresupuestoService,
    PlanPresupuesto,
)
from app.application.services.periodos import fecha_corte_efectiva, obtener_periodo
from app.application.services.reportes_service import (
    MAX_DIAS_RANGO,
    ErrorRangoExcesivo,
    ErrorRangoInvertido,
)
from app.core.config import obtener_settings
from app.core.errors import ErrorValidacion
from app.domain.calendario import presupuesto_diario
from app.domain.enums import Medida
from app.domain.indicadores import (
    InsumosIndicadores,
    calcular_indicadores,
    dividir,
    margen_porcentaje,
    redondear,
    redondear_no_nulo,
    redondear_porcentaje,
)
from app.domain.semaforo import UmbralesSemaforo
from app.infrastructure.fuentes.agro_documentos import ConteoDocumentos
from app.infrastructure.fuentes.agro_vendedores_clases import obtener_vendedores_clases
from app.infrastructure.fuentes.agropecuaria import ConfiguracionAgro, ErrorFuenteAgro
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_presupuesto_mensual import AgroPptoMensualDetalle
from app.infrastructure.models.agro_venta import AgroVentaLinea, solo_venta
from app.infrastructure.models.agro_vocabulario import (
    DimensionPresupuesto,
    EjeCruce,
    EjeResumen,
    TipoDimension,
    normalizar_clave,
    normalizar_etiqueta,
    sin_acentos,
)
from app.infrastructure.models.periodo import Periodo
from app.schemas.agro import (
    CategoriaVentaComercialAgro,
    CentroSeguimientoAgro,
    ConciliacionAgro,
    DesgloseDiaAgro,
    FilaCostoAgro,
    FilaCruceAgro,
    FilaCuboAgro,
    FilaDetalleVentaComercialAgro,
    FilaResumenAgro,
    FilaSerieAgro,
    FilaVentaComercialAgro,
    FilaVentaDiariaAgro,
    FotoCostosAgro,
    IndicadoresAgro,
    MesSerieAgro,
    NodoJerarquiaAgro,
    ParametrosCalculoAgro,
    PuntoComparativoDiarioCruce,
    RespuestaComparativoDiarioCruce,
    RespuestaCostosAgro,
    RespuestaCruceAgro,
    RespuestaCuboAgro,
    RespuestaDetalleVentaComercialAgro,
    RespuestaJerarquiaCruceAgro,
    RespuestaResumenAgro,
    RespuestaSeguimientoDiarioAgro,
    RespuestaSerieMensualAgro,
    RespuestaVentaDiariaAgro,
    RespuestaVentasComercialesAgro,
    TotalesVentaDiariaAgro,
)

CERO = Decimal("0")


@dataclass(frozen=True, slots=True)
class _Inventario:
    """Columnas complementarias de costo de inventario de una fila de producto."""

    costo_kilo: Decimal | None = None
    costo: Decimal | None = None
    precio_kilo: Decimal | None = None
    diferencia: Decimal | None = None
    alerta: bool = False


DIRECTORES_COMERCIALES = ("CCT", "MAY", "MON", "OFI", "TAT")
PROYECTOS_COMERCIALES = ("NAM_NAM", "AGROINDUSTRIAL", "OTROS")


def clasificar_proyecto_agro(tipo_comercial: str | None) -> tuple[str, str]:
    """Clasifica el proyecto desde el tipo comercial sin persistir una dimensión nueva."""
    texto = sin_acentos(normalizar_etiqueta(tipo_comercial) or "").upper()
    if "NAM" in texto:
        return "NAM_NAM", "Ñam Ñam"
    if "AGROIND" in texto:
        return "AGROINDUSTRIAL", "Agroindustrial"
    return "OTROS", "Otros"


def clasificar_director_agro(codigo_vendedor: str | None, mapa: dict[str, str]) -> str:
    """Resuelve el vendedor a una de las clases CCT/MAY/MON/OFI/TAT."""
    clave = normalizar_etiqueta(codigo_vendedor)
    if clave is None:
        return "OTROS"
    clase = mapa.get(clave)
    if clase is None:
        clase = mapa.get(clave.upper())
    return clase if clase in DIRECTORES_COMERCIALES else "OTROS"


#: Columna de `agro_venta_lineas` que corresponde a cada dimensión. Es el único
#: sitio donde se traduce un eje pedido por la API a una columna de la base: con
#: el mapa en un solo lugar, añadir un eje es una línea y no una cadena de
#: `if` repartida por tres métodos.
COLUMNA_DIMENSION: dict[TipoDimension, InstrumentedAttribute[int]] = {
    TipoDimension.CENTRO_OPERACION: AgroVentaLinea.centro_id,
    TipoDimension.TIPO_ITEM: AgroVentaLinea.tipo_item_id,
    TipoDimension.ESPECIE: AgroVentaLinea.especie_id,
    TipoDimension.TIPO_COMERCIAL: AgroVentaLinea.tipo_comercial_id,
    TipoDimension.GRUPO: AgroVentaLinea.grupo_id,
    TipoDimension.VENDEDOR: AgroVentaLinea.vendedor_id,
    TipoDimension.CLIENTE: AgroVentaLinea.cliente_id,
    TipoDimension.ITEM: AgroVentaLinea.item_id,
}

#: **La venta.** El negocio la definió **sin impuesto**: `ValorSubtotal`
#: (bruto − descuentos). `TotalNeto` arrastra en algunas líneas importes que
#: no son venta —en nov-2026, +$60,6 M sobre 896 líneas, casi todo en
#: servicios— y por eso dejó de ser la medida. Cambiarla es cambiar **esta
#: línea**; los otros tres importes siguen persistidos (ver `agro_venta.py`).
COLUMNA_VENTA = AgroVentaLinea.valor_subtotal

#: Los ítems que el negocio vende **por unidad** (`agro_dimensiones.vendido_por_unidad`).
ITEMS_POR_UNIDAD = select(AgroDimension.id).where(
    AgroDimension.tipo == TipoDimension.ITEM.value,
    AgroDimension.vendido_por_unidad.is_(True),
)

#: **Los kilos que cuentan.** `KilosTotal` tal cual, salvo en los ítems vendidos
#: por unidad, donde SIESA pone un peso nominal por unidad que no es un kilo
#: pesado: ahí la línea aporta cero. Toda agregación en kilos de esta unidad
#: pasa por aquí; la conciliación con el origen (`agro_ingesta_service`) es la
#: única que suma `kilos_total` crudo, porque compara contra SIESA.
KILOS_VENTA = case(
    (AgroVentaLinea.item_id.in_(ITEMS_POR_UNIDAD), CERO), else_=AgroVentaLinea.kilos_total
)

#: Las siete columnas con las que se arma un `TotalesAgro` desde un `GROUP BY`.
#:
#: Las dos del medio son el indicador de costo completo: `COUNT(*)` cuenta las
#: líneas del grupo y `COUNT(total_costo)` **no cuenta los nulos**, así que son
#: iguales si y solo si todas las líneas traen costo. Se resuelve en la base y
#: en la misma pasada —una consulta aparte para preguntarlo sería otro barrido—
#: y funciona igual en PostgreSQL, SQL Server y SQLite, que es más de lo que se
#: puede decir de `FILTER (WHERE ...)`.
COLUMNAS_TOTALES = (
    func.sum(COLUMNA_VENTA),
    func.sum(KILOS_VENTA),
    func.sum(AgroVentaLinea.cantidad_inv),
    func.sum(AgroVentaLinea.total_costo),
    func.count(),
    func.count(AgroVentaLinea.total_costo),
    func.sum(AgroVentaLinea.lineas_facturadas),
)


def _dec(valor: object) -> Decimal:
    """Un agregado de la base a `Decimal`. `NULL` es cero al sumar."""
    return Decimal(str(valor)) if valor is not None else Decimal("0")


def _ent(valor: object) -> int:
    """Un conteo de la base a `int`. `NULL` es cero."""
    return int(str(valor)) if valor is not None else 0


#: Que magnitud se pondera al agregar varios centros: dias habiles, dias
#: trabajados o el ideal de cada uno.
type _Magnitud = Callable[[DiasCentro], Decimal | None]


@dataclass
class TotalesAgro:
    """Sumas de un corte. Mutable a propósito: se acumula sobre él."""

    valor: Decimal = CERO
    kilos: Decimal = CERO
    cantidad: Decimal = CERO
    costo: Decimal = CERO
    #: ¿Traen costo **todas** las líneas que se sumaron aquí? Basta una sin
    #: costo para que el conjunto entero deje de tener margen calculable, por
    #: eso se propaga con `and` al agregar (§4.4).
    costo_completo: bool = True
    lineas: int = 0

    def sumar(self, otro: TotalesAgro) -> None:
        self.valor += otro.valor
        self.kilos += otro.kilos
        self.cantidad += otro.cantidad
        self.costo += otro.costo
        self.costo_completo = self.costo_completo and otro.costo_completo
        self.lineas += otro.lineas

    def medida(self, medida: Medida) -> Decimal:
        return self.valor if medida is Medida.VALOR else self.kilos


#: Los doce meses, siempre los doce y siempre en orden. La serie anual publica
#: columna para todos, incluidos los que no existen todavía en `periodos`: una
#: rejilla de doce columnas que a veces trae ocho se lee como una rejilla rota.
_MESES: tuple[int, ...] = tuple(range(1, 13))


def _sumar_completo(valores: Iterable[Decimal | None]) -> Decimal | None:
    """Suma que **se rinde si falta un término**, y también con la lista vacía.

    Es la regla de §7 aplicada al año: sumar solo los meses que tienen meta
    publicaría un presupuesto anual más bajo que el real con toda la pinta de
    estar completo, y con él un cumplimiento por encima del 100 % que nadie
    podría explicar. Vacío dice «esto no se puede sumar todavía».
    """
    total = CERO
    alguno = False
    for valor in valores:
        if valor is None:
            return None
        total += valor
        alguno = True
    return total if alguno else None


@dataclass(frozen=True, slots=True)
class _InsumoMes:
    """Los insumos de un mes de la serie anual, antes de calcular indicadores.

    Separa el acopio del cálculo: quien lo llena decide de dónde salen los días
    y la meta —del centro o de la compañía, del miembro o del consolidado— y
    `_publicar_mes` no tiene que saberlo.
    """

    mes: int
    #: `False` cuando el mes no tiene fila en `periodos`. No es lo mismo que un
    #: mes sin venta: aquel está abierto y no vendió, y este no existe.
    abierto: bool = False
    valor: Decimal = CERO
    kilos: Decimal = CERO
    meta_valor: Decimal | None = None
    meta_kilos: Decimal | None = None
    dias_habiles: Decimal | None = None
    dias_trabajados: Decimal | None = None
    ideal_agregado: Decimal | None = None

    @staticmethod
    def anual(meses: Sequence[_InsumoMes]) -> _InsumoMes:
        """Los doce meses en uno: el año, sumado y sin promediar ningún ratio.

        La venta suma los doce meses, porque la venta del año es la venta del
        año. Las magnitudes que pueden faltar —las dos metas y los dos días—
        solo suman los meses **abiertos** y se rinden si a alguno le falta el
        término; ver `_sumar_completo`.

        `ideal_agregado` se deja vacío a propósito: en el año el ideal es
        `Σ T / Σ H`, que es lo que calcula el dominio cuando no se le pasa uno
        ponderado. Ponderar por presupuesto tiene sentido entre centros con
        calendarios distintos, no entre los doce meses del mismo calendario.
        """
        abiertos = [mes for mes in meses if mes.abierto]
        return _InsumoMes(
            mes=0,
            abierto=bool(abiertos),
            valor=sum((mes.valor for mes in meses), start=CERO),
            kilos=sum((mes.kilos for mes in meses), start=CERO),
            meta_valor=_sumar_completo(mes.meta_valor for mes in abiertos),
            meta_kilos=_sumar_completo(mes.meta_kilos for mes in abiertos),
            dias_habiles=_sumar_completo(mes.dias_habiles for mes in abiertos),
            dias_trabajados=_sumar_completo(mes.dias_trabajados for mes in abiertos),
        )


@dataclass
class TotalesCuboAgro:
    """Sumas de un corte del cubo: todas las medidas que trae la fuente.

    A diferencia de `TotalesAgro`, incluye `valor_bruto` y `valor_subtotal`,
    que el cubo publica como columnas independientes para que la pantalla pueda
    mostrar la cadena `bruto - descuentos = subtotal` del ERP.
    """

    valor_neto: Decimal = CERO
    kilos: Decimal = CERO
    cantidad: Decimal = CERO
    valor_bruto: Decimal = CERO
    valor_subtotal: Decimal = CERO
    costo: Decimal = CERO
    costo_completo: bool = True
    utilidad_bruta: Decimal | None = None
    utilidad_completa: bool = True
    lineas: int = 0

    def sumar(self, otro: TotalesCuboAgro) -> None:
        self.valor_neto += otro.valor_neto
        self.kilos += otro.kilos
        self.cantidad += otro.cantidad
        self.valor_bruto += otro.valor_bruto
        self.valor_subtotal += otro.valor_subtotal
        self.costo += otro.costo
        self.costo_completo = self.costo_completo and otro.costo_completo
        self.lineas += otro.lineas
        self.utilidad_completa = self.utilidad_completa and otro.utilidad_completa
        if otro.utilidad_bruta is not None:
            self.utilidad_bruta = (self.utilidad_bruta or CERO) + otro.utilidad_bruta


def _totales_de(fila: Sequence[object]) -> TotalesAgro:
    """Una fila de `COLUMNAS_TOTALES` a `TotalesAgro`."""
    valor, kilos, cantidad, costo, lineas, con_costo, facturadas = fila
    return TotalesAgro(
        valor=_dec(valor),
        kilos=_dec(kilos),
        cantidad=_dec(cantidad),
        costo=_dec(costo),
        costo_completo=_ent(lineas) == _ent(con_costo),
        lineas=_ent(facturadas),
    )


@dataclass(frozen=True, slots=True)
class FiltrosAgro:
    """Los filtros comunes a los tres reportes agropecuarios."""

    periodo: str
    hasta: date | None = None
    medida: Medida = Medida.VALOR
    #: Códigos de centro de operación pedidos (`301`, `302`). `None` = todos.
    #: **Estrecha, nunca ensancha**: es un filtro de pantalla, no de permisos.
    centros: tuple[str, ...] | None = None
    #: Claves de tipo de ítem, especie y tipo comercial pedidas (`BIENES`,
    #: `RES`, `CORTE`…). `None` = todas. Misma regla que `centros`: se aplican
    #: en el `WHERE` único de la venta y en ningún otro sitio.
    tipos_item: tuple[str, ...] | None = None
    especies: tuple[str, ...] | None = None
    tipos_comerciales: tuple[str, ...] | None = None
    #: Primer día del rango de la venta diaria. `None` mantiene el modo por
    #: período: del día 1 a la fecha de corte.
    desde: date | None = None


@dataclass
class _Contexto:
    """Todo lo que hace falta para armar cualquier reporte del período."""

    periodo: Periodo
    fecha_corte: date
    medida: Medida
    umbrales: UmbralesSemaforo
    #: Catálogo entero de dimensiones, `{id: fila}`. Son ~900 miembros: caben en
    #: memoria y evitan tres `JOIN` a la misma tabla en el cruce de tres ejes.
    catalogo: dict[int, AgroDimension]
    dias: dict[int, DiasCentro]
    filtros: FiltrosAgro
    #: `id` de los centros pedidos, o `None` si no se filtró.
    centros_pedidos: list[int] | None = None
    #: `id` de los miembros pedidos en los filtros de catálogo (tipo de ítem,
    #: especie, tipo comercial), por tipo de dimensión. Solo las dimensiones
    #: filtradas aparecen; una lista vacía significa «ninguna fila coincide».
    miembros_pedidos: dict[TipoDimension, list[int]] = field(default_factory=dict)
    _planes: dict[DimensionPresupuesto, PlanPresupuesto] = field(default_factory=dict)


class AgroReportesService:
    """Armado de los reportes gerenciales de la unidad agropecuaria."""

    def __init__(self, sesion: Session) -> None:
        self._sesion = sesion
        self._settings = obtener_settings()
        self._umbrales = UmbralesSemaforo(factor_amarillo=self._settings.factor_semaforo_amarillo)
        self._presupuesto = AgroPresupuestoService(sesion)

    # ── Resumen por cualquiera de los siete ejes ──────────────────────────────

    def costos_margen(self, filtros: FiltrosAgro) -> RespuestaCostosAgro:
        """Costos, venta e impuesto por consolidado y tres desglose de lectura."""

        ctx = self._contexto(filtros)

        impuesto, _, _ = totales_impuesto(
            self._sesion,
            ctx.periodo.id,
            ctx.fecha_corte,
        )

        # Foto de costos de inventario que manda para este corte, último costo de
        # ingreso por producto, y kilos por (centro, producto) para ponderar.
        costos_srv = AgroCostosService(self._sesion, settings=self._settings)
        fecha_foto = costos_srv.fecha_foto(ctx.fecha_corte)
        foto = costos_srv.costos_de_foto(fecha_foto) if fecha_foto is not None else {}
        inventario_por_item = AgroCostosService.agrupar_por_item(foto)
        ultimos_por_item = costos_srv.ultimos_costos()
        # Ítems vendidos por unidad: su medida es `CantidadInv`, no los kilos
        # (que aportan cero; ver `KILOS_VENTA`). Costo de inventario, precio de
        # lista y último costo del kardex ya vienen por unidad de medida de
        # SIESA, así que para ellos se ponderan y se multiplican por unidades.
        por_unidad = {
            miembro.id
            for miembro in ctx.catalogo.values()
            if miembro.tipo == TipoDimension.ITEM.value and miembro.vendido_por_unidad
        }

        def medida_de(item_id: int | None, totales: TotalesAgro) -> Decimal:
            return totales.cantidad if item_id in por_unidad else totales.kilos

        medida_centro_item: dict[int, dict[int, Decimal]] = defaultdict(dict)
        if foto or ultimos_por_item:
            for (centro_id, item_id), totales_ci in self._agregar(
                ctx,
                [
                    COLUMNA_DIMENSION[TipoDimension.CENTRO_OPERACION],
                    COLUMNA_DIMENSION[TipoDimension.ITEM],
                ],
            ).items():
                medida_centro_item[item_id][centro_id] = medida_de(item_id, totales_ci)
        umbral = Decimal(str(self._settings.agro_costos_umbral_alerta))
        productos_con_costo: set[int] = set()
        productos_sin_costo: set[int] = set()

        def ultimo_costo(item_id: int) -> tuple[Decimal | None, date | None]:
            """Último costo de ingreso del producto, ponderado por la medida
            vendida en cada centro (kilos, o unidades si se vende por unidad; o
            el promedio simple si no vendió), y la fecha de ingreso más reciente
            entre los centros."""
            por_centro = ultimos_por_item.get(item_id)
            if not por_centro:
                return None, None
            medida_por_centro = medida_centro_item.get(item_id, {})
            total = CERO
            peso = CERO
            fecha_max: date | None = None
            for centro_id, registro in por_centro.items():
                medida = medida_por_centro.get(centro_id, CERO)
                if medida <= 0:
                    continue
                total += medida * registro.costo_unitario
                peso += medida
                if fecha_max is None or registro.fecha > fecha_max:
                    fecha_max = registro.fecha
            if peso <= 0:
                registros = list(por_centro.values())
                total = sum((r.costo_unitario for r in registros), CERO)
                peso = Decimal(len(registros))
                fecha_max = max(r.fecha for r in registros)
            costo = dividir(total, peso)
            return (redondear_no_nulo(costo, 2) if costo is not None else None), fecha_max

        def complemento_inventario(item_id: int, totales: TotalesAgro) -> _Inventario:
            """Costo de inventario y precio de lista del producto, ponderados por
            la medida vendida en cada centro; vacío si no hay foto o costo."""
            por_centro = inventario_por_item.get(item_id)
            if not por_centro:
                return _Inventario()
            medida_por_centro = medida_centro_item.get(item_id, {})
            costo_total = CERO
            precio_total = CERO
            medida_costo = CERO
            medida_precio = CERO
            for centro_id, registro in por_centro.items():
                medida = medida_por_centro.get(centro_id, CERO)
                if medida <= 0:
                    continue
                if registro.tiene_costo:
                    costo_total += medida * registro.costo_promedio
                    medida_costo += medida
                if registro.precio_lista is not None and registro.precio_lista > 0:
                    precio_total += medida * registro.precio_lista
                    medida_precio += medida
            costo_kilo = dividir(costo_total, medida_costo)
            precio_kilo = dividir(precio_total, medida_precio)
            if costo_kilo is None:
                productos_sin_costo.add(item_id)
            else:
                productos_con_costo.add(item_id)
            costo_inventario = (
                costo_kilo * medida_de(item_id, totales) if costo_kilo is not None else None
            )
            diferencia = (
                dividir(costo_inventario - totales.costo, totales.costo)
                if costo_inventario is not None and totales.costo_completo and totales.costo > 0
                else None
            )
            return _Inventario(
                costo_kilo=redondear_no_nulo(costo_kilo, 2) if costo_kilo is not None else None,
                costo=(
                    redondear_no_nulo(costo_inventario, 2) if costo_inventario is not None else None
                ),
                precio_kilo=redondear_no_nulo(precio_kilo, 2) if precio_kilo is not None else None,
                diferencia=redondear_porcentaje(diferencia) if diferencia is not None else None,
                alerta=diferencia is not None and abs(diferencia) > umbral,
            )

        def fila(
            clave: str,
            nombre: str,
            totales: TotalesAgro,
            impuesto_fila: Decimal = CERO,
            item_id: int | None = None,
        ) -> FilaCostoAgro:
            costo = redondear_no_nulo(totales.costo, 2) if totales.costo_completo else None
            margen = (
                redondear_no_nulo(totales.valor - totales.costo, 2)
                if totales.costo_completo
                else None
            )
            margen_pct = (
                redondear_porcentaje(dividir(totales.valor - totales.costo, totales.valor))
                if totales.costo_completo and totales.valor
                else None
            )
            costo_pct = (
                redondear_porcentaje(dividir(totales.costo, totales.valor))
                if totales.costo_completo and totales.valor
                else None
            )
            venta_por_kilo_valor = dividir(totales.valor, medida_de(item_id, totales))
            venta_por_kilo = (
                redondear_no_nulo(venta_por_kilo_valor, 2)
                if venta_por_kilo_valor is not None
                else None
            )
            costo_por_kilo_valor = (
                dividir(totales.costo, medida_de(item_id, totales))
                if totales.costo_completo
                else None
            )
            costo_por_kilo = (
                redondear_no_nulo(costo_por_kilo_valor, 2)
                if costo_por_kilo_valor is not None
                else None
            )
            inventario = (
                complemento_inventario(item_id, totales) if item_id is not None else _Inventario()
            )
            ultimo_kilo, ultimo_fecha = (
                ultimo_costo(item_id) if item_id is not None else (None, None)
            )
            return FilaCostoAgro(
                clave=clave,
                nombre=nombre,
                venta=redondear_no_nulo(totales.valor, 2) or CERO,
                kilos=redondear_no_nulo(totales.kilos, 3) or CERO,
                unidad_medida="UND" if item_id in por_unidad else "KG",
                cantidad=redondear_no_nulo(totales.cantidad, 3) or CERO,
                venta_por_kilo=venta_por_kilo,
                costo=costo,
                costo_por_kilo=costo_por_kilo,
                costo_porcentaje=costo_pct,
                impuesto=redondear_no_nulo(impuesto_fila, 2) or CERO,
                margen_valor=margen,
                margen_porcentaje=margen_pct,
                cobertura_costo=(
                    redondear_porcentaje(Decimal("1"))
                    if totales.costo_completo and totales.lineas
                    else None
                ),
                costo_inventario_kilo=inventario.costo_kilo,
                costo_inventario=inventario.costo,
                precio_lista_kilo=inventario.precio_kilo,
                diferencia_costo=inventario.diferencia,
                alerta_costo=inventario.alerta,
                ultimo_costo_kilo=ultimo_kilo,
                ultimo_costo_fecha=ultimo_fecha,
            )

        consolidado = TotalesAgro()
        agregados_centro = self._agregar(ctx, [COLUMNA_DIMENSION[TipoDimension.CENTRO_OPERACION]])
        agregados_categoria = self._agregar(ctx, [COLUMNA_DIMENSION[TipoDimension.TIPO_ITEM]])
        agregados_producto = self._agregar(ctx, [COLUMNA_DIMENSION[TipoDimension.ITEM]])
        agregados_categoria_producto = self._agregar(
            ctx,
            [
                COLUMNA_DIMENSION[TipoDimension.TIPO_ITEM],
                COLUMNA_DIMENSION[TipoDimension.ITEM],
            ],
        )

        for totales in agregados_centro.values():
            consolidado.sumar(totales)

        def por_eje(
            totales_por: dict[tuple[int, ...], TotalesAgro], tipo: TipoDimension
        ) -> list[FilaCostoAgro]:
            resultado: list[FilaCostoAgro] = []
            for (miembro_id,), totales in sorted(totales_por.items(), key=lambda par: par[0][0]):
                miembro = ctx.catalogo.get(miembro_id)
                resultado.append(
                    fila(
                        miembro.clave if miembro else str(miembro_id),
                        miembro.nombre if miembro else str(miembro_id),
                        totales,
                        item_id=miembro_id if tipo is TipoDimension.ITEM else None,
                    )
                )
            return resultado

        categorias = por_eje(agregados_categoria, TipoDimension.TIPO_ITEM)
        productos_por_categoria: dict[int, list[FilaCostoAgro]] = defaultdict(list)
        for (categoria_id, item_id), totales in agregados_categoria_producto.items():
            producto = ctx.catalogo.get(item_id)
            productos_por_categoria[categoria_id].append(
                fila(
                    producto.clave if producto else str(item_id),
                    producto.nombre if producto else str(item_id),
                    totales,
                    item_id=item_id,
                )
            )
        categoria_por_clave = {
            miembro.clave: miembro.id
            for miembro in ctx.catalogo.values()
            if miembro.tipo == TipoDimension.TIPO_ITEM.value
        }
        for categoria in categorias:
            id_categoria: int | None = categoria_por_clave.get(categoria.clave)
            categoria.productos = (
                sorted(productos_por_categoria.get(id_categoria or -1, []), key=lambda p: p.nombre)
                if id_categoria is not None
                else []
            )

        productos = por_eje(agregados_producto, TipoDimension.ITEM)
        foto_salida = (
            FotoCostosAgro(
                fecha=fecha_foto,
                capturado_en=max((r.capturado_en for r in foto.values()), default=None),
                bodegas=self._settings.agro_bodegas_por_centro,
                lista=self._settings.agro_costos_lista,
                productos_con_costo=len(productos_con_costo),
                productos_sin_costo=len(productos_sin_costo),
                umbral_alerta=umbral,
            )
            if fecha_foto is not None
            else None
        )

        return RespuestaCostosAgro(
            fecha_corte=ctx.fecha_corte,
            consolidado=fila("CONSOLIDADO", "Consolidado", consolidado, impuesto),
            centros=por_eje(agregados_centro, TipoDimension.CENTRO_OPERACION),
            categorias=categorias,
            productos=productos,
            costo_inventario=foto_salida,
        )

    def resumen(self, filtros: FiltrosAgro, por: EjeResumen) -> RespuestaResumenAgro:
        """Venta, kilos y margen por centro, tipo de ítem, especie, tipo
        comercial, grupo, vendedor o cliente.

        Y, **donde ese eje tenga presupuesto**, cumplimiento, ideal, proyección
        y semáforo. Los tres ejes que no se presupuestan —cliente, grupo y tipo
        de ítem— publican los indicadores de meta vacíos; no es un hueco por
        cargar, es que ahí no hay meta.

        PENDIENTE DE CONFIRMAR CON EL NEGOCIO: con un filtro de centro activo, la
        meta del consolidado se recorta a los centros pedidos —ver
        `_claves_del_filtro`—, pero en los ejes que **no** son el centro sigue
        publicándose la meta entera del miembro. Es lo único que hay: la meta de
        un vendedor no está repartida por centro, así que su cumplimiento
        filtrado a Montería compara la venta de un centro contra la meta de los
        dos y sale por debajo. La alternativa sería vaciar el cumplimiento
        —«aquí no hay vara para lo que estás mirando»—, que es más honesto y
        cambia lo que hoy ve la pantalla; hay que decidirlo, no adivinarlo.
        """
        ctx = self._contexto(filtros)
        dimension = por.dimension_presupuesto
        plan = self._plan(ctx, dimension) if dimension is not None else None
        claves_filtro = self._claves_del_filtro(ctx, dimension)
        if claves_filtro is not None and not claves_filtro:
            # Hay un filtro de catálogo sobre otra dimensión: la meta de estas
            # filas no se puede proyectar sobre la venta que se enseña. Sin
            # vara, nunca en rojo (ver `_claves_del_filtro`).
            plan = None

        columna = COLUMNA_DIMENSION[por.tipo]
        agregados = self._agregar(ctx, [columna])
        ultimas = self._ultima_venta(ctx, columna)

        nombres_derivados: dict[int, tuple[str, str]] = {}
        if por is EjeResumen.DIRECTOR_COMERCIAL:
            try:
                configuracion = ConfiguracionAgro.desde_settings(obtener_settings())
                mapa = obtener_vendedores_clases(configuracion)
            except (ErrorValidacion, ErrorFuenteAgro):
                mapa = {}
            derivado: dict[str, TotalesAgro] = {}
            ultima_derivada: dict[str, date] = {}
            for (miembro_id,), totales in agregados.items():
                miembro = ctx.catalogo.get(miembro_id)
                clase = clasificar_director_agro(miembro.clave if miembro else None, mapa)
                if clase != "OTROS":
                    derivado.setdefault(clase, TotalesAgro()).sumar(totales)
                    ultima = ultimas.get(miembro_id)
                    if ultima is not None:
                        ultima_derivada[clase] = max(ultima_derivada.get(clase, ultima), ultima)
            agregados_derivados: dict[tuple[int, ...], TotalesAgro] = {}
            for indice, clase in enumerate(DIRECTORES_COMERCIALES, start=1):
                if clase in derivado:
                    agregados_derivados[(indice,)] = derivado[clase]
                    nombres_derivados[indice] = (clase, clase)
            agregados = agregados_derivados
            ultimas = {
                indice: ultima_derivada[clase]
                for indice, (clase, _) in nombres_derivados.items()
                if clase in ultima_derivada
            }

        if por is EjeResumen.PROYECTO:
            derivado = {}
            ultima_derivada = {}
            nombres_por_clave: dict[str, str] = {}
            for (miembro_id,), totales in agregados.items():
                miembro = ctx.catalogo.get(miembro_id)
                clave, nombre = clasificar_proyecto_agro(miembro.nombre if miembro else None)
                derivado.setdefault(clave, TotalesAgro()).sumar(totales)
                nombres_por_clave[clave] = nombre
                ultima = ultimas.get(miembro_id)
                if ultima is not None:
                    ultima_derivada[clave] = max(ultima_derivada.get(clave, ultima), ultima)
            agregados_derivados = {}
            for indice, clave in enumerate(PROYECTOS_COMERCIALES, start=1):
                if clave in derivado:
                    agregados_derivados[(indice,)] = derivado[clave]
                    nombres_derivados[indice] = (clave, nombres_por_clave[clave])
            agregados = agregados_derivados
            ultimas = {
                indice: ultima_derivada[clave]
                for indice, (clave, _) in nombres_derivados.items()
                if clave in ultima_derivada
            }

        consolidado_totales = TotalesAgro()
        for totales in agregados.values():
            consolidado_totales.sumar(totales)

        habiles_cia, trabajados_cia, ideal_cia = self._dias_compania(ctx)
        base = consolidado_totales.medida(ctx.medida)

        filas: list[FilaResumenAgro] = []
        for llave, totales in agregados.items():
            miembro = ctx.catalogo.get(llave[0])
            if por in (EjeResumen.DIRECTOR_COMERCIAL, EjeResumen.PROYECTO):
                clave, nombre = nombres_derivados[llave[0]]
                ultima = None
            else:
                clave = miembro.clave if miembro is not None else str(llave[0])
                nombre = miembro.nombre if miembro is not None else clave
                ultima = ultimas.get(llave[0])
            if por is EjeResumen.CENTRO_OPERACION:
                habiles, trabajados, ideal_fila = self._dias_centro(ctx, llave[0])
            else:
                habiles, trabajados, ideal_fila = habiles_cia, trabajados_cia, ideal_cia
            filas.append(
                FilaResumenAgro(
                    clave=clave,
                    nombre=nombre,
                    ultima_venta=ultima,
                    **self._indicadores(
                        ctx,
                        totales,
                        base,
                        presupuesto=self._meta(plan, clave, ctx.medida),
                        dias_habiles=habiles,
                        dias_trabajados=trabajados,
                        ideal_agregado=ideal_fila,
                    ).model_dump(),
                )
            )
        filas.sort(key=lambda f: (-Decimal(f.venta), f.nombre))

        consolidado = self._indicadores(
            ctx,
            consolidado_totales,
            base,
            presupuesto=self._meta_consolidada(
                ctx,
                plan,
                dimension,
                ctx.medida,
                claves_filtro,
            ),
            dias_habiles=habiles_cia,
            dias_trabajados=trabajados_cia,
            ideal_agregado=ideal_cia,
        )
        return RespuestaResumenAgro(
            periodo=ctx.periodo.codigo,
            fecha_corte=ctx.fecha_corte,
            medida=ctx.medida,
            por=por,
            consolidado=consolidado,
            filas=filas,
            parametros_calculo=self._parametros(ctx, consolidado, dimension),
        )

    def ventas_comerciales(self, filtros: FiltrosAgro) -> RespuestaVentasComercialesAgro:
        """Venta por categoría comercial y especie.

        No mezcla res con cerdo ni convierte las categorías en especies: cada
        fila conserva ambas dimensiones para que la pantalla pueda leer cortes,
        subproductos, sacrificio, desposte y canales por separado.
        """
        ctx = self._contexto(filtros)
        agregados = self._agregar(
            ctx,
            [
                COLUMNA_DIMENSION[TipoDimension.TIPO_COMERCIAL],
                COLUMNA_DIMENSION[TipoDimension.ESPECIE],
            ],
        )
        filas: list[FilaVentaComercialAgro] = []
        for (tipo_id, especie_id), totales in agregados.items():
            tipo = ctx.catalogo.get(tipo_id)
            especie = ctx.catalogo.get(especie_id)
            filas.append(
                FilaVentaComercialAgro(
                    tipo_comercial=tipo.nombre if tipo is not None else str(tipo_id),
                    especie=especie.nombre if especie is not None else str(especie_id),
                    venta_valor=redondear_no_nulo(totales.valor, 2),
                    kilos=redondear_no_nulo(totales.kilos, 3),
                )
            )
        filas.sort(key=lambda fila: (fila.tipo_comercial, fila.especie))
        return RespuestaVentasComercialesAgro(
            periodo=ctx.periodo.codigo, fecha_corte=ctx.fecha_corte, filas=filas
        )

    def detalle_ventas_comerciales(
        self, filtros: FiltrosAgro, categoria: CategoriaVentaComercialAgro
    ) -> RespuestaDetalleVentaComercialAgro:
        """Detalle completo por producto de una categoría de la matriz comercial."""
        patrones = {
            CategoriaVentaComercialAgro.CORTES: "CORT",
            CategoriaVentaComercialAgro.CANALES: "CANAL",
            CategoriaVentaComercialAgro.SACRIFICIO: "SACRIFIC",
            CategoriaVentaComercialAgro.SUBPRODUCTOS: "SUBPRODUCT",
            CategoriaVentaComercialAgro.DESPOSTE: "DESPOST",
        }
        patron = patrones[categoria]
        ctx = self._contexto(filtros)
        tipos_comerciales = [
            miembro.id
            for miembro in ctx.catalogo.values()
            if miembro.tipo == TipoDimension.TIPO_COMERCIAL.value
            and patron in sin_acentos(miembro.nombre).upper()
        ]
        filas: list[FilaDetalleVentaComercialAgro] = []
        if tipos_comerciales:
            consulta = (
                select(
                    AgroVentaLinea.item_id,
                    AgroVentaLinea.especie_id,
                    *COLUMNAS_TOTALES,
                )
                .where(
                    *self._filtros_base(ctx),
                    AgroVentaLinea.tipo_comercial_id.in_(tipos_comerciales),
                )
                .group_by(AgroVentaLinea.item_id, AgroVentaLinea.especie_id)
            )
            for item_id, especie_id, *valores in self._sesion.execute(consulta):
                producto = ctx.catalogo.get(int(item_id))
                especie = ctx.catalogo.get(int(especie_id))
                totales = _totales_de(valores)
                filas.append(
                    FilaDetalleVentaComercialAgro(
                        producto=producto.nombre if producto is not None else str(item_id),
                        especie=especie.nombre if especie is not None else str(especie_id),
                        venta_valor=redondear_no_nulo(totales.valor, 2),
                        kilos=redondear_no_nulo(totales.kilos, 3),
                    )
                )
        filas.sort(key=lambda fila: (-Decimal(fila.venta_valor), fila.producto, fila.especie))
        return RespuestaDetalleVentaComercialAgro(
            periodo=ctx.periodo.codigo,
            fecha_corte=ctx.fecha_corte,
            categoria=categoria,
            filas=filas,
        )

    # ── Serie mensual del año ─────────────────────────────────────────────────

    def serie_mensual(
        self,
        anio: int,
        eje: EjeResumen,
        *,
        centros: tuple[str, ...] | None = None,
        hasta: date | None = None,
    ) -> RespuestaSerieMensualAgro:
        """El año mes a mes por un eje, con la venta en pesos **y** en kilos.

        Es el único reporte agropecuario que cruza de período, y cruza porque la
        pregunta que responde no cabe en un mes: «¿cómo viene el año?». Los
        demás miden dentro de un mes; este pone los doce en columnas.

        **El corte se aplica una sola vez, al año entero.** Un `WHERE fecha <=
        corte` sobre los períodos del año deja completos los meses ya cerrados
        —su último día es anterior al corte— y recorta solo el mes en curso, que
        es justo lo que hace falta, sin doce condiciones distintas ni doce
        consultas: la agregación del año entero es **una**.

        Publica las dos medidas en la misma respuesta en lugar de depender del
        conmutador pesos/kilos. El tablero enseña las dos columnas juntas, y con
        una medida por respuesta habría que pedir el año dos veces y casar dos
        listas de doce meses por índice; el día que se desalinearan, nadie lo
        notaría.

        Los indicadores salen de `calcular_indicadores`, el mismo del resto del
        sistema, tanto en cada mes como en el total del año. El total **no
        promedia los doce cumplimientos**: los recalcula sobre las sumas del año
        (§7), porque promediarlos daría el mismo peso a un enero de mil millones
        que a un diciembre de cien.
        """
        catalogo = self._catalogo()
        centros_pedidos = self._resolver_centros(catalogo, centros)
        corte = hasta or date.today()
        dimension = eje.dimension_presupuesto

        periodos = {
            fila.mes: fila
            for fila in self._sesion.execute(select(Periodo).where(Periodo.anio == anio)).scalars()
        }
        ventas = self._agregar_anual(
            COLUMNA_DIMENSION[eje.tipo],
            {fila.id: mes for mes, fila in periodos.items()},
            corte,
            centros_pedidos,
        )

        contextos = {
            mes: self._contexto_de(
                periodo,
                FiltrosAgro(periodo=f"{anio:04d}-{mes:02d}", hasta=hasta, centros=centros),
                catalogo,
                centros_pedidos,
            )
            for mes, periodo in periodos.items()
        }
        planes: dict[int, PlanPresupuesto | None] = {
            mes: (self._plan(ctx, dimension) if dimension is not None else None)
            for mes, ctx in contextos.items()
        }

        filas = [
            self._fila_serie(anio, miembro, contextos, planes, ventas, eje)
            for miembro in self._miembros_del_eje(catalogo, eje, centros_pedidos, planes, ventas)
        ]
        filas.sort(key=lambda f: (-Decimal(f.total.venta_valor), f.nombre))

        return RespuestaSerieMensualAgro(
            anio=anio,
            eje=eje,
            dimension_presupuesto=dimension.value if dimension is not None else None,
            fecha_corte=corte,
            periodos=[f"{anio:04d}-{mes:02d}" for mes in _MESES],
            filas=filas,
            totales=self._total_serie(anio, contextos, planes, ventas, dimension),
        )

    def _agregar_anual(
        self,
        columna: InstrumentedAttribute[int],
        meses_por_periodo: dict[int, int],
        corte: date,
        centros_pedidos: list[int] | None,
    ) -> dict[tuple[int, int], tuple[Decimal, Decimal]]:
        """`{(miembro, mes): (pesos, kilos)}` del año entero, en una consulta.

        No pasa por `_filtros_base` porque su `WHERE` es de un solo período y
        aquí el corte abarca doce; lo que sí reproduce, y es lo que importa, es
        la exclusión del impuesto y el filtro de centros. Ver la regla 1 del
        encabezado del módulo: el impuesto no suma, nunca.
        """
        if not meses_por_periodo:
            return {}

        criterios: list[ColumnElement[bool]] = [
            solo_venta(),
            AgroVentaLinea.periodo_id.in_(list(meses_por_periodo)),
            AgroVentaLinea.fecha <= corte,
        ]
        if centros_pedidos is not None:
            criterios.append(AgroVentaLinea.centro_id.in_(centros_pedidos or [-1]))

        consulta = (
            select(
                columna,
                AgroVentaLinea.periodo_id,
                func.sum(COLUMNA_VENTA),
                func.sum(KILOS_VENTA),
            )
            .where(*criterios)
            .group_by(columna, AgroVentaLinea.periodo_id)
        )
        return {
            (int(miembro), meses_por_periodo[int(periodo_id)]): (_dec(valor), _dec(kilos))
            for miembro, periodo_id, valor, kilos in self._sesion.execute(consulta)
        }

    def _miembros_del_eje(
        self,
        catalogo: dict[int, AgroDimension],
        eje: EjeResumen,
        centros_pedidos: list[int] | None,
        planes: dict[int, PlanPresupuesto | None],
        ventas: dict[tuple[int, int], tuple[Decimal, Decimal]],
    ) -> list[AgroDimension]:
        """Qué miembros son fila: los que vendieron **y** los presupuestados.

        Los presupuestados sin venta entran a propósito. Son el peor caso que
        puede tener el reporte —una meta sin nada vendido contra ella— y
        dejarlos fuera por no tener ninguna línea haría que el problema
        desapareciera de la pantalla justo cuando es más grave.
        """
        del_tipo = [fila for fila in catalogo.values() if fila.tipo == eje.tipo.value]
        if eje.tipo is TipoDimension.CENTRO_OPERACION and centros_pedidos is not None:
            permitidos = set(centros_pedidos)
            del_tipo = [fila for fila in del_tipo if fila.id in permitidos]

        con_venta = {miembro for miembro, _ in ventas}
        con_meta: set[str] = set()
        for plan in planes.values():
            if plan is not None:
                con_meta.update(plan.metas)

        return [fila for fila in del_tipo if fila.id in con_venta or fila.clave in con_meta]

    def _fila_serie(
        self,
        anio: int,
        miembro: AgroDimension,
        contextos: dict[int, _Contexto],
        planes: dict[int, PlanPresupuesto | None],
        ventas: dict[tuple[int, int], tuple[Decimal, Decimal]],
        eje: EjeResumen,
    ) -> FilaSerieAgro:
        """Los doce meses de un miembro y su total del año."""
        insumos = []
        for mes in _MESES:
            ctx = contextos.get(mes)
            plan = planes.get(mes)
            valor, kilos = ventas.get((miembro.id, mes), (CERO, CERO))
            if ctx is None:
                insumos.append(_InsumoMes(mes=mes, valor=valor, kilos=kilos))
                continue
            # Los días son los del centro cuando el eje **es** el centro, y los
            # de la compañía en los demás: un vendedor factura en los dos
            # centros, así que su `H` no es el de ninguno. Misma regla que
            # `resumen`, y sale del mismo par de métodos.
            if eje is EjeResumen.CENTRO_OPERACION:
                habiles, trabajados, ideal_fila = self._dias_centro(ctx, miembro.id)
            else:
                habiles, trabajados, ideal_fila = self._dias_compania(ctx)
            insumos.append(
                _InsumoMes(
                    mes=mes,
                    abierto=True,
                    valor=valor,
                    kilos=kilos,
                    meta_valor=self._meta(plan, miembro.clave, Medida.VALOR),
                    meta_kilos=self._meta(plan, miembro.clave, Medida.KILOS),
                    dias_habiles=habiles,
                    dias_trabajados=trabajados,
                    ideal_agregado=ideal_fila,
                )
            )

        return FilaSerieAgro(
            clave=miembro.clave,
            nombre=miembro.nombre,
            meses=[self._publicar_mes(anio, insumo) for insumo in insumos],
            total=self._publicar_mes(anio, _InsumoMes.anual(insumos)),
        )

    def _total_serie(
        self,
        anio: int,
        contextos: dict[int, _Contexto],
        planes: dict[int, PlanPresupuesto | None],
        ventas: dict[tuple[int, int], tuple[Decimal, Decimal]],
        dimension: DimensionPresupuesto | None,
    ) -> FilaSerieAgro:
        """El consolidado del año: la venta de todos los miembros, mes a mes.

        La meta **no se saca sumando las filas publicadas**: sale de
        `_meta_total`, el mismo método que usa el consolidado del resumen, y por
        el mismo motivo. Con un filtro de centro activo la meta se recorta a los
        centros pedidos; sin él es la de la compañía. Sumar las filas daría lo
        mismo cuando todo cuadra y una cifra distinta —sin avisar— cuando no.
        """
        por_mes: dict[int, tuple[Decimal, Decimal]] = {}
        for (_, mes), (valor, kilos) in ventas.items():
            acumulado = por_mes.get(mes, (CERO, CERO))
            por_mes[mes] = (acumulado[0] + valor, acumulado[1] + kilos)

        insumos = []
        for mes in _MESES:
            ctx = contextos.get(mes)
            valor, kilos = por_mes.get(mes, (CERO, CERO))
            if ctx is None:
                insumos.append(_InsumoMes(mes=mes, valor=valor, kilos=kilos))
                continue
            plan = planes.get(mes)
            claves = self._claves_del_filtro(ctx, dimension)
            habiles, trabajados, ideal_cia = self._dias_compania(ctx)
            insumos.append(
                _InsumoMes(
                    mes=mes,
                    abierto=True,
                    valor=valor,
                    kilos=kilos,
                    meta_valor=self._meta_total(plan, Medida.VALOR, claves),
                    meta_kilos=self._meta_total(plan, Medida.KILOS, claves),
                    dias_habiles=habiles,
                    dias_trabajados=trabajados,
                    ideal_agregado=ideal_cia,
                )
            )

        return FilaSerieAgro(
            clave="",
            nombre="CONSOLIDADO",
            meses=[self._publicar_mes(anio, insumo) for insumo in insumos],
            total=self._publicar_mes(anio, _InsumoMes.anual(insumos)),
        )

    def _publicar_mes(self, anio: int, insumo: _InsumoMes) -> MesSerieAgro:
        """Un mes de la serie, con sus indicadores calculados por el dominio.

        Se llama a `calcular_indicadores` **dos veces**, una por medida, en vez
        de dividir a mano la segunda: el cumplimiento en kilos es el mismo
        indicador que el de pesos con otras entradas, y calcularlo aquí sería
        una segunda verdad esperando a divergir de la primera.

        `costo_completo=False` a propósito: la serie no publica margen, y
        afirmar que el costo está completo cuando no se consultó sería
        habilitar un margen que nadie calculó.
        """
        en_pesos = calcular_indicadores(
            InsumosIndicadores(
                venta=insumo.valor,
                costo=CERO,
                costo_completo=False,
                presupuesto=insumo.meta_valor,
                dias_habiles=insumo.dias_habiles,
                dias_trabajados=insumo.dias_trabajados,
                ideal_agregado=insumo.ideal_agregado,
            ),
            self._umbrales,
            decimales_medida=Medida.VALOR.decimales,
        )
        en_kilos = calcular_indicadores(
            InsumosIndicadores(
                venta=insumo.kilos,
                costo=CERO,
                costo_completo=False,
                presupuesto=insumo.meta_kilos,
                dias_habiles=insumo.dias_habiles,
                dias_trabajados=insumo.dias_trabajados,
                ideal_agregado=insumo.ideal_agregado,
            ),
            self._umbrales,
            decimales_medida=Medida.KILOS.decimales,
        )

        return MesSerieAgro(
            periodo=f"{anio:04d}" if insumo.mes == 0 else f"{anio:04d}-{insumo.mes:02d}",
            mes=insumo.mes,
            abierto=insumo.abierto,
            venta_valor=redondear_no_nulo(insumo.valor, 2),
            kilos=redondear_no_nulo(insumo.kilos, 3),
            presupuesto=en_pesos.presupuesto,
            presupuesto_kilos=en_kilos.presupuesto,
            cumplimiento=en_pesos.cumplimiento,
            cumplimiento_kilos=en_kilos.cumplimiento,
            diferencia=(
                None
                if insumo.meta_valor is None
                else redondear_no_nulo(insumo.valor - insumo.meta_valor, 2)
            ),
            proyeccion=en_pesos.proyeccion,
            cumplimiento_proyectado=en_pesos.cumplimiento_proyectado,
            semaforo=en_pesos.semaforo,
        )

    # ── Cubo dinámico ─────────────────────────────────────────────────────────

    def cubo(self, filtros: FiltrosAgro, dimensiones: list[TipoDimension]) -> RespuestaCuboAgro:
        """Venta agregada por N dimensiones, con todas las medidas.

        Replica el «Filtro Cubo» del ERP SIESA: el negocio elige qué
        dimensiones poner en las filas y el cubo agrega la venta por esa
        combinación. A diferencia del resumen (una sola dimensión) y del cruce
        (dos o tres fijas), aquí cualquier combinación de las ocho dimensiones
        es válida.

        **No calcula indicadores**: cumplimiento, ideal, proyección y semáforo
        dependen de una dimensión de presupuesto, y el cubo puede mezclar
        dimensiones que no se presupuestan. Publica las medidas crudas —las que
        trae la fuente— y deja que la pantalla las lea.

        Las filas se ordenan por venta neta descendente. El total refleja el
        corte entero, sin truncar.
        """
        ctx = self._contexto(filtros)
        columnas = [COLUMNA_DIMENSION[dim] for dim in dimensiones]
        agregados = self._agregar_cubo(ctx, columnas)

        filas: list[FilaCuboAgro] = []
        total_cubo = TotalesCuboAgro()
        for llaves, totales in agregados.items():
            total_cubo.sumar(totales)
            miembros = [ctx.catalogo.get(identificador) for identificador in llaves]
            filas.append(
                FilaCuboAgro(
                    claves=[
                        miembro.clave if miembro is not None else str(identificador)
                        for miembro, identificador in zip(miembros, llaves, strict=True)
                    ],
                    nombres=[
                        miembro.nombre if miembro is not None else str(identificador)
                        for miembro, identificador in zip(miembros, llaves, strict=True)
                    ],
                    cantidad_inv=redondear_no_nulo(totales.cantidad, 3),
                    kilos_total=redondear_no_nulo(totales.kilos, 3),
                    valor_bruto=redondear_no_nulo(totales.valor_bruto, 2),
                    valor_subtotal=redondear_no_nulo(totales.valor_subtotal, 2),
                    total_neto=redondear_no_nulo(totales.valor_neto, 2),
                    total_costo=(
                        redondear_no_nulo(totales.costo, 2) if totales.costo_completo else None
                    ),
                    utilidad_bruta=(
                        redondear_no_nulo(totales.utilidad_bruta, 2)
                        if totales.utilidad_completa and totales.utilidad_bruta is not None
                        else None
                    ),
                    lineas_facturadas=totales.lineas,
                )
            )

        filas.sort(key=lambda f: -Decimal(f.total_neto))

        limite = self._settings.max_filas_reporte_agro
        truncado = len(filas) > limite
        return RespuestaCuboAgro(
            periodo=ctx.periodo.codigo,
            fecha_corte=ctx.fecha_corte,
            dimensiones=[d.value for d in dimensiones],
            filas=filas[:limite],
            total=FilaCuboAgro(
                claves=[],
                nombres=[],
                cantidad_inv=redondear_no_nulo(total_cubo.cantidad, 3),
                kilos_total=redondear_no_nulo(total_cubo.kilos, 3),
                valor_bruto=redondear_no_nulo(total_cubo.valor_bruto, 2),
                valor_subtotal=redondear_no_nulo(total_cubo.valor_subtotal, 2),
                total_neto=redondear_no_nulo(total_cubo.valor_neto, 2),
                total_costo=(
                    redondear_no_nulo(total_cubo.costo, 2) if total_cubo.costo_completo else None
                ),
                utilidad_bruta=(
                    redondear_no_nulo(total_cubo.utilidad_bruta, 2)
                    if total_cubo.utilidad_completa and total_cubo.utilidad_bruta is not None
                    else None
                ),
                lineas_facturadas=total_cubo.lineas,
            ),
            truncado=truncado,
            limite=limite,
        )

    # ── Los dos cruces ────────────────────────────────────────────────────────

    def cruce(self, filtros: FiltrosAgro, por: EjeCruce) -> RespuestaCruceAgro:
        """Vendedor × cliente y vendedor × cliente × producto.

        **Cuadran con el total y eso no es casualidad: es estructural.** Las
        ocho dimensiones son obligatorias en la línea, así que no hay ninguna
        fila que un cruce pueda perder por venir sin vendedor o sin cliente: lo
        que llega vacío entra con su miembro visible (`SIN VENDEDOR`,
        `SIN CLIENTE`, `SIN PRODUCTO`) y sigue sumando. Un cruce que descartara
        los nulos publicaría menos venta que el resumen, y la diferencia sería
        invisible.

        El **consolidado se calcula sobre el corte entero**, no sobre las filas
        publicadas. Con el tope de filas activo, la participación seguiría
        siendo cierta: si se usara la suma del top-N como denominador, las
        participaciones sumarían 100 % por construcción y un cliente que es el
        45 % de la compañía se publicaría como 60 %.
        """
        ctx = self._contexto(filtros)
        columnas = [COLUMNA_DIMENSION[tipo] for tipo in por.tipos]
        limite = self._settings.max_filas_reporte_agro

        agregados = self._agregar(ctx, columnas)
        consolidado_totales = TotalesAgro()
        for totales in agregados.values():
            consolidado_totales.sumar(totales)

        habiles, trabajados, ideal_cia = self._dias_compania(ctx)
        base = consolidado_totales.medida(ctx.medida)

        ordenadas = sorted(agregados.items(), key=lambda par: -par[1].medida(ctx.medida))
        truncado = len(ordenadas) > limite

        filas: list[FilaCruceAgro] = []
        presupuesto_clientes: dict[tuple[str, str], Decimal] = {}
        if por is EjeCruce.VENDEDOR_CLIENTE:
            presupuesto_clientes = {
                (vendedor, cliente): Decimal(monto)
                for vendedor, cliente, monto in self._sesion.execute(
                    select(
                        AgroPptoMensualDetalle.vendedor_clave,
                        AgroPptoMensualDetalle.cliente_clave,
                        func.sum(
                            AgroPptoMensualDetalle.kilos
                            if ctx.medida is Medida.KILOS
                            else AgroPptoMensualDetalle.monto
                        ),
                    )
                    .where(
                        AgroPptoMensualDetalle.periodo_id == ctx.periodo.id,
                        AgroPptoMensualDetalle.bloque == "commercial",
                    )
                    .group_by(
                        AgroPptoMensualDetalle.vendedor_clave,
                        AgroPptoMensualDetalle.cliente_clave,
                    )
                )
                if vendedor is not None and cliente is not None and monto is not None
            }
        for llaves, totales in ordenadas[:limite]:
            miembros = [ctx.catalogo.get(identificador) for identificador in llaves]
            meta = None
            if por is EjeCruce.VENDEDOR_CLIENTE and len(miembros) == 2:
                vendedor = miembros[0].clave if miembros[0] is not None else None
                cliente = miembros[1].clave if miembros[1] is not None else None
                if vendedor is not None and cliente is not None:
                    meta = presupuesto_clientes.get((vendedor, cliente))
            filas.append(
                FilaCruceAgro(
                    claves=[
                        m.clave if m is not None else str(i)
                        for m, i in zip(miembros, llaves, strict=True)
                    ],
                    nombres=[
                        m.nombre if m is not None else str(i)
                        for m, i in zip(miembros, llaves, strict=True)
                    ],
                    **self._indicadores(
                        ctx,
                        totales,
                        base,
                        presupuesto=meta,
                        dias_habiles=habiles,
                        dias_trabajados=trabajados,
                        ideal_agregado=ideal_cia,
                    ).model_dump(),
                )
            )

        consolidado = self._indicadores(
            ctx,
            consolidado_totales,
            base,
            presupuesto=None,
            dias_habiles=habiles,
            dias_trabajados=trabajados,
            ideal_agregado=ideal_cia,
        )
        return RespuestaCruceAgro(
            periodo=ctx.periodo.codigo,
            fecha_corte=ctx.fecha_corte,
            medida=ctx.medida,
            por=por,
            ejes=[tipo.value for tipo in por.tipos],
            consolidado=consolidado,
            filas=filas,
            truncado=truncado,
            limite=limite,
            parametros_calculo=self._parametros(ctx, consolidado, None),
        )

    def jerarquia_cruce(self, filtros: FiltrosAgro) -> RespuestaJerarquiaCruceAgro:
        """Vendedor → cliente → producto con subtotales reales en cada nivel.

        Se agrega una sola vez por la terna completa y se suma hacia arriba, así
        que cada cliente es exactamente la suma de sus productos y cada vendedor
        la de sus clientes; no hay top-N en ningún nivel. La participación de
        todos los nodos se divide entre la venta del corte entero, de modo que
        las de los vendedores suman 100 % y las de los productos de un cliente
        suman la de ese cliente.
        """
        ctx = self._contexto(filtros)
        columnas = [COLUMNA_DIMENSION[tipo] for tipo in EjeCruce.VENDEDOR_CLIENTE_PRODUCTO.tipos]
        agregados = self._agregar(ctx, columnas)

        total = TotalesAgro()
        por_vendedor: dict[int, TotalesAgro] = {}
        por_cliente: dict[tuple[int, int], TotalesAgro] = {}
        productos: dict[tuple[int, int], list[tuple[int, TotalesAgro]]] = {}
        for (vendedor, cliente, item), totales in agregados.items():
            total.sumar(totales)
            por_vendedor.setdefault(vendedor, TotalesAgro()).sumar(totales)
            por_cliente.setdefault((vendedor, cliente), TotalesAgro()).sumar(totales)
            productos.setdefault((vendedor, cliente), []).append((item, totales))
        base = total.medida(ctx.medida)

        def nodo(
            identificador: int, totales: TotalesAgro, hijos: list[NodoJerarquiaAgro]
        ) -> NodoJerarquiaAgro:
            miembro = ctx.catalogo.get(identificador)
            return NodoJerarquiaAgro(
                clave=miembro.clave if miembro is not None else str(identificador),
                nombre=miembro.nombre if miembro is not None else str(identificador),
                venta=redondear_no_nulo(totales.medida(ctx.medida), ctx.medida.decimales),
                kilos=redondear_no_nulo(totales.kilos, 3),
                margen_porcentaje=redondear_porcentaje(
                    margen_porcentaje(
                        totales.valor, totales.costo, costo_completo=totales.costo_completo
                    )
                ),
                participacion=redondear_porcentaje(dividir(totales.medida(ctx.medida), base)),
                hijos=hijos,
            )

        def por_venta(pares: list[tuple[int, TotalesAgro]]) -> list[tuple[int, TotalesAgro]]:
            return sorted(pares, key=lambda par: -par[1].medida(ctx.medida))

        vendedores: list[NodoJerarquiaAgro] = []
        for vendedor, totales_vendedor in por_venta(list(por_vendedor.items())):
            clientes_del = [
                (cliente, totales_cliente)
                for (v, cliente), totales_cliente in por_cliente.items()
                if v == vendedor
            ]
            clientes: list[NodoJerarquiaAgro] = []
            for cliente, totales_cliente in por_venta(clientes_del):
                hijos = [
                    nodo(item, totales_item, [])
                    for item, totales_item in por_venta(productos[(vendedor, cliente)])
                ]
                clientes.append(nodo(cliente, totales_cliente, hijos))
            vendedores.append(nodo(vendedor, totales_vendedor, clientes))

        habiles, trabajados, ideal_cia = self._dias_compania(ctx)
        consolidado = self._indicadores(
            ctx,
            total,
            base,
            presupuesto=None,
            dias_habiles=habiles,
            dias_trabajados=trabajados,
            ideal_agregado=ideal_cia,
        )
        raiz = NodoJerarquiaAgro(
            clave="",
            nombre="CONSOLIDADO",
            venta=consolidado.venta,
            kilos=consolidado.kilos,
            margen_porcentaje=consolidado.margen_porcentaje,
            participacion=redondear_porcentaje(Decimal("1")) if base else None,
            hijos=[],
        )
        return RespuestaJerarquiaCruceAgro(
            periodo=ctx.periodo.codigo,
            fecha_corte=ctx.fecha_corte,
            medida=ctx.medida,
            total=raiz,
            vendedores=vendedores,
            parametros_calculo=self._parametros(ctx, consolidado, None),
        )

    def comparativo_cruce_diario(
        self, filtros: FiltrosAgro, vendedor: str, cliente: str
    ) -> RespuestaComparativoDiarioCruce:
        """Venta diaria de una pareja vendedor-cliente y su fecha del mes anterior."""
        ctx = self._contexto(filtros)
        desde, hasta = self._rango(ctx, filtros)
        vendedor_id = next(
            (
                identificador
                for identificador, miembro in ctx.catalogo.items()
                if miembro.tipo == TipoDimension.VENDEDOR.value and miembro.clave == vendedor
            ),
            None,
        )
        cliente_id = next(
            (
                identificador
                for identificador, miembro in ctx.catalogo.items()
                if miembro.tipo == TipoDimension.CLIENTE.value and miembro.clave == cliente
            ),
            None,
        )
        if vendedor_id is None or cliente_id is None:
            raise ErrorValidacion("El vendedor o cliente solicitado no existe en Agropecuaria.")

        fechas = _rango_fechas(desde, hasta)
        fechas_anteriores = {fecha: _mismo_dia_mes_anterior(fecha) for fecha in fechas}

        def consultar(inicio: date, fin: date) -> dict[date, Decimal]:
            consulta = (
                select(AgroVentaLinea.fecha, func.sum(_columna(ctx.medida)))
                .where(
                    *self._filtros_base(
                        ctx,
                        desde=inicio,
                        hasta=fin,
                        por_periodo=False,
                    ),
                    AgroVentaLinea.vendedor_id == vendedor_id,
                    AgroVentaLinea.cliente_id == cliente_id,
                )
                .group_by(AgroVentaLinea.fecha)
            )
            return {fecha: Decimal(valor or 0) for fecha, valor in self._sesion.execute(consulta)}

        actuales = consultar(desde, hasta)
        fechas_validas = [fecha for fecha in fechas_anteriores.values() if fecha is not None]
        anteriores = consultar(min(fechas_validas), max(fechas_validas)) if fechas_validas else {}
        decimales = ctx.medida.decimales

        return RespuestaComparativoDiarioCruce(
            periodo=ctx.periodo.codigo,
            medida=ctx.medida,
            desde=desde,
            hasta=hasta,
            dias=[
                PuntoComparativoDiarioCruce(
                    fecha=fecha,
                    venta_actual=(
                        redondear(actuales[fecha], decimales) if fecha in actuales else None
                    ),
                    fecha_anterior=fecha_anterior,
                    venta_anterior=(
                        redondear(anteriores[fecha_anterior], decimales)
                        if fecha_anterior in anteriores
                        else None
                    ),
                )
                for fecha, fecha_anterior in fechas_anteriores.items()
            ],
        )

    # ── Venta diaria ──────────────────────────────────────────────────────────

    def venta_diaria(self, filtros: FiltrosAgro) -> RespuestaVentaDiariaAgro:
        """La serie día por día, un centro de operación por fila.

        El rango se valida **antes de tocar la base**, con las mismas dos
        guardas y los **mismos códigos de error** que el reporte de carnes
        —`rango_invertido` y `rango_excesivo`—, y se reutilizan a propósito: es
        el mismo control de la misma barra de filtros y el frontend ya sabe
        tratarlos. Un rango invertido se rechaza en lugar de devolver la tabla
        vacía que saldría de forma natural, porque eso haría pasar un error de
        captura por «no hubo ventas».

        La línea de referencia es `presupuesto_mensual / H` **por centro**, que
        sale de la dimensión `centro_operacion`: es la única de las cuatro que
        reparte la meta por la unidad que tiene calendario. El total es
        `Σ (P_i / H_i)`, la suma de las referencias de las filas, y no el
        presupuesto agregado partido por unos días ponderados: con cualquier
        otra fórmula la fila de totales no cuadraría con las que tiene encima.
        """
        ctx = self._contexto(filtros)
        desde, hasta = self._rango(ctx, filtros)
        fechas = _rango_fechas(desde, hasta)

        consulta = (
            select(AgroVentaLinea.centro_id, AgroVentaLinea.fecha, func.sum(_columna(ctx.medida)))
            .where(*self._filtros_base(ctx, desde=desde, hasta=hasta, por_periodo=False))
            .group_by(AgroVentaLinea.centro_id, AgroVentaLinea.fecha)
        )
        por_dia: dict[int, dict[date, Decimal]] = defaultdict(dict)
        for centro_id, dia, total in self._sesion.execute(consulta):
            por_dia[centro_id][dia] = Decimal(total or 0)

        plan = self._plan(ctx, DimensionPresupuesto.CENTRO_OPERACION)
        decimales = ctx.medida.decimales

        filas: list[FilaVentaDiariaAgro] = []
        suma_dia: list[Decimal | None] = [None] * len(fechas)
        suma_total = CERO
        referencia_total = CERO
        alguno_presupuestado = False
        referencia_completa = True
        referencias: dict[str, Decimal | None] = {}

        for centro in self._centros_visibles(ctx):
            valores = [por_dia.get(centro.id, {}).get(dia) for dia in fechas]
            total = sum((v for v in valores if v is not None), start=CERO)
            filas.append(
                FilaVentaDiariaAgro(
                    centro=centro.clave,
                    nombre=centro.nombre,
                    valores=[redondear(v, decimales) for v in valores],
                    total=redondear_no_nulo(total, decimales),
                )
            )
            # La fila de totales se acumula sobre los mismos valores que se
            # acaban de publicar: así cuadra con la suma de sus filas por
            # construcción y no por coincidencia. Un día sin venta en **ningún**
            # centro sigue siendo `None` —«no hay dato»— y no cero.
            for indice, valor in enumerate(valores):
                if valor is not None:
                    suma_dia[indice] = (suma_dia[indice] or CERO) + valor
            suma_total += total

            meta = self._meta(plan, centro.clave, ctx.medida)
            datos = ctx.dias.get(centro.id)
            diario = presupuesto_diario(meta, datos.dias_habiles if datos else None)
            referencias[centro.clave] = redondear(diario, decimales)
            if meta is None:
                continue
            alguno_presupuestado = True
            if diario is None:
                # El centro tiene meta y su calendario no está parametrizado: el
                # término es incalculable y sumar solo el resto publicaría una
                # referencia más baja que la real con pinta de completa (§7).
                referencia_completa = False
            else:
                referencia_total += diario

        return RespuestaVentaDiariaAgro(
            periodo=ctx.periodo.codigo,
            fecha_corte=hasta,
            desde=desde,
            hasta=hasta,
            medida=ctx.medida,
            fechas=fechas,
            presupuesto_diario_por_centro=referencias,
            filas=filas,
            totales=TotalesVentaDiariaAgro(
                valores=[redondear(v, decimales) for v in suma_dia],
                total=redondear_no_nulo(suma_total, decimales),
                presupuesto_diario=(
                    redondear(referencia_total, decimales)
                    if alguno_presupuestado and referencia_completa
                    else None
                ),
            ),
            parametros_calculo=self._parametros(ctx, None, DimensionPresupuesto.CENTRO_OPERACION),
        )

    def rango_venta_diaria(self, filtros: FiltrosAgro) -> tuple[date, date]:
        """El rango que usará la venta diaria con estos filtros, ya validado."""
        return self._rango(self._contexto(filtros), filtros)

    def seguimiento_diario(
        self, filtros: FiltrosAgro, conteo_documentos: ConteoDocumentos | None = None
    ) -> RespuestaSeguimientoDiarioAgro:
        """Canales, cortes, servicios y documentos por día y centro.

        Es la lectura de seguimiento que gerencia hace sobre la venta diaria:
        cuánto se facturó hoy de canales, de cortes y de servicios en Planta,
        cuánto facturó Montería en total y cuántas facturas se hicieron. La
        clasificación sale de las dimensiones de SIESA (tipo comercial para
        canales y cortes; tipo de ítem SERVICIOS para servicios) y `otros`
        recoge el resto para que los cuatro siempre sumen el total del día.

        `conteo_documentos` llega de la fuente de facturas; `None` significa que
        no se pudo contar y los documentos se publican `null`, sin tumbar el
        resto del reporte.
        """
        ctx = self._contexto(filtros)
        desde, hasta = self._rango(ctx, filtros)
        fechas = _rango_fechas(desde, hasta)
        decimales = ctx.medida.decimales

        def clase_de(tipo_item_id: int, tipo_comercial_id: int) -> str:
            item = ctx.catalogo.get(tipo_item_id)
            if item is not None and "SERVICIO" in sin_acentos(item.nombre).upper():
                return "servicios"
            comercial = ctx.catalogo.get(tipo_comercial_id)
            nombre = sin_acentos(comercial.nombre).upper() if comercial is not None else ""
            if "CANAL" in nombre:
                return "canales"
            if "CORT" in nombre:
                return "cortes"
            return "otros"

        consulta = (
            select(
                AgroVentaLinea.centro_id,
                AgroVentaLinea.fecha,
                AgroVentaLinea.tipo_item_id,
                AgroVentaLinea.tipo_comercial_id,
                func.sum(_columna(ctx.medida)),
            )
            .where(*self._filtros_base(ctx, desde=desde, hasta=hasta, por_periodo=False))
            .group_by(
                AgroVentaLinea.centro_id,
                AgroVentaLinea.fecha,
                AgroVentaLinea.tipo_item_id,
                AgroVentaLinea.tipo_comercial_id,
            )
        )
        # centro → fecha → clase → suma
        acumulado: dict[int, dict[date, dict[str, Decimal]]] = defaultdict(
            lambda: defaultdict(lambda: defaultdict(lambda: CERO))
        )
        for centro_id, dia, tipo_item_id, tipo_comercial_id, suma in self._sesion.execute(consulta):
            acumulado[centro_id][dia][clase_de(int(tipo_item_id), int(tipo_comercial_id))] += (
                Decimal(suma or 0)
            )

        def desglose(
            fecha: date, clases: dict[str, Decimal], documentos: int | None
        ) -> DesgloseDiaAgro:
            total = sum(clases.values(), start=CERO)
            return DesgloseDiaAgro(
                fecha=fecha,
                total=redondear_no_nulo(total, decimales),
                canales=redondear_no_nulo(clases.get("canales", CERO), decimales),
                cortes=redondear_no_nulo(clases.get("cortes", CERO), decimales),
                servicios=redondear_no_nulo(clases.get("servicios", CERO), decimales),
                otros=redondear_no_nulo(clases.get("otros", CERO), decimales),
                documentos=documentos,
            )

        centros: list[CentroSeguimientoAgro] = []
        suma_general: dict[date, dict[str, Decimal]] = defaultdict(
            lambda: defaultdict(lambda: CERO)
        )
        documentos_general: dict[date, int | None] = {}
        for centro in self._centros_visibles(ctx):
            dias: list[DesgloseDiaAgro] = []
            rango_clases: dict[str, Decimal] = defaultdict(lambda: CERO)
            rango_documentos: int | None = 0 if conteo_documentos is not None else None
            for fecha in fechas:
                clases = acumulado.get(centro.id, {}).get(fecha, {})
                documentos = (
                    conteo_documentos.get((centro.clave, fecha), 0)
                    if conteo_documentos is not None
                    else None
                )
                dias.append(desglose(fecha, clases, documentos))
                for clase, valor in clases.items():
                    rango_clases[clase] += valor
                    suma_general[fecha][clase] += valor
                if documentos is not None:
                    rango_documentos = (rango_documentos or 0) + documentos
                    documentos_general[fecha] = (documentos_general.get(fecha) or 0) + documentos
            centros.append(
                CentroSeguimientoAgro(
                    centro=centro.clave,
                    nombre=centro.nombre,
                    dias=dias,
                    acumulado=desglose(hasta, rango_clases, rango_documentos),
                )
            )

        total_clases: dict[str, Decimal] = defaultdict(lambda: CERO)
        for clases in suma_general.values():
            for clase, valor in clases.items():
                total_clases[clase] += valor
        total_documentos = (
            sum(v for v in documentos_general.values() if v is not None)
            if conteo_documentos is not None
            else None
        )
        total = CentroSeguimientoAgro(
            centro="",
            nombre="TOTAL",
            dias=[
                desglose(
                    fecha,
                    suma_general.get(fecha, {}),
                    documentos_general.get(fecha, 0) if conteo_documentos is not None else None,
                )
                for fecha in fechas
            ],
            acumulado=desglose(hasta, total_clases, total_documentos),
        )
        return RespuestaSeguimientoDiarioAgro(
            periodo=ctx.periodo.codigo,
            desde=desde,
            hasta=hasta,
            medida=ctx.medida,
            fechas=fechas,
            centros=centros,
            total=total,
            parametros_calculo=self._parametros(ctx, None, DimensionPresupuesto.CENTRO_OPERACION),
        )

    # ── Construcción del contexto ─────────────────────────────────────────────

    def _contexto(self, filtros: FiltrosAgro) -> _Contexto:
        periodo = obtener_periodo(self._sesion, filtros.periodo)
        catalogo = self._catalogo()
        return self._contexto_de(
            periodo, filtros, catalogo, self._resolver_centros(catalogo, filtros.centros)
        )

    def _catalogo(self) -> dict[int, AgroDimension]:
        """El catálogo entero de dimensiones, `{id: fila}`. Son ~900 miembros."""
        return {fila.id: fila for fila in self._sesion.execute(select(AgroDimension)).scalars()}

    def _resolver_centros(
        self, catalogo: dict[int, AgroDimension], centros: tuple[str, ...] | None
    ) -> list[int] | None:
        """Los `id` de los centros pedidos, o `None` si no se filtró."""
        return self._resolver_miembros(catalogo, TipoDimension.CENTRO_OPERACION, centros)

    @staticmethod
    def _resolver_miembros(
        catalogo: dict[int, AgroDimension], tipo: TipoDimension, claves: tuple[str, ...] | None
    ) -> list[int] | None:
        """Los `id` de los miembros pedidos de una dimensión, o `None` sin filtro.

        La clave se normaliza como en la ingesta, así que `res`, `RES` y
        `Res ` piden lo mismo. Una clave que no existe no da error: la lista
        sale sin ella y, si no queda ninguna, el `WHERE` no casa con nada.
        """
        if not claves:
            return None
        normalizadas = {normalizar_clave(tipo, clave) for clave in claves}
        return [
            fila.id
            for fila in catalogo.values()
            if fila.tipo == tipo.value and fila.clave in normalizadas
        ]

    def _miembros_pedidos(
        self, catalogo: dict[int, AgroDimension], filtros: FiltrosAgro
    ) -> dict[TipoDimension, list[int]]:
        pedidos: dict[TipoDimension, list[int]] = {}
        for tipo, claves in (
            (TipoDimension.TIPO_ITEM, filtros.tipos_item),
            (TipoDimension.ESPECIE, filtros.especies),
            (TipoDimension.TIPO_COMERCIAL, filtros.tipos_comerciales),
        ):
            ids = self._resolver_miembros(catalogo, tipo, claves)
            if ids is not None:
                pedidos[tipo] = ids
        return pedidos

    def _contexto_de(
        self,
        periodo: Periodo,
        filtros: FiltrosAgro,
        catalogo: dict[int, AgroDimension],
        centros_pedidos: list[int] | None,
    ) -> _Contexto:
        """El contexto de un período **sobre un catálogo ya cargado**.

        Existe separado de `_contexto` por la serie mensual, que arma doce
        contextos en una sola petición: rearmarlos con `_contexto` releería las
        ~900 filas de dimensiones doce veces y resolvería doce veces el mismo
        filtro de centros, para obtener siempre lo mismo.
        """
        corte = fecha_corte_efectiva(periodo, filtros.hasta)
        return _Contexto(
            periodo=periodo,
            fecha_corte=corte,
            medida=filtros.medida,
            umbrales=self._umbrales,
            catalogo=catalogo,
            dias=AgroCalendarioService(self._sesion).dias_por_centro(periodo, corte),
            filtros=filtros,
            centros_pedidos=centros_pedidos,
            miembros_pedidos=self._miembros_pedidos(catalogo, filtros),
        )

    def _plan(self, ctx: _Contexto, dimension: DimensionPresupuesto) -> PlanPresupuesto:
        """El plan de una dimensión, resuelto una vez por petición.

        Se cachea por dimensión y **nunca se mezclan dos**: el caché es un mapa
        de dimensión a plan, no una bolsa de importes.
        """
        plan = ctx._planes.get(dimension)
        if plan is None:
            plan = self._presupuesto.plan(ctx.periodo, dimension)
            ctx._planes[dimension] = plan
        return plan

    # ── Agregación ────────────────────────────────────────────────────────────

    def _filtros_base(
        self,
        ctx: _Contexto,
        *,
        desde: date | None = None,
        hasta: date | None = None,
        por_periodo: bool = True,
    ) -> list[ColumnElement[bool]]:
        """**El único sitio donde se construye el `WHERE` de la venta.**

        Que sea uno solo es lo que garantiza que ninguna consulta se olvide de
        excluir el impuesto ni el obsequio: si el filtro estuviera repetido en
        cada método, la primera copia que se quedara sin él publicaría el
        recaudo de terceros o el producto regalado como venta y el total
        subiría sin que nada fallara.
        """
        criterios: list[ColumnElement[bool]] = [solo_venta()]
        if por_periodo and ctx.filtros.desde is None:
            criterios.append(AgroVentaLinea.periodo_id == ctx.periodo.id)
            criterios.append(AgroVentaLinea.fecha <= ctx.fecha_corte)
        elif por_periodo:
            desde, hasta = self._rango(ctx, ctx.filtros)
            criterios.append(AgroVentaLinea.fecha >= desde)
            criterios.append(AgroVentaLinea.fecha <= hasta)
        else:
            if desde is not None:
                criterios.append(AgroVentaLinea.fecha >= desde)
            if hasta is not None:
                criterios.append(AgroVentaLinea.fecha <= hasta)
        if ctx.centros_pedidos is not None:
            criterios.append(AgroVentaLinea.centro_id.in_(ctx.centros_pedidos or [-1]))
        for tipo, ids in ctx.miembros_pedidos.items():
            criterios.append(COLUMNA_DIMENSION[tipo].in_(ids or [-1]))
        return criterios

    def _agregar(
        self, ctx: _Contexto, columnas: Sequence[InstrumentedAttribute[int]]
    ) -> dict[tuple[int, ...], TotalesAgro]:
        """`GROUP BY` sobre las columnas pedidas, con las sumas de `COLUMNAS_TOTALES`."""
        consulta: Select[tuple[object, ...]] = (
            select(*columnas, *COLUMNAS_TOTALES).where(*self._filtros_base(ctx)).group_by(*columnas)
        )
        anchura = len(columnas)
        return {
            tuple(int(v) for v in fila[:anchura]): _totales_de(fila[anchura:])
            for fila in self._sesion.execute(consulta)
        }

    def agregar_rango(
        self,
        filtros: FiltrosAgro,
        desde: date,
        hasta: date,
        columnas: Sequence[InstrumentedAttribute[object]],
    ) -> dict[tuple[object, ...], TotalesAgro]:
        """`GROUP BY` sobre un rango de fechas **cualquiera**, con los filtros de pantalla.

        Es la puerta que usa la inteligencia gerencial para mirar meses
        anteriores —el mismo corte del mes pasado, el perfil por día de la
        semana del trimestre, la frecuencia habitual de un servicio— sin
        reescribir el `WHERE`: pasa por `_filtros_base`, así que excluye el
        impuesto y respeta centro, tipo de ítem, especie y tipo comercial
        exactamente igual que cualquier reporte. Las columnas pueden ser una
        dimensión o la propia `fecha`; las claves del resultado salen tal como
        las entrega la base.
        """
        ctx = self._contexto(filtros)
        criterios = self._filtros_base(ctx, desde=desde, hasta=hasta, por_periodo=False)
        consulta: Select[tuple[object, ...]] = (
            select(*columnas, *COLUMNAS_TOTALES).where(*criterios).group_by(*columnas)
        )
        anchura = len(columnas)
        return {
            tuple(fila[:anchura]): _totales_de(fila[anchura:])
            for fila in self._sesion.execute(consulta)
        }

    def _agregar_cubo(
        self, ctx: _Contexto, columnas: Sequence[InstrumentedAttribute[int]]
    ) -> dict[tuple[int, ...], TotalesCuboAgro]:
        """Agrupa las medidas del cubo en una sola consulta.

        Los dos conteos de costo y utilidad preservan su semántica de origen:
        si SIESA omitió una de esas medidas en cualquier línea de una
        combinación, la columna completa se publica vacía. Sumar los valores
        presentes la convertiría en una cifra aparentemente precisa pero
        incompleta.
        """
        consulta = (
            select(
                *columnas,
                func.sum(AgroVentaLinea.cantidad_inv),
                func.sum(KILOS_VENTA),
                func.sum(AgroVentaLinea.valor_bruto),
                func.sum(AgroVentaLinea.valor_subtotal),
                func.sum(AgroVentaLinea.total_neto),
                func.sum(AgroVentaLinea.total_costo),
                func.count(),
                func.count(AgroVentaLinea.total_costo),
                func.sum(AgroVentaLinea.utilidad_bruta),
                func.count(AgroVentaLinea.utilidad_bruta),
                func.sum(AgroVentaLinea.lineas_facturadas),
            )
            .where(*self._filtros_base(ctx))
            .group_by(*columnas)
        )
        anchura = len(columnas)
        agregados: dict[tuple[int, ...], TotalesCuboAgro] = {}
        for fila in self._sesion.execute(consulta):
            (
                cantidad,
                kilos,
                bruto,
                subtotal,
                neto,
                costo,
                lineas,
                con_costo,
                utilidad,
                con_utilidad,
                facturadas,
            ) = fila[anchura:]
            agregados[tuple(int(valor) for valor in fila[:anchura])] = TotalesCuboAgro(
                cantidad=_dec(cantidad),
                kilos=_dec(kilos),
                valor_bruto=_dec(bruto),
                valor_subtotal=_dec(subtotal),
                valor_neto=_dec(neto),
                costo=_dec(costo),
                costo_completo=_ent(lineas) == _ent(con_costo),
                utilidad_bruta=_dec(utilidad) if utilidad is not None else None,
                utilidad_completa=_ent(lineas) == _ent(con_utilidad),
                lineas=_ent(facturadas),
            )
        return agregados

    def _ultima_venta(self, ctx: _Contexto, columna: InstrumentedAttribute[int]) -> dict[int, date]:
        """El último día con venta de cada miembro, **dentro del corte**.

        Consulta aparte y no una columna más de `_agregar` porque aquella la
        comparten el resumen y los dos cruces, y un `MAX(fecha)` por cada
        combinación de tres ejes es trabajo que nadie mira. Aquí es una
        agregación sobre la misma tabla ya filtrada: barata y de un solo grano.
        """
        consulta = (
            select(columna, func.max(AgroVentaLinea.fecha))
            .where(*self._filtros_base(ctx))
            .group_by(columna)
        )
        return {int(clave): fecha for clave, fecha in self._sesion.execute(consulta) if fecha}

    # ── Armado de filas ───────────────────────────────────────────────────────

    def _indicadores(
        self,
        ctx: _Contexto,
        totales: TotalesAgro,
        base_participacion: Decimal,
        *,
        presupuesto: Decimal | None,
        dias_habiles: Decimal | None,
        dias_trabajados: Decimal | None,
        ideal_agregado: Decimal | None,
    ) -> IndicadoresAgro:
        """Los indicadores de una fila, calculados **por el dominio**.

        `venta_valor` viaja siempre en pesos aunque el reporte se esté mirando
        en kilos: el margen es un concepto monetario y calcularlo sobre kilos
        daría un número sin significado.

        La `participacion` se divide entre la venta **total del corte**, que
        llega en `base_participacion`, y no entre la suma de las filas
        publicadas: con el top-N como denominador las participaciones sumarían
        100 % por construcción.
        """
        resultado = calcular_indicadores(
            InsumosIndicadores(
                venta=totales.medida(ctx.medida),
                venta_valor=totales.valor,
                costo=totales.costo,
                costo_completo=totales.costo_completo,
                presupuesto=presupuesto,
                dias_habiles=dias_habiles,
                dias_trabajados=dias_trabajados,
                ideal_agregado=ideal_agregado,
            ),
            ctx.umbrales,
            decimales_medida=ctx.medida.decimales,
        )
        return IndicadoresAgro(
            venta=resultado.venta,
            venta_valor=redondear_no_nulo(totales.valor, 2),
            kilos=redondear_no_nulo(totales.kilos, 3),
            cantidad=redondear_no_nulo(totales.cantidad, 3),
            lineas_facturadas=totales.lineas,
            participacion=redondear_porcentaje(
                dividir(totales.medida(ctx.medida), base_participacion)
            ),
            margen_valor=resultado.margen_valor,
            margen_porcentaje=resultado.margen_porcentaje,
            presupuesto=resultado.presupuesto,
            cumplimiento=resultado.cumplimiento,
            ideal=resultado.ideal,
            brecha=resultado.brecha,
            semaforo=resultado.semaforo,
            proyeccion=resultado.proyeccion,
            cumplimiento_proyectado=resultado.cumplimiento_proyectado,
            venta_diaria_promedio=resultado.venta_diaria_promedio,
            venta_diaria_requerida=resultado.venta_diaria_requerida,
            dias_habiles=resultado.dias_habiles,
            dias_trabajados=resultado.dias_trabajados,
        )

    @staticmethod
    def _meta(plan: PlanPresupuesto | None, clave: str, medida: Medida) -> Decimal | None:
        """La meta de un miembro en la medida del reporte, o `None`.

        `None` cuando ese miembro no está presupuestado: el cumplimiento sale
        vacío y el semáforo `SIN_PRESUPUESTO`, nunca en rojo. Vender sin meta no
        es incumplir; es no tener contra qué medir.
        """
        if plan is None:
            return None
        return plan.monto_de(clave) if medida is Medida.VALOR else plan.kilos_de(clave)

    def _meta_consolidada(
        self,
        ctx: _Contexto,
        plan: PlanPresupuesto | None,
        dimension: DimensionPresupuesto | None,
        medida: Medida,
        claves: set[str] | None,
    ) -> Decimal | None:
        """Resuelve el presupuesto solo desde la dimensión activa del reporte."""
        if dimension is None or medida is not Medida.VALOR:
            return None
        return self._meta_total(plan, medida, claves)

    @staticmethod
    def _meta_total(
        plan: PlanPresupuesto | None, medida: Medida, claves: set[str] | None = None
    ) -> Decimal | None:
        """El total de **una** dimensión, restringido a lo que el filtro deja ver.

        Las cuatro dimensiones reparten el mismo total, así que el total de
        cualquiera de ellas es el presupuesto de la compañía. Por eso aquí no
        hay ninguna suma entre dimensiones ni puede haberla: se usa el plan que
        corresponde al eje que se está mirando y punto.

        **`claves` es el denominador del cumplimiento y por eso existe.** Con un
        filtro de centro activo, la venta del consolidado es la de los centros
        pedidos y su meta tiene que ser la de esos mismos centros. Sumando el
        plan entero se comparaba la venta de Montería contra la meta de Montería
        **más la de Planta**, y el cumplimiento salía muy por debajo del real —en
        la fila del centro salía bien y en el consolidado mal, contradiciéndose
        en la misma pantalla—. Es la regla que carnes ya fija en
        `test_el_presupuesto_del_consolidado_tambien_se_limita_a_los_puntos_pedidos`.

        Si ninguno de los miembros pedidos tiene meta el resultado es `None`, no
        cero: no hay vara contra la que medir lo que se está enseñando.
        """
        if plan is None or not plan.definido:
            return None
        if claves is None:
            return plan.total_monto if medida is Medida.VALOR else plan.total_kilos

        metas = [meta for clave, meta in plan.metas.items() if clave in claves]
        if not metas:
            return None
        # Sin lambda: en contexto tipado una funcion anonima sin anotar es una
        # llamada a ciegas, y aqui lo que se suma es dinero.
        if medida is Medida.VALOR:
            return sum((meta.monto for meta in metas), start=CERO)
        return sum((meta.kilos for meta in metas), start=CERO)

    def _claves_del_filtro(
        self, ctx: _Contexto, dimension: DimensionPresupuesto | None
    ) -> set[str] | None:
        """A qué miembros del plan limitan los filtros activos.

        Tres respuestas posibles, y las tres significan cosas distintas:

        - `None`: ningún filtro recorta esta dimensión; vale el plan entero.
        - Un conjunto con claves: el filtro nombra miembros **de esta misma
          dimensión** —centros con el plan de centro, especies con el de
          especie— y la meta es la suma de esos miembros.
        - El conjunto **vacío**: hay un filtro de catálogo sobre **otra**
          dimensión —se mira la venta de RES con el plan de centro— y la meta
          no se puede proyectar sobre lo que se está enseñando. `_meta_total`
          lo traduce a `None`: no hay vara, en vez de comparar la venta de una
          especie contra la meta de la compañía entera.

        El filtro de centro sobre una dimensión que no es el centro conserva el
        comportamiento vigente (la meta entera); ver la nota PENDIENTE en
        `resumen`.
        """
        if dimension is None:
            return None
        tipo_plan = TipoDimension(dimension.value)
        claves: set[str] | None = None
        for tipo, ids in ctx.miembros_pedidos.items():
            if tipo is not tipo_plan:
                return set()
            claves = {ctx.catalogo[i].clave for i in ids if i in ctx.catalogo}
        if ctx.centros_pedidos is not None and dimension is DimensionPresupuesto.CENTRO_OPERACION:
            claves = {centro.clave for centro in self._centros_visibles(ctx)}
        return claves

    # ── Días hábiles y trabajados ─────────────────────────────────────────────

    def _dias_centro(
        self, ctx: _Contexto, centro_id: int
    ) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
        """`H`, `T` e `ideal` de un centro. El ideal es `T / H`, sin ponderar."""
        datos = ctx.dias.get(centro_id)
        if datos is None:
            return None, None, None
        return datos.dias_habiles, datos.dias_trabajados, None

    def _dias_compania(
        self, ctx: _Contexto
    ) -> tuple[Decimal | None, Decimal | None, Decimal | None]:
        """`H`, `T` e `ideal` de la compañía, para los ejes que no son el centro.

        Un vendedor factura en los dos centros, así que su `H` no es el de
        ninguno de ellos: es el de la compañía. Y el de la compañía se pondera
        **por el presupuesto de la dimensión `centro_operacion`**, que es la
        única de las cuatro que reparte la meta por la unidad que tiene
        calendario. Tres decisiones, cada una con su motivo:

        1. **Ponderar y no promediar a secas.** Si Planta presupuesta veinte
           veces más que Montería, la vara de la compañía se parece muchísimo
           más a la de Planta; el promedio simple le pondría una que no le
           corresponde. Sin presupuesto contra el que ponderar queda el promedio
           simple de los centros con calendario, que es lo único que hay.

        2. **Siempre con el presupuesto en pesos**, nunca con el de la medida en
           curso. El calendario no sabe si el usuario está mirando pesos o
           kilos, y ponderar con el de la medida hacía que el `ideal` —que es
           puro calendario— cambiara de valor al pulsar el interruptor
           pesos/kilos, y con él el semáforo.

        3. **`ideal` se pondera aparte, no se deriva de `T / H`.** La venta
           esperada al corte es `Σ(P_i × ideal_i)` y el presupuesto es `Σ P_i`,
           luego `ideal = Σ(P_i × ideal_i) / Σ P_i`. Ese número **no** coincide
           con el cociente de los promedios (desigualdad de Jensen: la media de
           cocientes no es el cociente de las medias). `H` y `T` conservan su
           significado propio —los días medios, que son los que proyectan y los
           que dejan `H − T` como días restantes— y el ideal va aparte.

        Con un solo centro los tres valores son exactamente los suyos, sin
        distorsión alguna.
        """
        plan = self._plan(ctx, DimensionPresupuesto.CENTRO_OPERACION)
        pesos: dict[int, Decimal] = {}
        for centro in self._centros_visibles(ctx):
            monto = plan.monto_de(centro.clave)
            pesos[centro.id] = monto if monto is not None else CERO

        habiles = self._ponderar(ctx, pesos, lambda d: d.dias_habiles)
        trabajados = self._ponderar(ctx, pesos, lambda d: d.dias_trabajados)
        ideal_ponderado = self._ponderar(
            ctx, pesos, lambda d: dividir(d.dias_trabajados, d.dias_habiles)
        )
        return habiles, trabajados, ideal_ponderado

    def _ponderar(
        self,
        ctx: _Contexto,
        pesos: dict[int, Decimal],
        magnitud: _Magnitud,
    ) -> Decimal | None:
        """Media de `magnitud` sobre los centros, ponderada por `pesos`.

        Devuelve **precisión completa**. Redondear aquí sería el defecto: `H` y
        `T` cuantizados alimentarían la proyección y la venta diaria requerida,
        y el error se multiplicaría por miles de millones. El redondeo es de
        publicación y vive en `calcular_indicadores`.
        """
        acumulado = CERO
        peso_total = CERO
        sueltos: list[Decimal] = []

        for centro_id, datos in ctx.dias.items():
            if centro_id not in pesos:
                continue
            valor = magnitud(datos)
            if valor is None:
                continue
            sueltos.append(valor)
            peso = pesos.get(centro_id, CERO)
            acumulado += valor * peso
            peso_total += peso

        if peso_total > CERO:
            return acumulado / peso_total
        if not sueltos:
            return None
        return sum(sueltos, start=CERO) / Decimal(len(sueltos))

    # ── Auxiliares ────────────────────────────────────────────────────────────

    def _centros_visibles(self, ctx: _Contexto) -> list[AgroDimension]:
        """Centros del catálogo que el filtro permite, ordenados por su código."""
        centros = [
            fila
            for fila in ctx.catalogo.values()
            if fila.tipo == TipoDimension.CENTRO_OPERACION.value
        ]
        if ctx.centros_pedidos is not None:
            permitidos = set(ctx.centros_pedidos)
            centros = [fila for fila in centros if fila.id in permitidos]
        return sorted(centros, key=lambda c: c.clave)

    def _rango(self, ctx: _Contexto, filtros: FiltrosAgro) -> tuple[date, date]:
        """El rango de la venta diaria, ya validado.

        Sin `desde` manda el período: del día 1 a la fecha de corte, que es el
        modo de siempre. Con `desde`, `hasta` pasa a ser el último día del rango
        y se toma tal cual, sin recortarlo contra el mes, porque recortarlo
        cortaría en seco el rango que cruza de mes.
        """
        if filtros.desde is None:
            return ctx.periodo.primer_dia, ctx.fecha_corte

        desde = filtros.desde
        hasta = filtros.hasta or date.today()
        if hasta < desde:
            raise ErrorRangoInvertido(
                f"El rango está invertido: «desde» ({desde}) es posterior a «hasta» ({hasta}).",
                detalles={"desde": str(desde), "hasta": str(hasta)},
            )
        dias = (hasta - desde).days + 1
        if dias > MAX_DIAS_RANGO:
            raise ErrorRangoExcesivo(
                f"El rango pedido son {dias} días y el máximo del reporte de venta diaria "
                f"es {MAX_DIAS_RANGO}. Para horizontes mayores use el resumen, que agrega "
                "por período.",
                detalles={"dias_solicitados": dias, "maximo_dias": MAX_DIAS_RANGO},
            )
        return desde, hasta

    def _parametros(
        self,
        ctx: _Contexto,
        fila: IndicadoresAgro | None,
        dimension: DimensionPresupuesto | None,
    ) -> ParametrosCalculoAgro:
        """`parametros_calculo`, con el cuadre y la conciliación dentro.

        El **cuadre** viaja en todos los reportes y no solo en la pantalla de
        presupuesto: un descuadre entre descomposiciones invalida la lectura de
        cualquiera de ellas, y quien mire un cumplimiento tiene derecho a
        enterarse sin ir a buscarlo a otra pantalla.

        La **conciliación** publica lo que se dejó fuera —el impuesto— para que
        la diferencia contra el ERP tenga explicación en lugar de convertirse en
        una búsqueda a ciegas.
        """
        valor, kilos, lineas = totales_impuesto(self._sesion, ctx.periodo.id, ctx.fecha_corte)
        return ParametrosCalculoAgro(
            fecha_corte=ctx.fecha_corte,
            dias_habiles=fila.dias_habiles if fila else None,
            dias_trabajados=fila.dias_trabajados if fila else None,
            umbrales=ctx.umbrales.a_diccionario(),
            dimension_presupuesto=dimension.value if dimension is not None else None,
            cuadre=self._presupuesto.cuadre_salida(ctx.periodo.codigo),
            conciliacion=ConciliacionAgro(
                impuesto_valor=redondear_no_nulo(valor, 2),
                impuesto_kilos=redondear_no_nulo(kilos, 3),
                impuesto_lineas=lineas,
            ),
        )


#: Magnitud derivada del calendario de un centro. Se pondera con la misma
#: máquina —`_ponderar`— sea cual sea, de modo que `H`, `T` e `ideal` de la
#: compañía usan exactamente los mismos pesos.


def _columna(medida: Medida) -> ColumnElement[Decimal]:
    """La columna que mide el reporte: el neto en pesos o los kilos que cuentan."""
    if medida is Medida.VALOR:
        return cast("ColumnElement[Decimal]", COLUMNA_VENTA)
    return cast("ColumnElement[Decimal]", KILOS_VENTA)


def _rango_fechas(desde: date, hasta: date) -> list[date]:
    if hasta < desde:
        return []
    return [desde + timedelta(days=n) for n in range((hasta - desde).days + 1)]


def _mismo_dia_mes_anterior(fecha: date) -> date | None:
    anio = fecha.year - 1 if fecha.month == 1 else fecha.year
    mes = 12 if fecha.month == 1 else fecha.month - 1
    if fecha.day > monthrange(anio, mes)[1]:
        return None
    return date(anio, mes, fecha.day)
