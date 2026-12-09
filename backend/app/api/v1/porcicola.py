"""Tablero de producción porcina de Agroporcícola (Agriness S4 Farm)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from app.api.v1 import AnalistaDep
from app.application.services import porcicola_ejecucion
from app.application.services.porcicola_ingesta_service import PorcicolaIngestaService
from app.application.services.porcicola_mart_service import PorcicolaMartService
from app.core.config import obtener_settings
from app.core.deps import (
    PERMISO_PORCICOLA_CONSULTAR_INGESTA,
    PERMISO_PORCICOLA_CONSULTAR_TABLERO,
    SesionDep,
    exigir_permiso_consulta,
    unidad_de_peticion,
)
from app.core.errors import ErrorConflicto, ErrorNoEncontrado, ErrorValidacion
from app.infrastructure.models.mixins import ahora_utc
from app.infrastructure.models.porcicola import PorcicolaMeta
from app.infrastructure.models.usuario import Usuario
from app.schemas.porcicola import (
    CorridaEtlPorcicola,
    EstadoIngestaPorcicola,
    IngestaPorcicolaEntrada,
    MetaPorcicola,
    MetaPorcicolaEntrada,
    TableroPorcicola,
)

router = APIRouter(prefix="/porcicola", tags=["Agroporcícola"])

TableroDep = Annotated[
    Usuario, Depends(exigir_permiso_consulta(PERMISO_PORCICOLA_CONSULTAR_TABLERO))
]
IngestaDep = Annotated[
    Usuario, Depends(exigir_permiso_consulta(PERMISO_PORCICOLA_CONSULTAR_INGESTA))
]


@router.get("/tablero", response_model=TableroPorcicola, summary="Tablero de producción porcina")
def tablero(_: TableroDep, sesion: SesionDep) -> TableroPorcicola:
    """El JSON completo del tablero, tal como lo dejó la última carga.

    Lo construye el mart al final de cada carga (diaria 06:00 o manual) y se
    sirve guardado: construirlo lee todo el crudo de Agriness y tarda segundos.
    """
    ultimo = PorcicolaMartService(sesion).ultimo()
    if ultimo is None:
        return TableroPorcicola(
            disponible=False,
            mensaje=(
                "Todavía no hay datos de Agriness cargados. Ejecute la carga histórica "
                "desde Ingesta."
            ),
        )
    return TableroPorcicola(
        disponible=True,
        generado_en=ultimo.generado_en,
        datos_hasta=ultimo.datos_hasta,
        payload=ultimo.payload,
    )


@router.post(
    "/tablero/reconstruir", response_model=TableroPorcicola, summary="Recalcular el tablero"
)
def reconstruir(_: AnalistaDep, sesion: SesionDep) -> TableroPorcicola:
    """Vuelve a calcular los indicadores con el crudo ya cargado (sin llamar a Agriness)."""
    servicio = PorcicolaMartService(sesion)
    guardado = servicio.guardar()
    sesion.commit()
    return TableroPorcicola(
        disponible=True,
        generado_en=guardado.generado_en,
        datos_hasta=guardado.datos_hasta,
        payload=guardado.payload,
    )


# ── Metas ────────────────────────────────────────────────────────────────────


@router.get("/metas", response_model=list[MetaPorcicola], summary="Metas de los indicadores")
def metas(_: TableroDep, sesion: SesionDep) -> list[PorcicolaMeta]:
    return sorted(sesion.query(PorcicolaMeta).all(), key=lambda m: m.clave)


@router.put("/metas/{clave}", response_model=MetaPorcicola, summary="Ajustar una meta")
def guardar_meta(
    clave: str,
    datos: MetaPorcicolaEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
) -> PorcicolaMeta:
    """Cambia meta, tolerancia o sentido; el tablero la aplica en la próxima construcción.

    Solo se editan metas existentes: la lista de indicadores la define el
    tablero, no la pantalla de parametrización.
    """
    meta = sesion.get(PorcicolaMeta, clave)
    if meta is None:
        raise ErrorNoEncontrado(f"No existe la meta «{clave}».")
    meta.meta = datos.meta
    meta.tolerancia = datos.tolerancia
    meta.mayor_es_mejor = datos.mayor_es_mejor
    meta.actualizado_en = ahora_utc()
    meta.actualizado_por = usuario.usuario
    sesion.commit()
    sesion.refresh(meta)
    return meta


# ── Ingesta ──────────────────────────────────────────────────────────────────


def _estado(sesion: SesionDep, limite: int) -> EstadoIngestaPorcicola:
    e = porcicola_ejecucion.estado()
    corridas = PorcicolaIngestaService(sesion).corridas(limite)
    return EstadoIngestaPorcicola(
        en_curso=e.en_curso,
        modo=e.modo,
        iniciada_en=e.iniciada_en,
        terminada_en=e.terminada_en,
        filas=e.filas,
        fallidos=e.fallidos,
        error=e.error,
        agriness_configurado=obtener_settings().agriness_configurado,
        corridas=[CorridaEtlPorcicola.model_validate(c) for c in corridas],
    )


@router.get("/ingesta", response_model=EstadoIngestaPorcicola, summary="Estado de la carga")
def estado_ingesta(
    _: IngestaDep, sesion: SesionDep, limite: int = Query(120, ge=1, le=1000)
) -> EstadoIngestaPorcicola:
    return _estado(sesion, limite)


@router.post(
    "/ingesta",
    response_model=EstadoIngestaPorcicola,
    status_code=202,
    summary="Lanzar una carga desde Agriness",
)
def lanzar_ingesta(
    datos: IngestaPorcicolaEntrada,
    usuario: AnalistaDep,
    sesion: SesionDep,
    peticion: Request,
) -> EstadoIngestaPorcicola:
    """Arranca la carga en segundo plano y devuelve el estado inicial.

    `diaria` trae lo creado o modificado desde la última corrida (más foto de
    ayer y KPIs de tres meses); `historico` recarga por fecha de evento desde
    `desde`. Al terminar, cualquiera de las dos reconstruye el tablero.
    """
    if not obtener_settings().agriness_configurado:
        raise ErrorValidacion(
            "Faltan las credenciales de Agriness (AGRINESS_*) en la configuración del servidor."
        )
    if datos.modo == "historico" and datos.desde is None:
        raise ErrorValidacion("La carga histórica necesita la fecha `desde`.")
    if datos.desde and datos.hasta and datos.desde > datos.hasta:
        raise ErrorValidacion("`desde` no puede ser posterior a `hasta`.")
    unidad = unidad_de_peticion(peticion)
    if not porcicola_ejecucion.ejecutar_en_hilo(
        unidad, datos.modo, datos.desde, datos.hasta, usuario.usuario
    ):
        raise ErrorConflicto("Ya hay una carga de Agriness en curso; espere a que termine.")
    return _estado(sesion, 120)
