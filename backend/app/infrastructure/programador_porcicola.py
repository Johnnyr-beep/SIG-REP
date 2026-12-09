"""Carga diaria de Agriness para Agroporcícola, en segundo plano.

Agriness consolida sus datos una vez al día entre 23:00 y 05:00 hora Colombia:
lo digitado en S4 Farm hasta las 23:59 aparece en la API a la mañana
siguiente. Por eso esto corre **una vez al día** a `SIGREP_PORCICOLA_ETL_HORA`
(06:00 por defecto) y no cada hora: antes de esa hora no hay nada nuevo, y
pedirlo más veces solo gasta cuota del gateway.

Mismo patrón que `programador_documentos.py`: bucle `asyncio` dentro del
proceso de la API, advisory lock de Postgres para que con varios workers solo
uno cargue, y nada que configurar fuera de las credenciales de Agriness.
"""

from __future__ import annotations

import asyncio
import zlib
from datetime import UTC, datetime, time, timedelta, timezone

from sqlalchemy import text

from app.application.services import porcicola_ejecucion
from app.core.config import obtener_settings
from app.core.db import UnidadDatos, sesion_ambito
from app.core.logging import obtener_logger

logger = obtener_logger(__name__)

UNIDAD: UnidadDatos = "agroporcicola"
#: Colombia no cambia de hora: UTC−5 fijo.
ZONA_COLOMBIA = timezone(timedelta(hours=-5))


def _hora_programada() -> time:
    hh, mm = obtener_settings().porcicola_etl_hora.split(":")
    return time(int(hh), int(mm))


def segundos_hasta_proxima(ahora: datetime | None = None) -> float:
    """Cuánto falta para la próxima corrida (hoy si aún no pasó, si no mañana)."""
    ahora = ahora or datetime.now(UTC)
    local = ahora.astimezone(ZONA_COLOMBIA)
    objetivo = datetime.combine(local.date(), _hora_programada(), tzinfo=ZONA_COLOMBIA)
    if objetivo <= local:
        objetivo += timedelta(days=1)
    return (objetivo - local).total_seconds()


def _tomar_turno() -> bool:
    with sesion_ambito(UNIDAD) as sesion:
        if sesion.get_bind().dialect.name != "postgresql":
            return True
        clave = zlib.crc32(b"porcicola_carga_diaria")
        obtenido = sesion.execute(
            text("SELECT pg_try_advisory_lock(:clave)"), {"clave": clave}
        ).scalar()
        return bool(obtenido)


def _correr() -> None:
    if not _tomar_turno():
        logger.info("porcicola_programador_turno_omitido")
        return
    estado = porcicola_ejecucion.ejecutar(UNIDAD, "diaria")
    logger.info(
        "porcicola_programador_corrida",
        filas=sum(v for v in estado.filas.values() if v > 0),
        fallidos=estado.fallidos,
        error=estado.error,
    )


async def _bucle() -> None:
    while True:
        espera = segundos_hasta_proxima()
        logger.info("porcicola_programador_espera", segundos=int(espera))
        await asyncio.sleep(espera)
        try:
            await asyncio.to_thread(_correr)
        except Exception:
            logger.exception("porcicola_programador_fallo")


def iniciar_programador_porcicola() -> asyncio.Task[None] | None:
    """Arranca el bucle; `None` sin credenciales de Agriness o sin base de Agroporcícola."""
    settings = obtener_settings()
    if UNIDAD not in settings.unidades_disponibles:
        logger.info("porcicola_programador_deshabilitado", motivo="sin_base_agroporcicola")
        return None
    if not settings.agriness_configurado:
        logger.info("porcicola_programador_deshabilitado", motivo="sin_credenciales_agriness")
        return None
    return asyncio.create_task(_bucle())
