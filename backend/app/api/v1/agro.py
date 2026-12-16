"""Endpoints de la unidad **Agropecuaria**.

Es un negocio distinto del de carnes y por eso vive bajo su propio prefijo, con
sus propios servicios y su propio esquema. Lo que si comparte es el dominio de
indicadores: cumplimiento, ideal, proyeccion, semaforo y margen ponderado son
las mismas formulas de la seccion 4, ya probadas, y reescribirlas aqui seria
empezar a divergir desde el primer dia.

Sobre el presupuesto y su regla mas importante: se fija en **cuatro
descomposiciones del mismo total** —vendedor, centro, especie y tipo comercial—
y por eso **no existe ningun endpoint que devuelva «el presupuesto» sin decir de
que dimension**. Sumar dos de ellas daria el doble de la meta, asi que la API no
ofrece esa forma. Quien quiera el total de la compania elige una dimension, que
es justo la operacion correcta. El endpoint de cuadre compara las cuatro y
publica la diferencia cuando no coinciden: un descuadre entre dimensiones es un
error de captura y se hace visible en lugar de repararlo por cuenta propia.
"""

from __future__ import annotations

from datetime import date, timedelta
from enum import StrEnum
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Request,
    Response,
    UploadFile,
)

from app.api.v1 import AnalistaDep, GerenteDep
from app.application.services import agro_exportacion_service
from app.application.services.agro_calendario_service import AgroCalendarioService
from app.application.services.agro_costos_service import AgroCostosService
from app.application.services.agro_ingesta_service import AgroIngestaService
from app.application.services.agro_lineas_service import AgroLineasNegocioService
from app.application.services.agro_presupuesto_mensual_service import (
    AgroPresupuestoMensualService,
)
from app.application.services.agro_presupuesto_service import AgroPresupuestoService
from app.application.services.agro_reportes_service import AgroReportesService, FiltrosAgro
from app.application.services.inteligencia_comercial_service import InteligenciaComercialService
from app.application.services.inteligencia_gerencial_service import InteligenciaGerencialService
from app.core.db import UnidadDatos, sesion_ambito
from app.core.deps import (
    PERMISO_AGRO_CONFIGURAR_DIMENSIONES_CUBO,
    PERMISO_AGRO_CONFIGURAR_EJE_CRUCE,
    PERMISO_AGRO_CONFIGURAR_EJE_RESUMEN,
    PERMISO_AGRO_CONSULTAR_CALENDARIO,
    PERMISO_AGRO_CONSULTAR_COSTOS_MARGEN,
    PERMISO_AGRO_CONSULTAR_CRUCE_COMERCIAL,
    PERMISO_AGRO_CONSULTAR_CUBO_COMERCIAL,
    PERMISO_AGRO_CONSULTAR_INGESTA,
    PERMISO_AGRO_CONSULTAR_INTELIGENCIA_COMERCIAL,
    PERMISO_AGRO_CONSULTAR_INTELIGENCIA_GERENCIAL,
    PERMISO_AGRO_CONSULTAR_OBSEQUIOS,
    PERMISO_AGRO_CONSULTAR_PRESUPUESTO,
    PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS,
    PERMISO_AGRO_CONSULTAR_RESUMEN,
    PERMISO_AGRO_CONSULTAR_TAT,
    PERMISO_AGRO_CONSULTAR_VENTA_DIARIA,
    PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA,
    PERMISO_AGRO_DESCARGAR_CRUCE,
    PERMISO_AGRO_DESCARGAR_RESUMEN,
    PERMISO_AGRO_DESCARGAR_VENTA_DIARIA,
    SesionDep,
    UnidadDep,
    UsuarioDep,
    exigir_alguna_consulta_agro,
    exigir_permiso_consulta_agro,
    exigir_permiso_descarga_agro,
    leer_subida,
    validar_filtros_agro,
)
from app.core.errors import ErrorValidacion
from app.core.logging import obtener_logger
from app.domain.enums import EstadoCorrida, Medida
from app.infrastructure.fuentes.agro_documentos import (
    ErrorFuenteDocumentosAgro,
    FuenteDocumentosAgro,
)
from app.infrastructure.models.agro_vocabulario import (
    DimensionPresupuesto,
    EjeCruce,
    EjeResumen,
    TipoDimension,
)
from app.infrastructure.models.usuario import Usuario
from app.schemas.agro import (
    CalendarioAgroEntrada,
    CalendarioAgroSalida,
    CanalMapeoMensualEntrada,
    CanalMapeoMensualSalida,
    CategoriaVentaComercialAgro,
    CorridaAgroSalida,
    CuadrePresupuestoSalida,
    DetalleMensualEntrada,
    DetalleMensualSalida,
    EstadoCostosAgroSalida,
    HistorialAgroSalida,
    ItemUnidadEntrada,
    ItemUnidadSalida,
    MapeoMensualEntrada,
    MapeoMensualSalida,
    MiembroDimensionSalida,
    PresupuestoAgroEntrada,
    PresupuestoAgroSalida,
    PresupuestoDimensionSalida,
    PresupuestoEjecutivoMensualEntrada,
    RechazoAgroSalida,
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
    ResultadoCapturaCostosSalida,
    ResultadoCargaAgro,
    ResultadoImportacionComercial,
    ResumenEjecutivoPresupuestoSalida,
    ResumenPresupuestoMensualSalida,
    ServicioMensualEntrada,
    ServicioMensualSalida,
)
from app.schemas.agro_lineas import CumplimientoLineasSalida
from app.schemas.inteligencia import RespuestaInteligencia
from app.schemas.inteligencia_gerencial import RespuestaInteligenciaGerencial

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

logger = obtener_logger(__name__)

router = APIRouter(prefix="/agro", tags=["Agropecuaria"])

PeriodoQuery = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", examples=["2026-08"])

