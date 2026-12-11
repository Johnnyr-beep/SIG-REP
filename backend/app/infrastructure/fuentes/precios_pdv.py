"""Lista de precios por punto de venta de Carnes (`GET /ventas/precios-pdv`).

SIESA entrega **una fila por ítem** de las compañías de carnes (4, 6 y 7) y
**una columna por lista de precios**: `TPV_MALAMBO`, `PDV_LA93`, `TPV_OLAYA`…
Cada columna es la lista que aplica una caja o un punto; la mayoría coincide
con un punto de venta de SIGREP y así se rotula, con el C.O. al lado, para que
el alcance de un JEFE_PDV recorte las columnas igual que recorta la venta.
Cartagena tiene dos listas (`PDV_` y `TPV_`) sobre el mismo punto 415 y se
muestran ambas. `PRECIO` es un precio base que solo trae un puñado de ítems.

Son ~3.000 filas que cambian poco en el día: se consultan en vivo, paginadas,
con una caché en memoria de diez minutos para que buscar o cambiar de punto
no vuelva a tocar la red.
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

RUTA_PRECIOS_PDV = "/ventas/precios-pdv"
LIMITE_PAGINA = 1000
MAXIMO_PAGINAS = 50

MENSAJE_SIN_TOKEN = (
    "La lista de precios necesita credenciales: configure `SIGREP_SIESA_TOKEN` y "  # noqa: S105
    "`SIGREP_SIESA_URL_BASE`."
)

#: Columna de SIESA → (C.O. del punto en SIGREP, rótulo). El orden es el de la
#: API. Una columna que SIESA agregue y no esté aquí se muestra igual, con su
#: nombre crudo y sin punto asociado: mejor verla que perderla.
LISTAS_PRECIOS: dict[str, tuple[str | None, str]] = {
    "TPV_MALAMBO": ("402", "Malambo"),
    "TPV_SOLEDAD": ("403", "Soledad (La Granja)"),
    "TPV_SIMON": ("406", "Simón"),
    "TPV_LA_70": ("407", "La 70"),
    "TPV_LA_43": ("405", "La 43"),
    "TPV_BMANGA": ("412", "Bucaramanga"),
    "PDV_LA93": ("413", "La 93"),
    "PDV_CARTAGENA": ("415", "Cartagena PDV"),
    "PDV_CENTRO": ("414", "Centro"),
    "TPV_CONCORD": ("603", "Concorde"),
    "TPV_ALAMEDA": ("605", "Alameda 1"),
    "TPV_ALAMEDA_2": ("606", "Alameda 2"),
    "TPV_CARTAGENA": ("415", "Cartagena TPV"),
    "TPV_SFELIPE": ("701", "San Felipe"),
    "TPV_OLAYA": ("702", "Olaya"),
}
COLUMNA_PRECIO_BASE = "PRECIO"
COLUMNAS_FIJAS = frozenset(
    {"COMPANIA", "REFERENCIA", "DESC_ITEM", "UM", "CATEGORIA", COLUMNA_PRECIO_BASE}
)


class ErrorFuentePreciosPdv(ErrorSigrep):
    codigo = "fuente_precios_pdv"
    http_status = 502


@dataclass(frozen=True, slots=True)
class ItemPrecios:
    compania: int
    referencia: str
    descripcion: str
    unidad: str
    categoria: str
    precio_base: Decimal | None
    #: Columna de SIESA → precio; solo las listas con precio para este ítem.
    precios: dict[str, Decimal]
    #: Compañías que aportan el ítem una vez fusionado; vacío en la fila cruda.
    companias: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class ConfiguracionPreciosPdv:
    url_base: str
    token: SecretStr = field(repr=False)
    timeout_conexion_seg: float = 15.0
    timeout_lectura_seg: float = 120.0

    @classmethod
    def desde_settings(cls, settings: Settings) -> ConfiguracionPreciosPdv:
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


def _decimal(valor: Any) -> Decimal | None:
    if valor is None or valor == "":
        return None
    try:
        return Decimal(str(valor))
    except InvalidOperation:
        return None


def _texto(valor: Any) -> str:
    return str(valor).strip() if valor is not None else ""


def es_columna_lista(nombre: str) -> bool:
    return nombre in LISTAS_PRECIOS or (
        nombre not in COLUMNAS_FIJAS and nombre.startswith(("TPV_", "PDV_"))
    )


def _item(fila: dict[str, Any]) -> ItemPrecios | None:
    referencia = _texto(fila.get("REFERENCIA"))
    if not referencia:
        return None
    try:
        compania = int(fila.get("COMPANIA") or 0)
    except (TypeError, ValueError):
        compania = 0
    precios: dict[str, Decimal] = {}
    for columna, valor in fila.items():
        if not es_columna_lista(str(columna)):
            continue
        precio = _decimal(valor)
        if precio is not None:
            precios[str(columna)] = precio
    return ItemPrecios(
        compania=compania,
        referencia=referencia,
        descripcion=_texto(fila.get("DESC_ITEM")) or referencia,
        unidad=_texto(fila.get("UM")).upper(),
        categoria=_texto(fila.get("CATEGORIA")).upper(),
        precio_base=_decimal(fila.get(COLUMNA_PRECIO_BASE)),
        precios=precios,
    )


_TTL_CACHE_SEG = 600.0
_cache: tuple[float, list[ItemPrecios], list[str]] | None = None
_bloqueo = threading.Lock()


def limpiar_cache_precios_pdv() -> None:
    """Solo para pruebas."""
    global _cache
    _cache = None


class FuentePreciosPdv:
    def __init__(
        self,
        configuracion: ConfiguracionPreciosPdv | None = None,
        cliente: httpx.Client | None = None,
    ) -> None:
        if configuracion is None:
            from app.core.config import obtener_settings

            configuracion = ConfiguracionPreciosPdv.desde_settings(obtener_settings())
        self.configuracion = configuracion
        self._cliente = cliente or httpx.Client(
            timeout=httpx.Timeout(
                configuracion.timeout_lectura_seg, connect=configuracion.timeout_conexion_seg
            )
        )
        self._propio = cliente is None

    def obtener(self, *, usar_cache: bool = True) -> tuple[list[ItemPrecios], list[str]]:
        """Todos los ítems y las columnas de lista **en el orden de la API**."""
        global _cache
        if usar_cache and _cache is not None and time.monotonic() - _cache[0] < _TTL_CACHE_SEG:
            return _cache[1], _cache[2]
        with _bloqueo:
            if usar_cache and _cache is not None and time.monotonic() - _cache[0] < _TTL_CACHE_SEG:
                return _cache[1], _cache[2]
            items, columnas = self._descargar()
            if usar_cache:
                _cache = (time.monotonic(), items, columnas)
            return items, columnas

    def _descargar(self) -> tuple[list[ItemPrecios], list[str]]:
        items: list[ItemPrecios] = []
        columnas: list[str] = []
        offset = 0
        for _ in range(MAXIMO_PAGINAS):
            cuerpo = self._pagina(offset)
            datos = cuerpo.get("data")
            if not isinstance(datos, list):
                raise ErrorFuentePreciosPdv(
                    "La respuesta de precios por PDV no trae la lista `data` esperada."
                )
            for fila in datos:
                if not isinstance(fila, dict):
                    continue
                if not columnas:
                    columnas = [str(c) for c in fila if es_columna_lista(str(c))]
                item = _item(fila)
                if item is not None:
                    items.append(item)
            if not cuerpo.get("has_more"):
                return items, columnas
            siguiente = cuerpo.get("next_offset")
            offset = int(siguiente) if siguiente is not None else offset + LIMITE_PAGINA
        raise ErrorFuentePreciosPdv(
            f"La API de precios por PDV no terminó de paginar tras {MAXIMO_PAGINAS} páginas."
        )

    def _pagina(self, offset: int) -> dict[str, Any]:
        try:
            respuesta = self._cliente.get(
                f"{self.configuracion.url_base}{RUTA_PRECIOS_PDV}",
                headers=self.configuracion.cabeceras(),
                params={"limit": LIMITE_PAGINA, "offset": offset},
            )
        except httpx.TimeoutException as exc:
            raise ErrorFuentePreciosPdv(
                "SIESA superó el tiempo de espera al consultar la lista de precios."
            ) from exc
        except httpx.HTTPError as exc:
            raise ErrorFuentePreciosPdv(
                "No fue posible consultar la lista de precios en SIESA."
            ) from exc
        if respuesta.is_error:
            detalle = respuesta.text[:200]
            if respuesta.status_code in (401, 403):
                detalle = "revise `SIGREP_SIESA_TOKEN`."
            raise ErrorFuentePreciosPdv(
                f"SIESA respondió HTTP {respuesta.status_code} al pedir la lista de precios: "
                f"{detalle}"
            )
        try:
            cuerpo = respuesta.json()
        except ValueError as exc:
            raise ErrorFuentePreciosPdv(
                "La respuesta de precios por PDV no es JSON válido."
            ) from exc
        if not isinstance(cuerpo, dict):
            raise ErrorFuentePreciosPdv(
                "La respuesta de precios por PDV no tiene la forma esperada."
            )
        return cuerpo

    def cerrar(self) -> None:
        if self._propio:
            self._cliente.close()
