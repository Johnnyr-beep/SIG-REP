"""Ejecución de la carga de Agroporcícola: una a la vez, con estado consultable.

La carga histórica tarda minutos (29 endpoints × 12 meses contra el gateway),
más de lo que una petición HTTP debe durar. Por eso `POST /porcicola/ingesta`
la lanza en un hilo y devuelve de inmediato; la pantalla consulta
`GET /porcicola/ingesta` para ver el avance y la bitácora. El programador diario
usa la misma función síncrona (`ejecutar`), así que ambos caminos producen la
misma bitácora y reconstruyen el tablero al terminar.

El candado es de proceso: con un solo worker (lo normal) basta; con varios, el
programador además toma un advisory lock de Postgres (ver
`programador_porcicola.py`).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date, datetime

from app.application.services.porcicola_ingesta_service import PorcicolaIngestaService
from app.application.services.porcicola_mart_service import PorcicolaMartService
from app.core.db import UnidadDatos, sesion_ambito
from app.core.logging import obtener_logger
from app.infrastructure.models.mixins import ahora_utc

logger = obtener_logger(__name__)


@dataclass
class EstadoEjecucion:
    en_curso: bool = False
    modo: str | None = None
    iniciada_en: datetime | None = None
    terminada_en: datetime | None = None
    filas: dict[str, int] = field(default_factory=dict)
    fallidos: list[str] = field(default_factory=list)
    error: str | None = None


_estado = EstadoEjecucion()
_candado = threading.Lock()


def estado() -> EstadoEjecucion:
    return _estado


def ejecutar(
    unidad: UnidadDatos,
    modo: str,
    desde: date | None = None,
    hasta: date | None = None,
    usuario: str | None = None,
) -> EstadoEjecucion:
    """Corre la carga y reconstruye el tablero. Síncrono; lo usan el hilo y el programador."""
    global _estado
    if not _candado.acquire(blocking=False):
        raise RuntimeError("Ya hay una carga de Agriness en curso.")
    _estado = EstadoEjecucion(en_curso=True, modo=modo, iniciada_en=ahora_utc())
    try:
        with sesion_ambito(unidad) as sesion:
            servicio = PorcicolaIngestaService(sesion, usuario=usuario)
            try:
                if modo == "historico":
                    if desde is None:
                        raise ValueError("La carga histórica necesita `desde`.")
                    resultado = servicio.historico(desde, hasta)
                else:
                    resultado = servicio.diaria()
            finally:
                servicio.cerrar()
            _estado.filas = dict(resultado.filas)
            _estado.fallidos = list(resultado.fallidos)
            PorcicolaMartService(sesion).guardar()
            sesion.commit()
        logger.info(
            "porcicola_carga_terminada",
            modo=modo,
            filas=resultado.total,
            fallidos=resultado.fallidos,
        )
    except Exception as exc:
        _estado.error = f"{type(exc).__name__}: {exc}"[:500]
        logger.exception("porcicola_carga_fallo", modo=modo)
    finally:
        _estado.en_curso = False
        _estado.terminada_en = ahora_utc()
        _candado.release()
    return _estado


def ejecutar_en_hilo(
    unidad: UnidadDatos,
    modo: str,
    desde: date | None,
    hasta: date | None,
    usuario: str | None,
) -> bool:
    """Lanza la carga en segundo plano; `False` si ya hay una corriendo."""
    if _candado.locked():
        return False
    hilo = threading.Thread(
        target=ejecutar,
        args=(unidad, modo, desde, hasta, usuario),
        daemon=True,
        name="porcicola-ingesta",
    )
    hilo.start()
    return True


def reconstruir_tablero(unidad: UnidadDatos) -> None:
    """Solo el mart, sin tocar Agriness: tras editar metas o para recalcular."""
    with sesion_ambito(unidad) as sesion:
        PorcicolaMartService(sesion).guardar()
        sesion.commit()