#: Mismos topes que la carga de presupuesto de carnes: el negocio sube el libro
#: entero, no una hoja recortada.
MAX_BYTES_CARGA = 60 * 1024 * 1024
MAX_DESCOMPRIMIDO_CARGA = 800 * 1024 * 1024
EXTENSIONES_CARGA = (".xlsx", ".xlsm", ".csv")


def _centros(valor: str | None) -> tuple[str, ...] | None:
    """Centros separados por coma. Igual que en carnes: estrecha, no ensancha.

    Vacio equivale a no filtrar: una barra que se limpia no pide el centro de
    codigo vacio.
    """
    if valor is None:
        return None
    codigos = tuple(dict.fromkeys(p.strip() for p in valor.split(",") if p.strip()))
    return codigos or None


def _dimensiones(valor: str) -> list[TipoDimension]:
    """Dimensiones separadas por coma, validadas contra ``TipoDimension``.

    Devuelve una lista no vacía y ordenada según se pidió. Un valor desconocido
    se rechaza como un parámetro inválido, antes de consultar la base.
    """
    partes = [p.strip() for p in valor.split(",") if p.strip()]
    if not partes:
        raise ErrorValidacion(
            "El parametro 'dimensiones' no puede estar vacio. Opciones: "
            + ", ".join(t.value for t in TipoDimension)
            + "."
        )
    dims: list[TipoDimension] = []
    for parte in partes:
        try:
            dims.append(TipoDimension(parte))
        except ValueError:
            raise ErrorValidacion(
                f"Dimension {parte!r} no valida. Opciones: "
                + ", ".join(t.value for t in TipoDimension)
                + "."
            ) from None
    if len(dims) > 3:
        raise ErrorValidacion(
            "El cubo admite hasta tres dimensiones por consulta. "
            "Reduzca la selección para conservar una lectura operativa."
        )
    if len(set(dims)) != len(dims):
        raise ErrorValidacion("Cada dimensión solo puede aparecer una vez en el cubo.")
    return dims


def _eje[E: StrEnum](enumerado: type[E], valor: str | None, por_defecto: E) -> E:
    """Valida el eje contra **su** enumerado y da un 404 con su motivo si no es.

    Sin esto, pedir el cruce vendedor-cliente al resumen levantaria un
    `ValueError` dentro del servicio y saldria como 500: un error del
    servidor para lo que es un parametro mal escrito.
    """
    if valor is None:
        return por_defecto
    try:
        return enumerado(valor)
    except ValueError:
        from app.core.errors import ErrorNoEncontrado

        opciones = ", ".join(miembro.value for miembro in enumerado)
        raise ErrorNoEncontrado(f"Eje {valor!r} no valido. Opciones: {opciones}.") from None


def _filtros(
    periodo: str,
    hasta: date | None,
    desde: date | None,
    centro: str | None,
    medida: Medida,
    tipo_item: str | None = None,
    especie: str | None = None,
    tipo_comercial: str | None = None,
) -> FiltrosAgro:
    return FiltrosAgro(
        periodo=periodo,
        hasta=hasta,
        desde=desde,
        centros=_centros(centro),
        medida=medida,
        tipos_item=_centros(tipo_item),
        especies=_centros(especie),
        tipos_comerciales=_centros(tipo_comercial),
    )


#: Los tres filtros de catálogo (tipo de ítem, especie, tipo comercial) que
#: comparten los reportes del período. Van como claves del origen separadas
#: por coma —`RES,CERDO`— igual que `centro`. Ausente o vacío = no filtrar.
TipoItemQuery = Query(default=None, description="Claves de tipo de ítem separadas por coma")
EspecieQuery = Query(default=None, description="Claves de especie separadas por coma")
TipoComercialQuery = Query(default=None, description="Claves de tipo comercial separadas por coma")


def _configuracion_agro(
    usuario: Usuario, peticion: Request, permiso: str, parametro: str, predeterminado: str
) -> None:
    if peticion.query_params.get(parametro, predeterminado) == predeterminado:
        return

    if (
        usuario.rol == "CONSULTA"
        and any(
            permiso_usuario.codigo.startswith("PERMISO_AGRO_")
            for permiso_usuario in usuario.permisos
        )
        and not usuario.tiene_permiso(permiso)
    ):
        from app.core.errors import ErrorAutorizacion

        raise ErrorAutorizacion("No tiene permiso para configurar esta vista de Agropecuaria.")


# ── Reportes ──────────────────────────────────────────────────────────────────


@router.get("/resumen", response_model=RespuestaResumenAgro, summary="Venta por un eje")
def resumen(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_RESUMEN))
    ],
    sesion: SesionDep,
    peticion: Request,
    por: EjeResumen,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaResumenAgro:
    """Venta, kilos y margen agrupados por centro, especie, vendedor, cliente...

    Cuando el eje coincide con una dimension presupuestada, la respuesta trae
    ademas cumplimiento, ideal, proyeccion y semaforo.
    """
    validar_filtros_agro(usuario, peticion)
    _configuracion_agro(
        usuario,
        peticion,
        PERMISO_AGRO_CONFIGURAR_EJE_RESUMEN,
        "por",
        EjeResumen.CENTRO_OPERACION.value,
    )
    return AgroReportesService(sesion).resumen(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial), por
    )


@router.get(
    "/cumplimiento-lineas",
    response_model=CumplimientoLineasSalida,
    summary="Cumplimiento por linea de negocio",
)
def cumplimiento_lineas(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_RESUMEN))
    ],
    sesion: SesionDep,
    peticion: Request,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
) -> CumplimientoLineasSalida:
    """La tabla ejecutiva del negocio: presupuesto, venta, cumplimiento y
    proyeccion por linea (Gerencia comercial, Oficina, Servicios, Negocios
    especiales, Monteria) y sus totales. El presupuesto es la captura de
    `PUT /agro/presupuesto-mensual/ejecutivo`; la venta se clasifica por
    vendedor, tipo de item y centro.
    """
    validar_filtros_agro(usuario, peticion)
    return AgroLineasNegocioService(sesion).cumplimiento(periodo, hasta)


