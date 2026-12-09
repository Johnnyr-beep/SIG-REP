"""Obsequios de Agropecuaria: lo que se entregó a clientes sin cobrar.

Lee `GET /ventas/obsequios` de la API de consulta con `cia=3` entre dos
períodos `AAAAMM`. SIESA entrega la salida ya agregada por período, ítem,
cliente y centro de operación, con la cantidad (en la unidad del ítem) y el
**costo** de lo obsequiado; no hay precio porque no hubo venta.

El volumen es pequeño (unas pocas cientos de filas por año) y la pantalla lo
pide completo cada vez, así que no se persiste: se consulta en vivo, con
paginación por `offset` y una caché en memoria de diez minutos por rango para
que cambiar de centro o releer la pantalla no vuelva a tocar la red.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

import httpx
from pydantic import SecretStr

from app.core.errors import ErrorSigrep, ErrorValidacion
from app.infrastructure.fuentes.siesa import token_efectivo

if TYPE_CHECKING:  # pragma: no cover - solo para el tipado
    from app.core.config import Settings

RUTA_OBSEQUIOS = "/ventas/obsequios"
COMPANIA_AGROPECUARIA = 3
#: Tamaño de página que acepta la API; con ~400 filas/año casi siempre basta una.
LIMITE_PAGINA = 1000
#: Tope de páginas por consulta: evita un bucle infinito si `has_more` nunca cae.
MAXIMO_PAGINAS = 50

MENSAJE_SIN_TOKEN = (
    "Los obsequios necesitan credenciales: configure `SIGREP_SIESA_TOKEN` y "  # noqa: S105
    "`SIGREP_SIESA_URL_BASE`."
)

_CERO = Decimal("0")


class ErrorFuenteObsequios(ErrorSigrep):
    codigo = "fuente_agro_obsequios"
    http_status = 502


@dataclass(frozen=True, slots=True)
class LineaObsequio:
    """Una fila de SIESA: un ítem obsequiado a un cliente en un mes y un centro."""

    periodo: int
    item: str
    descripcion: str
    unidad: str
    nit: str
    cliente: str
    centro: str
    cantidad: Decimal
    costo: Decimal


@dataclass(frozen=True, slots=True)
class ConfiguracionObsequios:
    url_base: str
    token: SecretStr = field(repr=False)
    cia: int = COMPANIA_AGROPECUARIA
    timeout_conexion_seg: float = 15.0
    timeout_lectura_seg: float = 120.0

    @classmethod
    def desde_settings(cls, settings: Settings) -> ConfiguracionObsequios:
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


def _decimal(valor: Any) -> Decimal:
    if valor is None or valor == "":
        return _CERO
    try:
        return Decimal(str(valor))
    except InvalidOperation:
        return _CERO


def _texto(valor: Any) -> str:
    return str(valor).strip() if valor is not None else ""


def _linea(fila: dict[str, Any]) -> LineaObsequio | None:
    periodo = fila.get("Periodo")
    if periodo is None:
        return None
    try:
        periodo_int = int(periodo)
    except (TypeError, ValueError):
        return None
    return LineaObsequio(
        periodo=periodo_int,
        item=_texto(fila.get("Item")),
        descripcion=_texto(fila.get("Desc_Item")) or _texto(fila.get("Item")),
        unidad=_texto(fila.get("UM")).upper(),
        nit=_texto(fila.get("Nit_Cliente")),
        cliente=_texto(fila.get("Cliente")) or _texto(fila.get("Nit_Cliente")),
        centro=_texto(fila.get("CO")),
        cantidad=_decimal(fila.get("Cantidad")),
        costo=_decimal(fila.get("Costo")),
    )


_TTL_CACHE_SEG = 600.0
_cache: dict[tuple[int, int, int], tuple[float, list[LineaObsequio]]] = {}
_bloqueo = threading.Lock()


def limpiar_cache_obsequios() -> None:
    """Solo para pruebas: que un rango simulado no se herede entre casos."""
    _cache.clear()


class FuenteObsequios:
    def __init__(
        self,
        configuracion: ConfiguracionObsequios | None = None,
        cliente: httpx.Client | None = None,
    ) -> None:
        if configuracion is None:
            from app.core.config import obtener_settings

            configuracion = ConfiguracionObsequios.desde_settings(obtener_settings())
        self.configuracion = configuracion
        self._cliente = cliente or httpx.Client(
            timeout=httpx.Timeout(
                configuracion.timeout_lectura_seg, connect=configuracion.timeout_conexion_seg
            )
        )
        self._propio = cliente is None

    def obtener(
        self, periodo_inicio: int, periodo_fin: int, *, usar_cache: bool = True
    ) -> list[LineaObsequio]:
        """Todas las filas entre dos períodos `AAAAMM`, inclusive."""
        clave = (self.configuracion.cia, periodo_inicio, periodo_fin)
        if usar_cache:
            entrada = _cache.get(clave)
            if entrada is not None and time.monotonic() - entrada[0] < _TTL_CACHE_SEG:
                return entrada[1]
        with _bloqueo:
            if usar_cache:
                entrada = _cache.get(clave)
                if entrada is not None and time.monotonic() - entrada[0] < _TTL_CACHE_SEG:
                    return entrada[1]
            filas = self._descargar(periodo_inicio, periodo_fin)
            if usar_cache:
                _cache[clave] = (time.monotonic(), filas)
            return filas

    def _descargar(self, periodo_inicio: int, periodo_fin: int) -> list[LineaObsequio]:
        filas: list[LineaObsequio] = []
        offset = 0
        for _ in range(MAXIMO_PAGINAS):
            cuerpo = self._pagina(periodo_inicio, periodo_fin, offset)
            datos = cuerpo.get("data")
            if not isinstance(datos, list):
                raise ErrorFuenteObsequios(
                    "La respuesta de obsequios no trae la lista `data` esperada."
                )
            for fila in datos:
                if isinstance(fila, dict):
                    linea = _linea(fila)
                    if linea is not None:
                        filas.append(linea)
            if not cuerpo.get("has_more"):
                return filas
            siguiente = cuerpo.get("next_offset")
            offset = int(siguiente) if siguiente is not None else offset + LIMITE_PAGINA
        raise ErrorFuenteObsequios(
            f"La API de obsequios no terminó de paginar tras {MAXIMO_PAGINAS} páginas."
        )

    def _pagina(self, periodo_inicio: int, periodo_fin: int, offset: int) -> dict[str, Any]:
        try:
            respuesta = self._cliente.get(
                f"{self.configuracion.url_base}{RUTA_OBSEQUIOS}",
                headers=self.configuracion.cabeceras(),
                params={
                    "cia": self.configuracion.cia,
                    "periodo_inicio": periodo_inicio,
                    "periodo_fin": periodo_fin,
                    "limit": LIMITE_PAGINA,
                    "offset": offset,
                },
            )
        except httpx.TimeoutException as exc:
            raise ErrorFuenteObsequios(
                "SIESA superó el tiempo de espera al consultar los obsequios."
            ) from exc
        except httpx.HTTPError as exc:
            raise ErrorFuenteObsequios("No fue posible consultar los obsequios en SIESA.") from exc
        if respuesta.is_error:
            detalle = respuesta.text[:200]
            if respuesta.status_code in (401, 403):
                detalle = "revise `SIGREP_SIESA_TOKEN`."
            raise ErrorFuenteObsequios(
                f"SIESA respondió HTTP {respuesta.status_code} al pedir obsequios: {detalle}"
            )
        try:
            cuerpo = respuesta.json()
        except ValueError as exc:
            raise ErrorFuenteObsequios("La respuesta de obsequios no es JSON válido.") from exc
        if not isinstance(cuerpo, dict):
            raise ErrorFuenteObsequios("La respuesta de obsequios no tiene la forma esperada.")
        return cuerpo

    def cerrar(self) -> None:
        if self._propio:
            self._cliente.close()
