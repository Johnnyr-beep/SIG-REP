"""Precalentamiento periódico del snapshot de inventario por punto de venta."""

from __future__ import annotations

import asyncio
import threading
from datetime import UTC, datetime

from app.core.config import obtener_settings
from app.core.logging import obtener_logger
from app.infrastructure.fuentes.inventario_siesa import (
    FuenteInventarioPdvSiesa,
    InventarioPdvCrudo,
)

logger = obtener_logger(__name__)

INTERVALO_MINUTOS = 5
ESPERA_INICIAL_SEGUNDOS = 20

_cache: InventarioPdvCrudo | None = None
#: Cu?ndo se descarg? el snapshot vigente, en UTC.
_cache_en: datetime | None = None
_bloqueo_cache = threading.Lock()
_bloqueo_actualizacion = threading.Lock()


def _snapshot() -> InventarioPdvCrudo | None:
    with _bloqueo_cache:
        return _cache


def _descargar_y_guardar() -> InventarioPdvCrudo:
    global _cache, _cache_en
    with _bloqueo_actualizacion:
        fuente = FuenteInventarioPdvSiesa()
        try:
            inventario = fuente.leer()
        finally:
            fuente.cerrar()
        with _bloqueo_cache:
            _cache = inventario
            _cache_en = datetime.now(UTC)
        logger.info("inventario_pdv_precargado", filas=len(inventario.filas))
        return inventario


def obtener_inventario_pdv() -> InventarioPdvCrudo:
    """Devuelve el último snapshot; consulta SIESA solo si aún no hay uno."""
    inventario = _snapshot()
    if inventario is not None:
        return inventario
    return _descargar_y_guardar()


def momento_inventario_pdv() -> datetime | None:
    """Cuándo se descargó el snapshot que devuelve `obtener_inventario_pdv`."""
    with _bloqueo_cache:
        return _cache_en


def limpiar_cache_inventario() -> None:
    """Vacía el snapshot en pruebas para aislar cada escenario."""
    global _cache, _cache_en
    with _bloqueo_cache:
        _cache = None
        _cache_en = None


async def _precalentar_una_vez() -> None:
    try:
        await asyncio.to_thread(_descargar_y_guardar)
    except Exception:
        logger.exception("inventario_pdv_precarga_fallo")


async def _bucle() -> None:
    await asyncio.sleep(INTERVALO_MINUTOS * 60)
    while True:
        await _precalentar_una_vez()
        await asyncio.sleep(INTERVALO_MINUTOS * 60)


async def precalentar_inventario_al_iniciar() -> None:
    """Intenta dejar un snapshot listo antes de que la API acepte peticiones."""
    if not obtener_settings().siesa_token.get_secret_value():
        return
    try:
        await asyncio.wait_for(
            asyncio.to_thread(_descargar_y_guardar),
            timeout=ESPERA_INICIAL_SEGUNDOS,
        )
    except TimeoutError:
        logger.warning(
            "inventario_pdv_precarga_inicial_timeout",
            timeout_segundos=ESPERA_INICIAL_SEGUNDOS,
        )
    except Exception:
        logger.exception("inventario_pdv_precarga_inicial_fallo")


def iniciar_precalentador_inventario() -> asyncio.Task[None] | None:
    """Arranca el refresco periódico solo si SIESA tiene credenciales."""
    if not obtener_settings().siesa_token.get_secret_value():
        logger.info("inventario_pdv_precargador_deshabilitado", motivo="sin_token_siesa")
        return None
    return asyncio.create_task(_bucle())