@router.get(
    "/costos-margen", response_model=RespuestaCostosAgro, summary="Costos y margen Agropecuaria"
)
def costos_margen_agro(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_COSTOS_MARGEN))
    ],
    sesion: SesionDep,
    peticion: Request,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaCostosAgro:
    validar_filtros_agro(usuario, peticion)
    return AgroReportesService(sesion).costos_margen(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial)
    )


@router.get(
    "/ventas-comerciales",
    response_model=RespuestaVentasComercialesAgro,
    summary="Ventas por categoría comercial y especie",
)
def ventas_comerciales(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS))
    ],
    sesion: SesionDep,
    peticion: Request,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaVentasComercialesAgro:
    validar_filtros_agro(usuario, peticion)
    return AgroReportesService(sesion).ventas_comerciales(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial)
    )


@router.get(
    "/ventas-comerciales/detalle",
    response_model=RespuestaDetalleVentaComercialAgro,
    summary="Detalle por producto de una categoría comercial",
)
def detalle_ventas_comerciales(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS))
    ],
    sesion: SesionDep,
    peticion: Request,
    categoria: CategoriaVentaComercialAgro,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaDetalleVentaComercialAgro:
    validar_filtros_agro(usuario, peticion)
    return AgroReportesService(sesion).detalle_ventas_comerciales(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial),
        categoria,
    )


@router.get(
    "/serie-mensual",
    response_model=RespuestaSerieMensualAgro,
    summary="El año mes a mes por un eje, en pesos y kilos",
)
def serie_mensual(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS))
    ],
    sesion: SesionDep,
    peticion: Request,
    anio: Annotated[int, Query(ge=2000, le=2100, examples=[2026])],
    por: EjeResumen = EjeResumen.CENTRO_OPERACION,
    centro: str | None = None,
    hasta: date | None = None,
) -> RespuestaSerieMensualAgro:
    """El año en doce columnas: venta, meta, cumplimiento y proyección por mes.

    Es el único reporte agropecuario que **no** lleva `periodo`, porque el año
    entero es su unidad. Lleva `anio` y una fecha de corte que se aplica una sola
    vez: los meses cerrados salen completos y el mes en curso hasta el corte.

    Tampoco lleva `medida`, y esa es la otra diferencia deliberada: publica
    pesos y kilos en la misma respuesta. El tablero enseña las dos columnas una
    al lado de otra, y pedirlo dos veces obligaría a casar dos listas de doce
    meses por índice para volver a juntar lo que nunca debió separarse.
    """
    validar_filtros_agro(usuario, peticion)
    _configuracion_agro(
        usuario,
        peticion,
        PERMISO_AGRO_CONFIGURAR_EJE_RESUMEN,
        "por",
        EjeResumen.CENTRO_OPERACION.value,
    )
    return AgroReportesService(sesion).serie_mensual(
        anio, por, centros=_centros(centro), hasta=hasta
    )


@router.get(
    "/cubo",
    response_model=RespuestaCuboAgro,
    summary="Cubo de ventas: N dimensiones, todas las medidas",
)
def cubo(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_CUBO_COMERCIAL))
    ],
    sesion: SesionDep,
    peticion: Request,
    dimensiones: str = Query(
        ...,
        description=(
            "Dimensiones separadas por coma, en orden: "
            "'tipo_comercial,grupo,tipo_item'. Valores validos: "
            "centro_operacion, tipo_item, especie, tipo_comercial, grupo, "
            "vendedor, cliente, item."
        ),
        examples=["tipo_comercial,grupo,tipo_item"],
    ),
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaCuboAgro:
    """Venta agregada por cualquier combinacion de dimensiones.

    Replica el «Filtro Cubo» del ERP SIESA: el negocio elige que dimensiones
    poner en las filas y el cubo agrega la venta por esa combinacion, con todas
    las medidas que trae la fuente (cantidad, kilos, valor bruto, valor
    subtotal, valor neto, costo y utilidad). El total refleja el corte entero,
    sin truncar.
    """
    validar_filtros_agro(usuario, peticion)
    _configuracion_agro(
        usuario,
        peticion,
        PERMISO_AGRO_CONFIGURAR_DIMENSIONES_CUBO,
        "dimensiones",
        "tipo_comercial,grupo,tipo_item",
    )
    dims = _dimensiones(dimensiones)
    return AgroReportesService(sesion).cubo(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial), dims
    )


@router.get("/cruce", response_model=RespuestaCruceAgro, summary="Vendedor x cliente [x producto]")
def cruce(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_CRUCE_COMERCIAL))
    ],
    sesion: SesionDep,
    peticion: Request,
    por: EjeCruce,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaCruceAgro:
    validar_filtros_agro(usuario, peticion)
    _configuracion_agro(
        usuario, peticion, PERMISO_AGRO_CONFIGURAR_EJE_CRUCE, "por", EjeCruce.VENDEDOR_CLIENTE.value
    )
    return AgroReportesService(sesion).cruce(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial), por
    )


@router.get(
    "/cruce/jerarquia",
    response_model=RespuestaJerarquiaCruceAgro,
    summary="Vendedor → cliente → producto con subtotales",
)
def jerarquia_cruce(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_CRUCE_COMERCIAL))
    ],
    sesion: SesionDep,
    peticion: Request,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaJerarquiaCruceAgro:
    """El árbol completo del corte: ningún nivel se recorta, cada uno suma sus hijos."""
    validar_filtros_agro(usuario, peticion)
    return AgroReportesService(sesion).jerarquia_cruce(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial)
    )


