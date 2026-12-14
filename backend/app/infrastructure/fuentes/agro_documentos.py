"""Documentos (facturas) de Agropecuaria por centro y día.

`GET /ventas/facturas-items-cia3` entrega **un renglón por ítem** de cada
factura de la compañía 3 con `Nro_documento` en la forma `301-1FE-74936`: el
centro de operación va como prefijo y no hace falta otra columna para
asignarlo. Aquí se reduce a lo único que la venta diaria necesita: cuántas
facturas **distintas** emitió cada centro cada día. Los traslados (`TRB`,
`Tipo_documento = TRASLADO`) no son venta y no se cuentan.

Las líneas de venta (`/ventas/agropecuaria`) no traen número de documento y
`LineasFacturadas` son líneas, no facturas, así que esta es la única fuente
para el conteo. Se consulta en vivo, paginada, con caché de diez minutos por
rango: un mes son ~15.000 renglones y la pantalla lo pide con cada cambio de
filtros.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

import httpx
from pydantic import SecretStr

from app.core.errors import ErrorSigrep, ErrorValidacion
from app.infrastructure.fuentes.siesa import token_efectivo

if TYPE_CHECKING:  # pragma: no cover - solo para el tipado
    from app.core.config import Settings

RUTA_FACTURAS_CIA3 = "/ventas/facturas-items-cia3"
LIMITE_PAGINA = 5000
MAXIMO_PAGINAS = 40
TIPO_FACTURA = "FACTURA"

MENSAJE_SIN_TOKEN = (
    "El conteo de documentos necesita credenciales: configure `SIGREP_SIESA_TOKEN` y "  # noqa: S105
    "`SIGREP_SIESA_URL_BASE`."
)


class ErrorFuenteDocumentosAgro(ErrorSigrep):
    codigo = "fuente_agro_documentos"
    http_status = 502


@dataclass(frozen=True, slots=True)
class ConfiguracionDocumentosAgro:
    url_base: str
    token: SecretStr = field(repr=False)
    timeout_conexion_seg: float = 15.0
    timeout_lectura_seg: float = 120.0

    @classmethod
    def desde_settings(cls, settings: Settings) -> ConfiguracionDocumentosAgro:
        crudo = settings.siesa_token.get_secret_value().strip()
        url_base = (settings.siesa_url_base or "").strip().rstrip("/")
        if not crudo or not url_base:
            raise ErrorValidacion(MENSAJE_SIN_TOKEN)
        return cls(
            url_base=url_base,
            token=SecretStr(crudo),
            timeout_conexion_seg=settings.siesa_timeout_conexion_seg,
            timeout_lectura_seg=min(settings.siesa_timeout_lectura_seg, 120.0),
        )

    def cabeceras(self) -> dict[str, str]:
        return {
            "Authorization": token_efectivo(self.token.get_secret_value()),
            "Accept": "application/json",
        }


#: `(centro, fecha)` → número de facturas distintas.
ConteoDocumentos = dict[tuple[str, date], int]


def contar_documentos(filas: list[dict[str, Any]]) -> ConteoDocumentos:
    """Facturas distintas por `(centro, fecha)`; ignora traslados y filas rotas."""
    vistos: dict[tuple[str, date], set[str]] = defaultdict(set)
    for fila in filas:
        tipo = str(fila.get("Tipo_documento") or "").strip().upper()
        if tipo and tipo != TIPO_FACTURA:
            continue
        numero = str(fila.get("Nro_documento") or "").strip()
        crudo = str(fila.get("Fecha") or "")[:10]
        if not numero or not crudo:
            continue
        try:
            fecha = date.fromisoformat(crudo)
        except ValueError:
            continue
        centro = numero.split("-", 1)[0].strip().zfill(3)
        vistos[(centro, fecha)].add(numero)
    return {clave: len(numeros) for clave, numeros in vistos.items()}


_TTL_CACHE_SEG = 600.0
_cache: dict[tuple[date, date], tuple[float, ConteoDocumentos]] = {}
_bloqueo = threading.Lock()


def limpiar_cache_documentos_agro() -> None:
    """Solo para pruebas."""
    _cache.clear()


class FuenteDocumentosAgro:
    def __init__(
        self,
        configuracion: ConfiguracionDocumentosAgro | None = None,
        cliente: httpx.Client | None = None,
    ) -> None:
        if configuracion is None:
            from app.core.config import obtener_settings

            configuracion = ConfiguracionDocumentosAgro.desde_settings(obtener_settings())
        self.configuracion = configuracion
        self._cliente = cliente or httpx.Client(
            timeout=httpx.Timeout(
                configuracion.timeout_lectura_seg, connect=configuracion.timeout_conexion_seg
            )
        )
        self._propio = cliente is None

    def conteo(self, desde: date, hasta: date, *, usar_cache: bool = True) -> ConteoDocumentos:
        clave = (desde, hasta)
        if usar_cache:
            entrada = _cache.get(clave)
            if entrada is not None and time.monotonic() - entrada[0] < _TTL_CACHE_SEG:
                return entrada[1]
        with _bloqueo:
            if usar_cache:
                entrada = _cache.get(clave)
                if entrada is not None and time.monotonic() - entrada[0] < _TTL_CACHE_SEG:
                    return entrada[1]
            conteo = contar_documentos(self._descargar(desde, hasta))
            if usar_cache:
                _cache[clave] = (time.monotonic(), conteo)
            return conteo

    def _descargar(self, desde: date, hasta: date) -> list[dict[str, Any]]:
        filas: list[dict[str, Any]] = []
        offset = 0
        for _ in range(MAXIMO_PAGINAS):
            cuerpo = self._pagina(desde, hasta, offset)
            datos = cuerpo.get("data")
            if not isinstance(datos, list):
                raise ErrorFuenteDocumentosAgro(
                    "La respuesta de facturas no trae la lista `data` esperada."
                )
            filas.extend(fila for fila in datos if isinstance(fila, dict))
            if not cuerpo.get("has_more"):
                return filas
            siguiente = cuerpo.get("next_offset")
            offset = int(siguiente) if siguiente is not None else offset + LIMITE_PAGINA
        raise ErrorFuenteDocumentosAgro(
            f"La API de facturas no terminó de paginar tras {MAXIMO_PAGINAS} páginas."
        )

    def _pagina(self, desde: date, hasta: date, offset: int) -> dict[str, Any]:
        try:
            respuesta = self._cliente.get(
                f"{self.configuracion.url_base}{RUTA_FACTURAS_CIA3}",
                headers=self.configuracion.cabeceras(),
                params={
                    "fecha_inicio": desde.isoformat(),
                    "fecha_fin": hasta.isoformat(),
                    "limit": LIMITE_PAGINA,
                    "offset": offset,
                },
            )
        except httpx.TimeoutException as exc:
            raise ErrorFuenteDocumentosAgro(
                "SIESA superó el tiempo de espera al consultar las facturas."
            ) from exc
        except httpx.HTTPError as exc:
            raise ErrorFuenteDocumentosAgro(
                "No fue posible consultar las facturas en SIESA."
            ) from exc
        if respuesta.is_error:
            detalle = respuesta.text[:200]
            if respuesta.status_code in (401, 403):
                detalle = "revise `SIGREP_SIESA_TOKEN`."
            raise ErrorFuenteDocumentosAgro(
                f"SIESA respondió HTTP {respuesta.status_code} al pedir las facturas: {detalle}"
            )
        try:
            cuerpo = respuesta.json()
        except ValueError as exc:
            raise ErrorFuenteDocumentosAgro("La respuesta de facturas no es JSON válido.") from exc
        if not isinstance(cuerpo, dict):
            raise ErrorFuenteDocumentosAgro("La respuesta de facturas no tiene la forma esperada.")
        return cuerpo

    def cerrar(self) -> None:
        if self._propio:
            self._cliente.close()
