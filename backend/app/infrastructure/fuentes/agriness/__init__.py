"""Cliente de la API de Agriness S4 Farm (WSO2 API Gateway).

Portado del conector `agriness-connector` verificado contra el gateway real
entre el 30/11 y el 01/12/2026. Las rutas, cabeceras y formas de respuesta
documentadas aquí son las **observadas**, no las del PDF de Agriness, que
difieren en varios puntos (ver `endpoints.py`).
"""

from app.infrastructure.fuentes.agriness.auth import (
    AutenticadorAgriness,
    ErrorAutenticacionAgriness,
)
from app.infrastructure.fuentes.agriness.cliente import (
    ClienteAgriness,
    ErrorApiAgriness,
    extraer_items,
)
from app.infrastructure.fuentes.agriness.config import ConfiguracionAgriness
from app.infrastructure.fuentes.agriness.endpoints import (
    ENDPOINTS,
    KPI_CODES,
    KPIS,
    SNAPSHOTS,
    TRANSACCIONALES,
    Endpoint,
    clave_natural,
)

__all__ = [
    "ENDPOINTS",
    "KPIS",
    "KPI_CODES",
    "SNAPSHOTS",
    "TRANSACCIONALES",
    "AutenticadorAgriness",
    "ClienteAgriness",
    "ConfiguracionAgriness",
    "Endpoint",
    "ErrorApiAgriness",
    "ErrorAutenticacionAgriness",
    "clave_natural",
    "extraer_items",
]