@router.get(
    "/cruce/diario",
    response_model=RespuestaComparativoDiarioCruce,
    summary="Comparativo diario vendedor-cliente vs mes anterior",
)
def comparativo_cruce_diario(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_CRUCE_COMERCIAL))
    ],
    sesion: SesionDep,
    peticion: Request,
    vendedor: str = Query(min_length=1, max_length=120),
    cliente: str = Query(min_length=1, max_length=120),
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaComparativoDiarioCruce:
    validar_filtros_agro(usuario, peticion)
    _configuracion_agro(
        usuario, peticion, PERMISO_AGRO_CONFIGURAR_EJE_CRUCE, "por", EjeCruce.VENDEDOR_CLIENTE.value
    )
    return AgroReportesService(sesion).comparativo_cruce_diario(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial),
        vendedor,
        cliente,
    )


@router.get("/venta-diaria", response_model=RespuestaVentaDiariaAgro, summary="Venta dia por dia")
def venta_diaria(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_VENTA_DIARIA))
    ],
    sesion: SesionDep,
    peticion: Request,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaVentaDiariaAgro:
    validar_filtros_agro(usuario, peticion)
    return AgroReportesService(sesion).venta_diaria(
        _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial)
    )


@router.get(
    "/venta-diaria/seguimiento",
    response_model=RespuestaSeguimientoDiarioAgro,
    summary="Seguimiento diario: canales, cortes, servicios y documentos",
)
def seguimiento_venta_diaria(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_VENTA_DIARIA))
    ],
    sesion: SesionDep,
    peticion: Request,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaSeguimientoDiarioAgro:
    """Mismo rango y filtros que `/venta-diaria`, abierto por clase de venta.

    Los documentos se cuentan en vivo desde SIESA; si esa consulta falla, el
    reporte sale igual con `documentos` en `null` y el motivo en
    `documentos_error`: la venta del día no depende de que las facturas
    respondan.
    """
    validar_filtros_agro(usuario, peticion)
    filtros = _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial)
    servicio = AgroReportesService(sesion)
    rango_desde, rango_hasta = servicio.rango_venta_diaria(filtros)
    conteo = None
    error_documentos: str | None = None
    try:
        fuente = FuenteDocumentosAgro()
        try:
            conteo = fuente.conteo(rango_desde, rango_hasta)
        finally:
            fuente.cerrar()
    except (ErrorFuenteDocumentosAgro, ErrorValidacion) as exc:
        error_documentos = str(exc)
        logger.warning("agro_documentos_no_disponibles", error=error_documentos)
    respuesta = servicio.seguimiento_diario(filtros, conteo)
    respuesta.documentos_error = error_documentos
    return respuesta


@router.get(
    "/exportar/{reporte}",
    summary="Exportar un reporte de agropecuaria a Excel",
    response_class=Response,
    responses={200: {"content": {TIPO_XLSX: {}}, "description": "Libro .xlsx"}},
)
def exportar(
    reporte: Annotated[str, "resumen | cruce | venta-diaria"],
    usuario: UsuarioDep,
    sesion: SesionDep,
    peticion: Request,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = None,
    centro: str | None = None,
    medida: Medida = Medida.VALOR,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
    por: str | None = None,
) -> Response:
    """Exporta **lo mismo que muestra la pantalla**, con los mismos filtros.

    La ruta lleva el reporte al final —`/agro/exportar/resumen`— y no al
    principio como en carnes: un `/agro/{reporte}/exportar` capturaria tambien
    `/agro/presupuesto/cuadre` y `/agro/ingesta/corridas`, que ya existen y que
    FastAPI resolveria contra el comodin segun el orden de registro. Aqui el
    prefijo fijo no se puede confundir con nada.

    `por` es el eje —los valores de `EjeResumen` o de `EjeCruce` segun el
    reporte—. Se recibe como texto y se valida contra el enumerado que
    corresponde, para que un eje de cruce pedido al resumen sea un 404 con su
    motivo y no un 500.
    """
    from app.core.errors import ErrorNoEncontrado

    validar_filtros_agro(usuario, peticion)
    permisos_descarga = {
        "resumen": PERMISO_AGRO_DESCARGAR_RESUMEN,
        "cumplimiento-lineas": PERMISO_AGRO_DESCARGAR_RESUMEN,
        "cruce": PERMISO_AGRO_DESCARGAR_CRUCE,
        "venta-diaria": PERMISO_AGRO_DESCARGAR_VENTA_DIARIA,
    }
    exigir_permiso_descarga_agro(permisos_descarga.get(reporte, ""))(usuario)

    filtros = _filtros(periodo, hasta, desde, centro, medida, tipo_item, especie, tipo_comercial)
    servicio = AgroReportesService(sesion)

    if reporte == "resumen":
        contenido = agro_exportacion_service.exportar_resumen(
            servicio.resumen(filtros, _eje(EjeResumen, por, EjeResumen.CENTRO_OPERACION))
        )
    elif reporte == "cumplimiento-lineas":
        contenido = agro_exportacion_service.exportar_cumplimiento_lineas(
            AgroLineasNegocioService(sesion).cumplimiento(periodo, hasta)
        )
    elif reporte == "cruce":
        contenido = agro_exportacion_service.exportar_cruce(
            servicio.cruce(filtros, _eje(EjeCruce, por, EjeCruce.VENDEDOR_CLIENTE))
        )
    elif reporte == "venta-diaria":
        contenido = agro_exportacion_service.exportar_venta_diaria(servicio.venta_diaria(filtros))
    else:
        raise ErrorNoEncontrado(f"No existe el reporte {reporte!r} en agropecuaria.")

    sufijo = f"-{por}" if por else ""
    nombre = f"sigrep-agro-{reporte}{sufijo}-{periodo}.xlsx"
    return Response(
        content=contenido,
        media_type=TIPO_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )


# ── Presupuesto ───────────────────────────────────────────────────────────────


@router.get(
    "/presupuesto",
    response_model=list[PresupuestoDimensionSalida],
    summary="Presupuesto agrupado por dimension",
)
def presupuesto(
    _: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_PRESUPUESTO))
    ],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    dimension: DimensionPresupuesto | None = None,
) -> list[PresupuestoDimensionSalida]:
    """Devuelve **una entrada por dimension, cada una con su propio total**.

    Y no hay ningun total global, que es lo que impide el error de fondo: las
    cuatro descomposiciones describen el mismo dinero, asi que sumarlas daria
    cuatro veces la meta. Una pantalla que quiera el total de la compania elige
    una dimension, que es justo la operacion correcta.
    """
    return AgroPresupuestoService(sesion).listar(periodo, dimension)


@router.get(
    "/presupuesto/cuadre",
    response_model=CuadrePresupuestoSalida,
    summary="Cuadran las cuatro dimensiones entre si?",
)
def cuadre(
    _: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_PRESUPUESTO))
    ],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
) -> CuadrePresupuestoSalida:
    """Compara los cuatro totales y publica la diferencia. No la corrige."""
    return AgroPresupuestoService(sesion).cuadre_salida(periodo)


@router.put("/presupuesto", response_model=PresupuestoAgroSalida, summary="Fijar una meta")
def guardar_presupuesto(
    datos: PresupuestoAgroEntrada, usuario: AnalistaDep, sesion: SesionDep
) -> PresupuestoAgroSalida:
    return AgroPresupuestoService(sesion).guardar(
        codigo_periodo=datos.periodo,
        dimension=datos.dimension,
        clave=datos.clave,
        monto=datos.monto,
        kilos=datos.kilos,
        motivo=datos.motivo,
        usuario=usuario,
    )


@router.delete("/presupuesto", status_code=204, summary="Eliminar una meta")
def eliminar_presupuesto(
    usuario: AnalistaDep,
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    dimension: DimensionPresupuesto = DimensionPresupuesto.CENTRO_OPERACION,
    clave: str = "",
    motivo: str = "Meta eliminada desde SIGREP",
) -> None:
    AgroPresupuestoService(sesion).eliminar(
        codigo_periodo=periodo,
        dimension=dimension,
        clave=clave,
        motivo=motivo,
        usuario=usuario,
    )


@router.post(
    "/presupuesto/carga-masiva",
    response_model=ResultadoCargaAgro,
    summary="Carga masiva del presupuesto",
)
async def carga_masiva(
    usuario: AnalistaDep,
    sesion: SesionDep,
    archivo: Annotated[UploadFile, File(description="Archivo .xlsx o .csv")],
    periodo: Annotated[str, Form(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")],
    motivo: Annotated[str, Form(min_length=5, max_length=400)] = "Carga masiva de presupuesto",
) -> ResultadoCargaAgro:
    """El archivo trae una columna `dimension` por fila: las cuatro en una carga."""
    contenido = await leer_subida(
        archivo,
        extensiones=EXTENSIONES_CARGA,
        max_bytes=MAX_BYTES_CARGA,
        max_descomprimido=MAX_DESCOMPRIMIDO_CARGA,
    )
    return AgroPresupuestoService(sesion).cargar_masivo(
        contenido,
        archivo.filename or "presupuesto.xlsx",
        codigo_periodo=periodo,
        motivo=motivo,
        usuario=usuario,
    )


@router.get(
    "/presupuesto/historial",
    response_model=list[HistorialAgroSalida],
    summary="Historial de cambios",
)
def historial(
    _: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_PRESUPUESTO))
    ],
    sesion: SesionDep,
    periodo: str | None = None,
    dimension: DimensionPresupuesto | None = None,
) -> list[HistorialAgroSalida]:
    return AgroPresupuestoService(sesion).historial(periodo, dimension)


# ── Catalogo ──────────────────────────────────────────────────────────────────


@router.get(
    "/dimensiones",
    response_model=list[MiembroDimensionSalida],
    summary="Miembros de una dimension",
)
def dimensiones(
    _: Annotated[
        Usuario,
        Depends(
            exigir_alguna_consulta_agro(
                PERMISO_AGRO_CONSULTAR_PRESUPUESTO,
                PERMISO_AGRO_CONSULTAR_RESUMEN,
                PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS,
                PERMISO_AGRO_CONSULTAR_COSTOS_MARGEN,
                PERMISO_AGRO_CONSULTAR_CUBO_COMERCIAL,
                PERMISO_AGRO_CONSULTAR_CRUCE_COMERCIAL,
                PERMISO_AGRO_CONSULTAR_VENTA_DIARIA,
                PERMISO_AGRO_CONSULTAR_INTELIGENCIA_COMERCIAL,
                PERMISO_AGRO_CONSULTAR_INTELIGENCIA_GERENCIAL,
                PERMISO_AGRO_CONSULTAR_TAT,
                PERMISO_AGRO_CONSULTAR_VENTAS_MONTERIA,
                PERMISO_AGRO_CONSULTAR_OBSEQUIOS,
            )
        ),
    ],
    sesion: SesionDep,
    tipo: TipoDimension,
) -> list[MiembroDimensionSalida]:
    """Los miembros que existen en una dimension, para poder elegir uno.

    Lo consume la pantalla de presupuesto: fijar una meta a mano exige saber a
    quien, y la clave es la del origen —la cedula del vendedor, el `CO_Id` del
    centro—, no algo que se pueda teclear de memoria. Sin esta lista, la unica
    forma de capturar el presupuesto era subir un archivo.

    Tambien alimenta los filtros de tipo de item, especie y tipo comercial de
    la barra de reportes, por eso basta con cualquier permiso de consulta de
    Agropecuaria y no solo el de presupuesto.

    **El catalogo lo crea la ingesta**, no esta ruta. Si viene vacio no es un
    fallo: es que todavia no se ha cargado venta de la que deducirlo.
    """
    return AgroPresupuestoService(sesion).miembros(tipo)


