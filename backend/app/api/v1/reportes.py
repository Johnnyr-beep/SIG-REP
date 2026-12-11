"""Endpoints de reportes — el núcleo (`docs/API.md`, sección Reportes).

Todos comparten los mismos filtros y todos devuelven `parametros_calculo`, para
que la pantalla pueda mostrar de dónde sale cada número (§4.2).

El alcance por punto de venta se aplica **aquí**, en la frontera: el servicio
recibe la lista de puntos permitidos y no vuelve a preguntarse quién consulta.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import select

from app.api.v1 import AnalistaDep, LecturaDep
from app.application.services import exportacion_service
from app.application.services.canales_facturados_service import ventas_facturadas_por_canal
from app.application.services.costos_carnes_service import UltimoCostoCarnesService
from app.application.services.inteligencia_gerencial_carnes_service import (
    InteligenciaGerencialCarnesService,
)
from app.application.services.precios_pdv_service import RespuestaPreciosPdv, armar_respuesta
from app.application.services.reportes_service import FiltrosReporte, ReportesService
from app.application.services.tpv_service import RespuestaTpv, resumir_tpv
from app.core.config import obtener_settings
from app.core.deps import (
    PERMISO_CONSULTAR_CLIENTES,
    PERMISO_CONSULTAR_COSTOS,
    PERMISO_CONSULTAR_CUMPLIMIENTO,
    PERMISO_CONSULTAR_INTELIGENCIA_GERENCIAL,
    PERMISO_CONSULTAR_PRECIOS_PDV,
    PERMISO_CONSULTAR_TABLERO,
    PERMISO_CONSULTAR_TPV,
    PERMISO_CONSULTAR_VENTA_DIARIA,
    PERMISO_COSTO_POR_CATEGORIA,
    PERMISO_COSTO_POR_GRUPO,
    PERMISO_COSTO_POR_PDV,
    PERMISO_COSTO_POR_PRODUCTO,
    PERMISO_DESCARGAR_CLIENTES,
    PERMISO_DESCARGAR_CUMPLIMIENTO,
    PERMISO_DESCARGAR_TABLERO,
    PERMISO_DESCARGAR_VENTA_DIARIA,
    PERMISO_DESCARGAR_VENTA_DIARIA_ASADERO,
    PERMISO_FILTRAR_CATEGORIA,
    PERMISO_FILTRAR_GRUPO,
    PERMISO_FILTRAR_MEDIDA,
    PERMISO_FILTRAR_PDV,
    PERMISO_FILTRAR_PERIODO,
    SesionDep,
    UnidadDep,
    alcance_puntos_venta,
    exigir_permiso_consulta,
    exigir_permiso_descarga,
    exigir_venta_diaria_asadero,
)
from app.core.errors import ErrorAutorizacion, ErrorValidacion
from app.domain.enums import AgrupacionClientes, Medida
from app.infrastructure.fuentes.precios_pdv import FuentePreciosPdv
from app.infrastructure.fuentes.tpv import consultar_registros_tpv
from app.infrastructure.models.organizacion import PuntoVenta
from app.infrastructure.models.usuario import Usuario
from app.schemas.inteligencia_gerencial import RespuestaInteligenciaGerencial
from app.schemas.reportes import (
    EstadoUltimoCostoSalida,
    RespuestaCanalesFacturados,
    RespuestaClientes,
    RespuestaCostos,
    RespuestaCumplimiento,
    RespuestaTablero,
    RespuestaVentaDiaria,
    ResultadoUltimoCostoSalida,
)

router = APIRouter(prefix="/reportes", tags=["Reportes"])

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

PeriodoQuery = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", examples=["2026-08"])

#: `punto_venta` admite **varios códigos separados por coma**. Es el mismo
#: control de la misma barra de filtros en las cuatro pantallas, así que se
#: declara una vez y se reutiliza: que un reporte lo entendiera distinto que
#: otro sería exactamente la incoherencia que este parámetro viene a evitar.
PuntoVentaQuery = Query(
    default=None,
    description=(
        "Código C.O., o **varios separados por coma** (`402,405,603`). "
        "Estrecha el reporte; nunca amplía el alcance de quien consulta."
    ),
    examples=["405", "402,405,603"],
)

DesdeQuery = Query(
    default=None,
    description=(
        "Solo en venta diaria: primer día del rango. Sin él manda `periodo` y "
        "el reporte va del día 1 a la fecha de corte, como siempre."
    ),
    examples=["2026-07-25"],
)


def _puntos_venta(valor: str | None) -> tuple[str, ...] | None:
    """`"402, 405,,603"` → `("402", "405", "603")`.

    Tres decisiones pequeñas y deliberadas:

    - **Los vacíos se descartan.** `?punto_venta=` y `?punto_venta=,,` se
      comportan como no enviar el filtro, que es lo que hacían antes de admitir
      la lista: una barra de filtros que se vacía no puede acabar pidiendo el
      punto de venta de código «».
    - **Se quitan los repetidos** conservando el orden. Pedir `402,402` no es
      pedir MALAMBO dos veces.
    - **No se valida que los códigos existan.** Un código inventado
      sencillamente no casa con ninguna fila, igual que hoy. Fallar aquí
      convertiría el filtro en un validador de catálogo y le diría, a quien no
      tiene alcance sobre un punto, si ese punto existe o no.
    """
    if not valor:
        return None
    codigos = list(dict.fromkeys(parte.strip() for parte in valor.split(",") if parte.strip()))
    return tuple(codigos) or None


def _filtros(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_TABLERO))],
    periodo: str,
    hasta: date | None,
    grupo: str | None,
    punto_venta: str | None,
    categoria: str | None,
    medida: Medida,
    desde: date | None = None,
    categoria_forzada: bool = False,
) -> FiltrosReporte:
    permisos_granulares = usuario.rol == "CONSULTA" and bool(usuario.permisos)
    permisos_filtros = (
        (grupo, PERMISO_FILTRAR_GRUPO, "grupo"),
        (punto_venta, PERMISO_FILTRAR_PDV, "punto de venta"),
        (
            None if categoria_forzada else categoria,
            PERMISO_FILTRAR_CATEGORIA,
            "categoría",
        ),
        (hasta or desde, PERMISO_FILTRAR_PERIODO, "período o fecha de corte"),
        (medida is Medida.KILOS, PERMISO_FILTRAR_MEDIDA, "medida"),
    )
    if permisos_granulares:
        for valor, permiso, etiqueta in permisos_filtros:
            if valor and not usuario.tiene_permiso(permiso):
                raise ErrorAutorizacion(f"No tiene permiso para filtrar por {etiqueta}.")
    return FiltrosReporte(
        periodo=periodo,
        hasta=hasta,
        grupo=grupo,
        puntos_venta=_puntos_venta(punto_venta),
        categoria=categoria,
        medida=medida,
        alcance=alcance_puntos_venta(usuario),
        desde=desde,
    )


@router.get("/tablero", response_model=RespuestaTablero, summary="Tablero gerencial")
def tablero(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_TABLERO))],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    categoria: str | None = None,
    medida: Medida = Medida.VALOR,
) -> RespuestaTablero:
    """RBAC: cualquier rol autenticado; JEFE_PDV solo ve sus puntos."""
    return ReportesService(sesion).tablero(
        _filtros(usuario, periodo, hasta, grupo, punto_venta, categoria, medida)
    )


@router.get(
    "/cumplimiento", response_model=RespuestaCumplimiento, summary="Cumplimiento por punto de venta"
)
def cumplimiento(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_CUMPLIMIENTO))],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    categoria: str | None = None,
    medida: Medida = Medida.VALOR,
) -> RespuestaCumplimiento:
    """RBAC: cualquier rol autenticado; JEFE_PDV solo ve sus puntos."""
    return ReportesService(sesion).cumplimiento(
        _filtros(usuario, periodo, hasta, grupo, punto_venta, categoria, medida)
    )


@router.get("/costos", response_model=RespuestaCostos, summary="Costos y margen")
def costos(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_COSTOS))],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    categoria: str | None = None,
) -> RespuestaCostos:
    """RBAC: cualquier rol autenticado; JEFE_PDV solo ve sus puntos."""
    respuesta = ReportesService(sesion).costos(
        _filtros(usuario, periodo, hasta, grupo, punto_venta, categoria, Medida.VALOR)
    )
    permisos_granulares = usuario.rol == "CONSULTA" and bool(usuario.permisos)
    if permisos_granulares and not usuario.tiene_permiso(PERMISO_COSTO_POR_GRUPO):
        respuesta.grupos = []
    if permisos_granulares and not usuario.tiene_permiso(PERMISO_COSTO_POR_PDV):
        respuesta.puntos_venta = []
    if permisos_granulares and not usuario.tiene_permiso(PERMISO_COSTO_POR_CATEGORIA):
        respuesta.categorias = []
    if permisos_granulares and not usuario.tiene_permiso(PERMISO_COSTO_POR_PRODUCTO):
        respuesta.productos = []
    return respuesta


@router.get(
    "/costos/ultimo-costo/estado",
    response_model=EstadoUltimoCostoSalida,
    summary="Estado del último costo de ingreso",
)
def estado_ultimo_costo(
    _: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_COSTOS))],
    sesion: SesionDep,
) -> EstadoUltimoCostoSalida:
    return UltimoCostoCarnesService(sesion).estado()


@router.post(
    "/costos/ultimo-costo/actualizar",
    response_model=ResultadoUltimoCostoSalida,
    summary="Actualizar el último costo de ingreso desde el kardex",
)
def actualizar_ultimo_costo(
    _: AnalistaDep,
    sesion: SesionDep,
    desde: date,
    hasta: date,
) -> ResultadoUltimoCostoSalida:
    """Lee el kardex de SIESA (entradas `EIN`, `EXC`, `EAC` de las compañías de
    carnes) desde un mes antes de `desde` y guarda, por punto de venta y
    referencia vendidos en el rango, la entrada más reciente. Tarda unos
    segundos por mes; la petición espera a que termine para devolver el conteo.
    También se ejecuta sola al terminar cada corrida de ingesta.
    """
    if desde > hasta:
        raise ErrorValidacion("«desde» no puede ser posterior a «hasta».")
    if (hasta - desde).days > 92:
        raise ErrorValidacion("El rango no puede superar 92 días.")
    resultado = UltimoCostoCarnesService(sesion).actualizar(desde, hasta)
    sesion.commit()
    return resultado


@router.get(
    "/inteligencia-gerencial",
    response_model=RespuestaInteligenciaGerencial,
    summary="Diagnostico, incumplimientos, alertas, pronostico y decisiones",
)
def inteligencia_gerencial(
    usuario: Annotated[
        Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_INTELIGENCIA_GERENCIAL))
    ],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    categoria: str | None = None,
) -> RespuestaInteligenciaGerencial:
    """Las seis preguntas de la gerencia sobre el corte, en una respuesta.

    Siempre en pesos. Compone el tablero, el cumplimiento, los costos y los
    clientes con el mismo perimetro (grupo, puntos, categoria y alcance del
    usuario) mas una historia diaria de quince meses, y aplica reglas
    explicitas que la propia respuesta publica (`motivos`, `metodo`, `base`).
    """
    return InteligenciaGerencialCarnesService(sesion).analizar(
        _filtros(usuario, periodo, hasta, grupo, punto_venta, categoria, Medida.VALOR)
    )


@router.get("/costos/tpv", response_model=RespuestaTpv, summary="Acumulación y cierre de TPV")
def costos_tpv(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_COSTOS))],
    # Permiso propio: ver el costo por punto de venta no implica ver los
    # cierres de caja, y una cuenta de consulta puede recibir uno sin el otro.
    _permiso_tpv: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_TPV))],
    sesion: SesionDep,
    unidad: UnidadDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    punto_venta: str | None = PuntoVentaQuery,
) -> RespuestaTpv:
    filtros = _filtros(usuario, periodo, hasta, None, punto_venta, None, Medida.VALOR)
    hoy = date.today()
    if (
        periodo != hoy.strftime("%Y-%m")
        and usuario.rol == "CONSULTA"
        and usuario.permisos
        and not usuario.tiene_permiso(PERMISO_FILTRAR_PERIODO)
    ):
        raise ErrorAutorizacion("No tiene permiso para filtrar por período.")
    inicio = date.fromisoformat(f"{periodo}-01")
    fin_mes = inicio.replace(day=monthrange(inicio.year, inicio.month)[1])
    corte = hasta or min(hoy, fin_mes)
    if not inicio <= corte <= min(hoy, fin_mes):
        raise ErrorValidacion("El corte de TPV debe pertenecer al período y no ser futuro.")

    consulta = select(PuntoVenta.codigo_co, PuntoVenta.nombre)
    if filtros.alcance is not None:
        consulta = consulta.where(PuntoVenta.id.in_(filtros.alcance))
    if filtros.puntos_venta is not None:
        consulta = consulta.where(PuntoVenta.codigo_co.in_(filtros.puntos_venta))
    nombres = dict(sesion.execute(consulta).tuples().all())
    registros = (
        consultar_registros_tpv(obtener_settings(), unidad, inicio, corte) if nombres else []
    )
    return resumir_tpv(registros, nombres, inicio, corte)


@router.get(
    "/precios-pdv",
    response_model=RespuestaPreciosPdv,
    summary="Lista de precios por punto de venta",
)
def precios_pdv(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_PRECIOS_PDV))],
    sesion: SesionDep,
    punto_venta: str | None = PuntoVentaQuery,
) -> RespuestaPreciosPdv:
    """Precio vigente de cada ítem en cada lista (caja o punto) de Carnes.

    RBAC: JEFE_PDV solo ve las columnas de sus puntos; `punto_venta` estrecha
    a las columnas pedidas y nunca amplía el alcance.
    """
    permisos_granulares = usuario.rol == "CONSULTA" and bool(usuario.permisos)
    if permisos_granulares and punto_venta and not usuario.tiene_permiso(PERMISO_FILTRAR_PDV):
        raise ErrorAutorizacion("No tiene permiso para filtrar por punto de venta.")
    alcance_ids = alcance_puntos_venta(usuario)
    consulta = select(PuntoVenta.codigo_co, PuntoVenta.nombre)
    nombres = dict(sesion.execute(consulta).tuples().all())
    alcance: set[str] | None = None
    if alcance_ids is not None:
        alcance = set(
            sesion.execute(
                select(PuntoVenta.codigo_co).where(PuntoVenta.id.in_(alcance_ids))
            ).scalars()
        )
    fuente = FuentePreciosPdv()
    try:
        items, columnas = fuente.obtener()
    finally:
        fuente.cerrar()
    return armar_respuesta(
        items,
        columnas,
        nombres,
        alcance=alcance,
        puntos_pedidos=_puntos_venta(punto_venta),
    )


@router.get("/venta-diaria", response_model=RespuestaVentaDiaria, summary="Venta día por día")
def venta_diaria(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_VENTA_DIARIA))],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = DesdeQuery,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    categoria: str | None = None,
    medida: Medida = Medida.VALOR,
) -> RespuestaVentaDiaria:
    """RBAC: cualquier rol autenticado; JEFE_PDV solo ve sus puntos.

    Con `desde`, `hasta` deja de ser la fecha de corte del mes y pasa a ser el
    último día del rango; sin él, todo se comporta como siempre. El rango se
    valida en el servicio —invertido o desmedido se rechazan con su motivo—
    porque es una regla del reporte y no de la frontera HTTP: la misma regla
    tiene que valer cuando el rango llega por la exportación.
    """
    return ReportesService(sesion).venta_diaria(
        _filtros(usuario, periodo, hasta, grupo, punto_venta, categoria, medida, desde)
    )


@router.get(
    "/venta-diaria-asadero",
    response_model=RespuestaVentaDiaria,
    summary="Venta diaria de Asadero",
)
def venta_diaria_asadero(
    usuario: Annotated[Usuario, Depends(exigir_venta_diaria_asadero)],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = DesdeQuery,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    medida: Medida = Medida.VALOR,
) -> RespuestaVentaDiaria:
    return ReportesService(sesion).venta_diaria(
        _filtros(
            usuario,
            periodo,
            hasta,
            grupo,
            punto_venta,
            "ASADERO",
            medida,
            desde,
            categoria_forzada=True,
        )
    )


@router.get(
    "/venta-diaria-asadero/exportar",
    summary="Exportar venta diaria de Asadero a Excel",
    response_class=Response,
    responses={200: {"content": {TIPO_XLSX: {}}, "description": "Libro .xlsx"}},
)
def exportar_venta_diaria_asadero(
    usuario: Annotated[Usuario, Depends(exigir_venta_diaria_asadero)],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = DesdeQuery,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    medida: Medida = Medida.VALOR,
) -> Response:
    exigir_permiso_descarga(PERMISO_DESCARGAR_VENTA_DIARIA_ASADERO)(usuario)
    filtros = _filtros(
        usuario,
        periodo,
        hasta,
        grupo,
        punto_venta,
        "ASADERO",
        medida,
        desde,
        categoria_forzada=True,
    )
    contenido = exportacion_service.exportar_venta_diaria(
        ReportesService(sesion).venta_diaria(filtros)
    )
    return Response(
        content=contenido,
        media_type=TIPO_XLSX,
        headers={
            "Content-Disposition": (
                f'attachment; filename="sigrep-venta-diaria-asadero-{periodo}.xlsx"'
            )
        },
    )


@router.get("/clientes", response_model=RespuestaClientes, summary="Clientes y vendedores")
def clientes(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_CLIENTES))],
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    categoria: str | None = None,
    por: AgrupacionClientes = AgrupacionClientes.CLIENTE,
) -> RespuestaClientes:
    """RBAC: cualquier rol autenticado; JEFE_PDV solo ve sus puntos."""
    return ReportesService(sesion).clientes(
        _filtros(usuario, periodo, hasta, grupo, punto_venta, categoria, Medida.VALOR), por
    )


@router.get(
    "/clientes/canales-facturados",
    response_model=RespuestaCanalesFacturados,
    summary="Ventas facturadas por canal",
)
def canales_facturados(
    usuario: Annotated[Usuario, Depends(exigir_permiso_consulta(PERMISO_CONSULTAR_CLIENTES))],
    unidad: UnidadDep,
    periodo: str = PeriodoQuery,
) -> RespuestaCanalesFacturados:
    """Consulta el mes completo; la fuente facturada no admite corte ni PDV."""
    if alcance_puntos_venta(usuario) is not None:
        raise ErrorAutorizacion(
            "El reporte facturado por canal no admite alcance por punto de venta: "
            "la fuente no identifica el punto de venta POS."
        )
    settings = obtener_settings()
    return ventas_facturadas_por_canal(
        periodo,
        settings.companias_siesa_de(unidad),
        settings=settings,
    )


@router.get(
    "/{reporte}/exportar",
    summary="Exportar un reporte a Excel",
    response_class=Response,
    responses={200: {"content": {TIPO_XLSX: {}}, "description": "Libro .xlsx"}},
)
def exportar(
    reporte: Annotated[str, "tablero | cumplimiento | venta-diaria | clientes"],
    usuario: LecturaDep,
    sesion: SesionDep,
    periodo: str = PeriodoQuery,
    hasta: date | None = None,
    desde: date | None = DesdeQuery,
    grupo: str | None = None,
    punto_venta: str | None = PuntoVentaQuery,
    categoria: str | None = None,
    medida: Medida = Medida.VALOR,
    por: AgrupacionClientes = AgrupacionClientes.CLIENTE,
) -> Response:
    """RBAC: cualquier rol autenticado; JEFE_PDV solo ve sus puntos.

    Exporta **lo mismo que muestra la pantalla**, con los mismos filtros y a
    partir de la misma respuesta ya calculada. `desde` incluido: exportar un
    rango que la pantalla no puede exportar sería otra manera de tener dos
    verdades.
    """
    from app.core.errors import ErrorNoEncontrado

    permisos_descarga = {
        "tablero": PERMISO_DESCARGAR_TABLERO,
        "cumplimiento": PERMISO_DESCARGAR_CUMPLIMIENTO,
        "venta-diaria": PERMISO_DESCARGAR_VENTA_DIARIA,
        "clientes": PERMISO_DESCARGAR_CLIENTES,
    }
    permiso_descarga = permisos_descarga.get(reporte)
    if permiso_descarga is None:
        raise ErrorNoEncontrado(f"No existe el reporte {reporte!r}.")
    exigir_permiso_descarga(permiso_descarga)(usuario)

    filtros = _filtros(usuario, periodo, hasta, grupo, punto_venta, categoria, medida, desde)
    servicio = ReportesService(sesion)

    if reporte == "tablero":
        contenido = exportacion_service.exportar_tablero(servicio.tablero(filtros))
    elif reporte == "cumplimiento":
        contenido = exportacion_service.exportar_cumplimiento(servicio.cumplimiento(filtros))
    elif reporte == "venta-diaria":
        contenido = exportacion_service.exportar_venta_diaria(servicio.venta_diaria(filtros))
    elif reporte == "clientes":
        contenido = exportacion_service.exportar_clientes(servicio.clientes(filtros, por))
    nombre = f"sigrep-{reporte}-{periodo}.xlsx"
    return Response(
        content=contenido,
        media_type=TIPO_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )
