"""Endpoints de la unidad Transantacruz — facturación de transporte.

Prefijo propio, servicio propio y tablas propias (`tsc_*`), como Agropecuaria
y el tablero financiero. El aislamiento por compañía lo hace la conexión:
`SesionDep` resuelve la base de la unidad del token, y además cada endpoint
comprueba que esa unidad sea `transantacruz` para que un token de otra
instancia reciba un 403 claro y no una tabla inexistente.

RBAC: cualquier rol autenticado consulta; parametrizan (meta, placas,
ingesta) ADMIN, GERENTE y ANALISTA; los rechazos de una corrida, que llevan
valores crudos del archivo, los ve GERENTE (y ADMIN).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Query, UploadFile

from app.api.v1 import AnalistaDep, GerenteDep, LecturaDep
from app.application.services.tsc_ingesta_service import TscIngestaService
from app.application.services.tsc_reportes_service import TscReportesService
from app.core.deps import SesionDep, UnidadDep, leer_subida
from app.core.errors import ErrorAutorizacion
from app.schemas.transantacruz import (
    AsignacionRemesaEntrada,
    CorridaTscSalida,
    ParametrosAnioEntrada,
    ParametrosAnioSalida,
    RechazoTscSalida,
    RemesaSinPlacaSalida,
    RespuestaClientesTsc,
    RespuestaControlTsc,
    RespuestaDashboardTsc,
    RespuestaFacturasTsc,
    RespuestaRemesasFacturaTsc,
    RespuestaVehiculosTsc,
    ResultadoImportacionPlacasSalida,
    VehiculoEntrada,
    VehiculoSalida,
)

router = APIRouter(prefix="/transantacruz", tags=["Transantacruz"])

#: La exportación anual de Avansat pesa menos de 2 MB; 30 MB cubre varios años.
MAX_BYTES_ARCHIVO = 30 * 1024 * 1024
MAX_DESCOMPRIMIDO_ARCHIVO = 400 * 1024 * 1024
EXTENSIONES_ARCHIVO = (".xlsx", ".xlsm")

AnioQuery = Query(ge=2020, le=2100, description="Año calendario del informe")


def _exigir_transantacruz(unidad: str) -> None:
    if unidad != "transantacruz":
        raise ErrorAutorizacion("Este módulo está disponible solo en la instancia Transantacruz.")


def _anio_por_defecto(anio: int | None) -> int:
    return anio or date.today().year


# ── Parámetros ────────────────────────────────────────────────────────────────


@router.get("/parametros", response_model=ParametrosAnioSalida, summary="Meta y supuestos del año")
def parametros(
    _: LecturaDep, sesion: SesionDep, unidad: UnidadDep, anio: int | None = AnioQuery
) -> ParametrosAnioSalida:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).parametros(_anio_por_defecto(anio))


@router.put("/parametros", response_model=ParametrosAnioSalida, summary="Fijar la meta del año")
def guardar_parametros(
    datos: ParametrosAnioEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
    unidad: UnidadDep,
    anio: int | None = AnioQuery,
) -> ParametrosAnioSalida:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).guardar_parametros(_anio_por_defecto(anio), datos, usuario)


# ── Reportes ──────────────────────────────────────────────────────────────────


@router.get("/dashboard", response_model=RespuestaDashboardTsc, summary="Dashboard de facturación")
def dashboard(
    _: LecturaDep, sesion: SesionDep, unidad: UnidadDep, anio: int | None = AnioQuery
) -> RespuestaDashboardTsc:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).dashboard(_anio_por_defecto(anio))


@router.get("/clientes", response_model=RespuestaClientesTsc, summary="Facturación por cliente")
def clientes(
    _: LecturaDep, sesion: SesionDep, unidad: UnidadDep, anio: int | None = AnioQuery
) -> RespuestaClientesTsc:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).clientes(_anio_por_defecto(anio))


@router.get(
    "/vehiculos/facturacion", response_model=RespuestaVehiculosTsc, summary="Facturación por placa"
)
def facturacion_vehiculos(
    _: LecturaDep, sesion: SesionDep, unidad: UnidadDep, anio: int | None = AnioQuery
) -> RespuestaVehiculosTsc:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).vehiculos(_anio_por_defecto(anio))


@router.get("/control", response_model=RespuestaControlTsc, summary="Hallazgos de control")
def control(
    _: LecturaDep, sesion: SesionDep, unidad: UnidadDep, anio: int | None = AnioQuery
) -> RespuestaControlTsc:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).control(_anio_por_defecto(anio))


@router.get("/facturas", response_model=RespuestaFacturasTsc, summary="Facturas del año")
def facturas(
    _: LecturaDep,
    sesion: SesionDep,
    unidad: UnidadDep,
    anio: int | None = AnioQuery,
    mes: int | None = Query(default=None, ge=1, le=12),
    nit: str | None = Query(default=None, max_length=30),
    busqueda: str | None = Query(default=None, max_length=60),
    limite: int = Query(default=200, ge=1, le=1000),
    desplazamiento: int = Query(default=0, ge=0),
) -> RespuestaFacturasTsc:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).facturas(
        _anio_por_defecto(anio),
        mes=mes,
        nit=nit,
        busqueda=busqueda,
        limite=limite,
        desplazamiento=desplazamiento,
    )


@router.get(
    "/facturas/{factura}/remesas",
    response_model=RespuestaRemesasFacturaTsc,
    summary="Remesas de una factura",
)
def remesas_de_factura(
    factura: str, _: LecturaDep, sesion: SesionDep, unidad: UnidadDep
) -> RespuestaRemesasFacturaTsc:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).remesas_de_factura(factura)


# ── Vehículos y placas ────────────────────────────────────────────────────────


@router.get("/vehiculos", response_model=list[VehiculoSalida], summary="Catálogo de vehículos")
def listar_vehiculos(_: LecturaDep, sesion: SesionDep, unidad: UnidadDep) -> list[VehiculoSalida]:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).listar_vehiculos()


@router.post("/vehiculos", response_model=VehiculoSalida, status_code=201, summary="Crear vehículo")
def crear_vehiculo(
    datos: VehiculoEntrada, _: AnalistaDep, sesion: SesionDep, unidad: UnidadDep
) -> VehiculoSalida:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).guardar_vehiculo(datos)


@router.put("/vehiculos/{vehiculo_id}", response_model=VehiculoSalida, summary="Editar vehículo")
def editar_vehiculo(
    vehiculo_id: int, datos: VehiculoEntrada, _: AnalistaDep, sesion: SesionDep, unidad: UnidadDep
) -> VehiculoSalida:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).guardar_vehiculo(datos, vehiculo_id)


@router.get(
    "/remesas/sin-placa",
    response_model=list[RemesaSinPlacaSalida],
    summary="Remesas sin vehículo asignado",
)
def remesas_sin_placa(
    _: LecturaDep,
    sesion: SesionDep,
    unidad: UnidadDep,
    anio: int | None = AnioQuery,
    limite: int = Query(default=500, ge=1, le=5000),
) -> list[RemesaSinPlacaSalida]:
    _exigir_transantacruz(unidad)
    return TscReportesService(sesion).remesas_sin_placa(_anio_por_defecto(anio), limite)


@router.put("/remesas/placa", summary="Asignar placa a remesas")
def asignar_placa(
    datos: AsignacionRemesaEntrada, usuario: AnalistaDep, sesion: SesionDep, unidad: UnidadDep
) -> dict[str, int]:
    _exigir_transantacruz(unidad)
    tocadas = TscIngestaService(sesion).asignar_remesas(datos.remesas, datos.vehiculo_id, usuario)
    return {"remesas_actualizadas": tocadas}


@router.post(
    "/remesas/placa/importar",
    response_model=ResultadoImportacionPlacasSalida,
    summary="Importar asignaciones remesa → placa desde un libro",
)
async def importar_placas(
    usuario: AnalistaDep,
    sesion: SesionDep,
    unidad: UnidadDep,
    archivo: Annotated[UploadFile, File(description="Libro con columnas Remesa y Centro de costo")],
) -> ResultadoImportacionPlacasSalida:
    _exigir_transantacruz(unidad)
    contenido = await leer_subida(
        archivo,
        extensiones=EXTENSIONES_ARCHIVO,
        max_bytes=MAX_BYTES_ARCHIVO,
        max_descomprimido=MAX_DESCOMPRIMIDO_ARCHIVO,
    )
    return TscIngestaService(sesion).importar_placas(contenido, usuario)


# ── Ingesta ───────────────────────────────────────────────────────────────────


@router.post(
    "/ingesta/archivo", response_model=CorridaTscSalida, summary="Cargar exportación de Avansat"
)
async def cargar_archivo(
    usuario: AnalistaDep,
    sesion: SesionDep,
    unidad: UnidadDep,
    archivo: Annotated[UploadFile, File(description="Exportación .xlsx de Avansat")],
) -> CorridaTscSalida:
    _exigir_transantacruz(unidad)
    contenido = await leer_subida(
        archivo,
        extensiones=EXTENSIONES_ARCHIVO,
        max_bytes=MAX_BYTES_ARCHIVO,
        max_descomprimido=MAX_DESCOMPRIMIDO_ARCHIVO,
    )
    return TscIngestaService(sesion).ingerir_archivo(
        contenido, archivo.filename or "avansat.xlsx", usuario
    )


@router.get("/ingesta/corridas", response_model=list[CorridaTscSalida], summary="Corridas")
def corridas(
    _: LecturaDep,
    sesion: SesionDep,
    unidad: UnidadDep,
    limite: int = Query(default=50, ge=1, le=200),
) -> list[CorridaTscSalida]:
    _exigir_transantacruz(unidad)
    return TscIngestaService(sesion).listar_corridas(limite)


@router.get(
    "/ingesta/corridas/{corrida_id}/rechazos",
    response_model=list[RechazoTscSalida],
    summary="Filas rechazadas de una corrida",
)
def rechazos(
    corrida_id: int, _: GerenteDep, sesion: SesionDep, unidad: UnidadDep
) -> list[RechazoTscSalida]:
    _exigir_transantacruz(unidad)
    return TscIngestaService(sesion).rechazos(corrida_id)