# ── Calendario ────────────────────────────────────────────────────────────────


@router.get("/calendario", response_model=list[CalendarioAgroSalida], summary="Dias por centro")
def calendario(
    _: Annotated[Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_CALENDARIO))],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
) -> list[CalendarioAgroSalida]:
    return AgroCalendarioService(sesion).listar(periodo, hasta)


@router.get(
    "/inteligencia",
    response_model=RespuestaInteligencia,
    summary="Alertas y oportunidades comerciales",
)
def inteligencia(
    _: Annotated[
        Usuario,
        Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_INTELIGENCIA_COMERCIAL)),
    ],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
) -> RespuestaInteligencia:
    """Compara el mes del periodo con el anterior al mismo día de corte.

    Por defecto el corte es el último día con ventas del periodo (o el día de
    hoy si el mes está en curso); `hasta` lo fija explícitamente.
    """
    return InteligenciaComercialService(sesion).analizar(periodo, hasta)


@router.get(
    "/inteligencia-gerencial",
    response_model=RespuestaInteligenciaGerencial,
    summary="Diagnostico, incumplimientos, alertas, pronostico y decisiones",
)
def inteligencia_gerencial(
    usuario: Annotated[
        Usuario,
        Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_INTELIGENCIA_GERENCIAL)),
    ],
    sesion: SesionDep,
    peticion: Request,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    centro: str | None = None,
    tipo_item: str | None = TipoItemQuery,
    especie: str | None = EspecieQuery,
    tipo_comercial: str | None = TipoComercialQuery,
) -> RespuestaInteligenciaGerencial:
    """Las seis preguntas de la gerencia sobre el corte, en una respuesta.

    Siempre en pesos: el margen y la meta son conceptos monetarios. Compone el
    resumen por eje, costos y margen y una historia diaria de quince meses con
    los mismos filtros, y aplica reglas explicitas que la propia respuesta
    publica (`motivos`, `metodo`, `base`).
    """
    validar_filtros_agro(usuario, peticion)
    return InteligenciaGerencialService(sesion).analizar(
        _filtros(periodo, hasta, None, centro, Medida.VALOR, tipo_item, especie, tipo_comercial)
    )


@router.put(
    "/calendario/{codigo_centro}", response_model=CalendarioAgroSalida, summary="Fijar dias"
)
def actualizar_calendario(
    codigo_centro: str,
    datos: CalendarioAgroEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
) -> CalendarioAgroSalida:
    return AgroCalendarioService(sesion).actualizar(
        codigo_centro,
        periodo,
        datos.dias_habiles,
        datos.dias_trabajados,
        usuario_id=usuario.id,
    )


# ── Ingesta ───────────────────────────────────────────────────────────────────


def _ejecutar_ingesta_agro(
    desde: date,
    hasta: date,
    usuario_id: int,
    unidad: UnidadDatos,
) -> None:
    """Ejecuta la corrida fuera del request para no exponerse al timeout HTTP.

    Al terminar, y solo si la venta quedó cargada, toma la foto de costos de
    inventario del último día cargado. Un fallo ahí **no** afecta la corrida:
    la venta vale igual sin la columna complementaria, y el motivo queda en la
    bitácora y en el registro.
    """
    with sesion_ambito(unidad) as sesion:
        usuario = sesion.get(Usuario, usuario_id)
        corrida = AgroIngestaService(sesion).ejecutar(desde, hasta, usuario=usuario)
        if corrida.estado == EstadoCorrida.FALLIDA.value:
            return
        sesion.commit()
        try:
            AgroCostosService(sesion).capturar(min(hasta, date.today()), desde, hasta)
        except Exception:
            sesion.rollback()
            logger.exception("agro_costos_captura_fallida", desde=str(desde), hasta=str(hasta))


@router.post("/ingesta/ejecutar", status_code=202, summary="Cargar desde SIESA")
def ingerir(
    usuario: AnalistaDep,
    desde: date,
    hasta: date,
    unidad: UnidadDep,
    sesion: SesionDep,
    tareas: BackgroundTasks,
) -> dict[str, str]:
    """Acepta la corrida y la ejecuta en segundo plano.

    Reprocesar un rango lo reemplaza; no duplica. La respuesta ya no espera a
    SIESA ni a PostgreSQL, por lo que el proxy no puede cortar una carga válida.
    Si ya hay una corrida `EN_CURSO` responde 409: dos cargas a la vez se pisan
    el catálogo y los borrados, y la segunda termina fallida sin aportar nada.
    """
    AgroIngestaService(sesion).exigir_sin_corrida_en_curso()
    sesion.commit()
    tareas.add_task(_ejecutar_ingesta_agro, desde, hasta, usuario.id, unidad)
    return {"estado": "ACEPTADA", "desde": desde.isoformat(), "hasta": hasta.isoformat()}


@router.get("/ingesta/corridas", response_model=list[CorridaAgroSalida], summary="Corridas")
def corridas(
    _: Annotated[Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_INGESTA))],
    sesion: SesionDep,
    limite: int = 50,
) -> list[CorridaAgroSalida]:
    return AgroIngestaService(sesion).listar_corridas(limite)


@router.get(
    "/ingesta/corridas/{corrida_id}/rechazos",
    response_model=list[RechazoAgroSalida],
    summary="Filas rechazadas y su motivo",
)
def rechazos(usuario: GerenteDep, sesion: SesionDep, corrida_id: int) -> list[RechazoAgroSalida]:
    """Rol restringido: los rechazos llevan valores crudos de filas reales."""
    return AgroIngestaService(sesion).rechazos(corrida_id)


# ── Costos de inventario ──────────────────────────────────────────────────────


@router.get(
    "/costos-inventario/estado",
    response_model=EstadoCostosAgroSalida,
    summary="Última foto de costos de inventario",
)
def estado_costos_inventario(
    _: Annotated[Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_INGESTA))],
    sesion: SesionDep,
) -> EstadoCostosAgroSalida:
    return AgroCostosService(sesion).estado()


@router.post(
    "/costos-inventario/capturar",
    response_model=ResultadoCapturaCostosSalida,
    summary="Capturar la foto de costos de inventario",
)
def capturar_costos_inventario(
    _: AnalistaDep,
    sesion: SesionDep,
    desde: date,
    hasta: date,
    fecha: date | None = None,
) -> ResultadoCapturaCostosSalida:
    """Pide a SIESA el costo promedio y el precio de lista de cada producto
    vendido entre `desde` y `hasta`, valorados a `fecha` (por defecto `hasta`,
    nunca después de hoy). Unos cientos de productos tardan menos de un minuto;
    la petición espera a que termine para devolver el conteo.
    """
    if desde > hasta:
        raise ErrorValidacion("«desde» no puede ser posterior a «hasta».")
    objetivo = min(fecha or hasta, date.today())
    resultado = AgroCostosService(sesion).capturar(objetivo, desde, hasta)
    sesion.commit()
    return resultado


# ── Ítems vendidos por unidad ─────────────────────────────────────────────────


@router.get(
    "/items-por-unidad",
    response_model=list[ItemUnidadSalida],
    summary="Ítems que SIESA mide en unidades y cuáles se tratan por unidad",
)
def items_por_unidad(
    _: Annotated[
        Usuario,
        Depends(
            exigir_alguna_consulta_agro(
                PERMISO_AGRO_CONSULTAR_PRESUPUESTO,
                PERMISO_AGRO_CONSULTAR_RESUMEN,
                PERMISO_AGRO_CONSULTAR_REPORTES_VENTAS,
                PERMISO_AGRO_CONSULTAR_COSTOS_MARGEN,
                PERMISO_AGRO_CONSULTAR_INTELIGENCIA_GERENCIAL,
            )
        ),
    ],
    sesion: SesionDep,
    desde: date | None = None,
    hasta: date | None = None,
) -> list[ItemUnidadSalida]:
    """Candidatos: los que SIESA mueve en una UM distinta de kilos y los ya
    marcados. Con sus unidades y kilos nominales del rango (por defecto los
    últimos 90 días) para ver qué peso por unidad asume SIESA."""
    fin = hasta or date.today()
    inicio = desde or fin - timedelta(days=90)
    if inicio > fin:
        raise ErrorValidacion("«desde» no puede ser posterior a «hasta».")
    return AgroCostosService(sesion).items_por_unidad(inicio, fin)


@router.put(
    "/items-por-unidad/{clave}",
    response_model=ItemUnidadSalida,
    summary="Marcar o desmarcar un ítem como vendido por unidad",
)
def marcar_item_por_unidad(
    clave: str, datos: ItemUnidadEntrada, _: AnalistaDep, sesion: SesionDep
) -> ItemUnidadSalida:
    """Un ítem marcado aporta cero a la medida Kilos y publica precio y costo
    por unidad en Costos y margen e Inteligencia gerencial."""
    salida = AgroCostosService(sesion).marcar_por_unidad(clave, datos.vendido_por_unidad)
    sesion.commit()
    return salida


# ── Presupuesto mensual configurable ──────────────────────────────────────────
#
# Es un módulo **distinto** del presupuesto por dimensiones. Aquí hay cuatro
# bloques independientes —commercial, agro_distribucion, servicio, nacional— y
# el total mensual **es la suma de los cuatro**. En el presupuesto por
# dimensiones las cuatro descomposiciones describen el mismo dinero y no se
# suman; aquí cada bloque es una meta distinta y se suman.


@router.get(
    "/presupuesto-mensual",
    response_model=ResumenPresupuestoMensualSalida,
    summary="Presupuesto mensual: los cuatro bloques y el total",
)
def presupuesto_mensual_resumen(
    _: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_PRESUPUESTO))
    ],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
) -> ResumenPresupuestoMensualSalida:
    """Devuelve los cuatro bloques con sus totales y el total mensual sumado.

    A diferencia del presupuesto por dimensiones, aquí el total **es la suma de
    los cuatro bloques**, porque cada bloque es una meta independiente.
    """
    return AgroPresupuestoMensualService(sesion).resumen(periodo)


@router.put(
    "/presupuesto-mensual/ejecutivo",
    response_model=ResumenEjecutivoPresupuestoSalida,
    summary="Capturar importes del presupuesto ejecutivo mensual",
)
def presupuesto_mensual_guardar_ejecutivo(
    datos: PresupuestoEjecutivoMensualEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
) -> ResumenEjecutivoPresupuestoSalida:
    """Guarda el resumen directamente, sin requerir un catálogo de ingesta."""
    return AgroPresupuestoMensualService(sesion).guardar_resumen_ejecutivo(
        periodo, datos, usuario=usuario
    )


@router.get(
    "/presupuesto-mensual/mapeos",
    response_model=list[MapeoMensualSalida],
    summary="Asignaciones configurables por bloque",
)
def presupuesto_mensual_mapeos(
    _: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_PRESUPUESTO))
    ],
    sesion: SesionDep,
    bloque: str | None = None,
) -> list[MapeoMensualSalida]:
    """Lista las asignaciones de bloque → vendedor / cliente / categoría."""
    return AgroPresupuestoMensualService(sesion).listar_mapeos(bloque)


@router.put(
    "/presupuesto-mensual/mapeos",
    response_model=MapeoMensualSalida,
    summary="Crear o actualizar una asignación de bloque",
)
def presupuesto_mensual_guardar_mapeo(
    datos: MapeoMensualEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
    mapeo_id: int | None = None,
) -> MapeoMensualSalida:
    """Crea una asignación nueva o actualiza una existente si `mapeo_id` se envía."""
    return AgroPresupuestoMensualService(sesion).guardar_mapeo(datos, mapeo_id=mapeo_id)


@router.put(
    "/presupuesto-mensual/detalle",
    response_model=DetalleMensualSalida,
    summary="Fijar una fila de presupuesto mensual de un bloque",
)
def presupuesto_mensual_guardar_detalle(
    datos: DetalleMensualEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
) -> DetalleMensualSalida:
    """Crea o actualiza una fila de presupuesto de commercial, agro_distribucion o nacional.

    El bloque de servicio no se captura aquí: tiene su propio endpoint porque es
    un solo valor mensual sin descomposición.
    """
    return AgroPresupuestoMensualService(sesion).guardar_detalle(periodo, datos, usuario=usuario)


@router.get(
    "/presupuesto-mensual/servicio",
    response_model=ServicioMensualSalida,
    summary="Presupuesto mensual del bloque de servicio",
)
def presupuesto_mensual_servicio(
    _: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_PRESUPUESTO))
    ],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
) -> ServicioMensualSalida:
    """Lee el valor mensual del bloque de servicio."""
    return AgroPresupuestoMensualService(sesion).obtener_servicio(periodo)


@router.put(
    "/presupuesto-mensual/servicio",
    response_model=ServicioMensualSalida,
    summary="Fijar el presupuesto mensual del bloque de servicio",
)
def presupuesto_mensual_guardar_servicio(
    datos: ServicioMensualEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
) -> ServicioMensualSalida:
    """Fija el valor mensual del bloque de servicio: un solo importe por período."""
    return AgroPresupuestoMensualService(sesion).guardar_servicio(periodo, datos, usuario=usuario)


# ── Importación configurable del Excel comercial ─────────────────────────────
#
# El libro anual de agropecuaria trae una hoja `RESUMEN (MES)` con los canales
# como filas (`SUPER MAYORISTA`, `MAYORISTA`, `TAT`, `Call Center`…) y los meses
# `ENE..DIC` como columnas. La importación lee el valor del mes elegido **tal
# cual está almacenado** (sin escalar por 1 000) y lo vuelca en el bloque
# **commercial** del presupuesto mensual, mapeando cada canal a vendedor, cliente
# y categoría A–F mediante la configuración de canales. Los canales sin mapeo
# se rechazan con su motivo.


@router.get(
    "/presupuesto-mensual/canales/mapeos",
    response_model=list[CanalMapeoMensualSalida],
    summary="Mapeos de canal del Excel comercial",
)
def presupuesto_mensual_canales_mapeos(
    _: Annotated[
        Usuario, Depends(exigir_permiso_consulta_agro(PERMISO_AGRO_CONSULTAR_PRESUPUESTO))
    ],
    sesion: SesionDep,
) -> list[CanalMapeoMensualSalida]:
    """Lista los mapeos de canal del Excel → vendedor / cliente / categoría A–F."""
    return AgroPresupuestoMensualService(sesion).listar_canales_mapeos()


@router.put(
    "/presupuesto-mensual/canales/mapeos",
    response_model=CanalMapeoMensualSalida,
    summary="Crear o actualizar un mapeo de canal",
)
def presupuesto_mensual_guardar_canal_mapeo(
    datos: CanalMapeoMensualEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
    mapeo_id: int | None = None,
) -> CanalMapeoMensualSalida:
    """Crea un mapeo de canal nuevo o actualiza uno existente si `mapeo_id` se envía.

    El canal se normaliza (mayúsculas, sin tildes, espacios colapsados) y es
    único: la restricción de la tabla lo garantiza y se traduce a 409 por el
    manejador global. Los tres campos —vendedor, cliente y categoría— son
    obligatorios, porque la importación escribe filas del bloque comercial.
    """
    return AgroPresupuestoMensualService(sesion).guardar_canal_mapeo(datos, mapeo_id=mapeo_id)


@router.post(
    "/presupuesto-mensual/importar-comercial",
    response_model=ResultadoImportacionComercial,
    summary="Importar el Excel anual al bloque comercial",
)
async def presupuesto_mensual_importar_comercial(
    usuario: AnalistaDep,
    sesion: SesionDep,
    archivo: Annotated[UploadFile, File(description="Archivo .xlsx del presupuesto anual")],
    periodo: Annotated[str, Form(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")],
    motivo: Annotated[str, Form(min_length=5, max_length=400)] = "Importación del Excel comercial",
) -> ResultadoImportacionComercial:
    """Importa el libro anual al bloque **commercial** del período.

    Lee la hoja `RESUMEN (MES)`, toma el valor del mes del período **tal cual
    está almacenado** (sin escalar por 1 000) y, por cada canal del Excel, lo
    vuelca en una fila de detalle del bloque comercial usando el mapeo
    configurado. Los canales sin mapeo se rechazan con su motivo: no se adivina
    un destino. Reusa los mismos topes de subida, la misma autenticación y el
    mismo bloqueo de período cerrado que el resto del presupuesto mensual.
    """
    contenido = await leer_subida(
        archivo,
        extensiones=EXTENSIONES_CARGA,
        max_bytes=MAX_BYTES_CARGA,
        max_descomprimido=MAX_DESCOMPRIMIDO_CARGA,
    )
    return AgroPresupuestoMensualService(sesion).importar_comercial(
        contenido,
        archivo.filename or "presupuesto.xlsx",
        codigo_periodo=periodo,
        motivo=motivo,
        usuario=usuario,
    )
