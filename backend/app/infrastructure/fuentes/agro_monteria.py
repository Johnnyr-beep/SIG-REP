"""Facturas de Montería (centro 302) desde `GET /ventas/facturas-items-cia3`.

El CSV TAT (`/ventas/facturas-agropecuaria-tat`) **solo trae el centro 301
Planta** —comprobado el 16-dic-2026 sobre dos días: 661 líneas, todas con
`fac_id_co_docto = 301`—, así que Montería no se puede sacar de ahí. Lo que sí
la trae es el detalle de facturas por ítem de toda la compañía 3, donde el
número de documento lleva el centro como prefijo: `302-1FE-13631`. Esta fuente
descarga ese CSV y se queda con las líneas del prefijo `302-`.

Como el TAT, el CSV es una descarga completa del rango (ignora `limit`: con
`limit=10` devolvió las mismas 1 421 filas) y se cachea diez minutos por
`(desde, hasta)`. Un mes de la compañía son ~2,6 MB y cerca de dos segundos.
"""

from __future__ import annotations

import csv
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from time import monotonic

import httpx
from pydantic import SecretStr

from app.core.errors import ErrorSigrep, ErrorValidacion
from app.domain.normalizacion import a_decimal, a_fecha, normalizar_texto

RUTA_FACTURAS_CIA3 = "/ventas/facturas-items-cia3"
#: Centro de operación de Montería; prefijo de `Nro_documento` en el CSV.
CENTRO_MONTERIA = "302"
LIMITE_MONTERIA = 5000
#: Encabezados del CSV, ya en minúsculas (SIESA los entrega capitalizados).
COLUMNAS_MONTERIA = (
    "fecha",
    "nro_documento",
    "nit_cliente",
    "cliente",
    "referencia",
    "descripcion_item",
    "cantidad",
    "peso_kilo",
    "valor_neto",
    "tipo_documento",
)


class ErrorFuenteMonteria(ErrorSigrep):
    codigo = "fuente_agro_monteria"
    http_status = 502


@dataclass(frozen=True, slots=True)
class LineaMonteria:
    fecha_documento: date
    #: Tal como lo entrega SIESA: `302-1FE-13631`.
    nro_documento: str
    nit_cliente: str | None
    cliente: str | None
    #: Código del ítem (`2003`), sin los espacios de relleno del CSV. Es la
    #: clave del ítem en `agro_dimensiones`, con la que se cruza el costo.
    referencia: str | None
    descripcion_item: str | None
    cantidad: Decimal
    peso_kilo: Decimal | None
    valor_neto: Decimal
    tipo_documento: str | None
    co_id: str = CENTRO_MONTERIA

    @property
    def item(self) -> str | None:
        """`2003 - CANAL DE CERDO`, la misma forma que el ítem de Ventas TAT."""
        if self.referencia and self.descripcion_item:
            return f"{self.referencia} - {self.descripcion_item}"
        return self.referencia or self.descripcion_item


_TTL_CACHE_SEG = 600.0
_cache: dict[tuple[date, date], tuple[float, list[LineaMonteria]]] = {}
_bloqueo = threading.Lock()


def limpiar_cache_monteria() -> None:
    """Solo para pruebas."""
    _cache.clear()


def centro_de_documento(nro_documento: str) -> str | None:
    """`302` de `302-1FE-13631`; `None` si el número no trae prefijo de centro."""
    prefijo, separador, _ = nro_documento.partition("-")
    if not separador or not prefijo.strip().isdigit():
        return None
    return prefijo.strip()


@dataclass(frozen=True, slots=True)
class ConfiguracionMonteria:
    url_base: str
    token: SecretStr
    timeout_conexion_seg: float = 15.0
    timeout_lectura_seg: float = 600.0

    @classmethod
    def desde_settings(cls, settings: object) -> ConfiguracionMonteria:
        token = settings.siesa_token.get_secret_value().strip()  # type: ignore[attr-defined]
        url = settings.siesa_url_base.strip().rstrip("/")  # type: ignore[attr-defined]
        if not token or not url:
            raise ErrorValidacion("Configure SIGREP_SIESA_TOKEN y SIGREP_SIESA_URL_BASE.")
        return cls(url_base=url, token=SecretStr(token))


class FuenteVentasMonteria:
    def __init__(
        self,
        configuracion: ConfiguracionMonteria | None = None,
        cliente: httpx.Client | None = None,
    ) -> None:
        if configuracion is None:
            from app.core.config import obtener_settings

            configuracion = ConfiguracionMonteria.desde_settings(obtener_settings())
        self.configuracion = configuracion
        self._cliente = cliente or httpx.Client(
            timeout=httpx.Timeout(
                configuracion.timeout_lectura_seg,
                connect=configuracion.timeout_conexion_seg,
            )
        )
        self._propio = cliente is None

    def obtener_ventas(self, desde: date, hasta: date) -> list[LineaMonteria]:
        """Las líneas de Montería del rango, con caché de diez minutos."""
        clave = (desde, hasta)
        entrada = _cache.get(clave)
        if entrada is not None and monotonic() - entrada[0] < _TTL_CACHE_SEG:
            return entrada[1]
        with _bloqueo:
            entrada = _cache.get(clave)
            if entrada is not None and monotonic() - entrada[0] < _TTL_CACHE_SEG:
                return entrada[1]
            filas = list(self._descargar(desde, hasta))
            _cache[clave] = (monotonic(), filas)
            return filas

    def _descargar(self, desde: date, hasta: date) -> Iterator[LineaMonteria]:
        try:
            with self._cliente.stream(
                "GET",
                f"{self.configuracion.url_base}{RUTA_FACTURAS_CIA3}",
                headers={
                    "Authorization": self.configuracion.token.get_secret_value().removeprefix("1-")
                },
                params={
                    "fecha_inicio": desde.isoformat(),
                    "fecha_fin": hasta.isoformat(),
                    "limit": LIMITE_MONTERIA,
                    "format": "csv",
                },
            ) as respuesta:
                if respuesta.is_error:
                    raise ErrorFuenteMonteria(
                        f"SIESA facturas cia 3 respondió HTTP {respuesta.status_code}."
                    )
                try:
                    registros = csv.DictReader(respuesta.iter_lines())
                    encabezados = [
                        (campo or "").lstrip("\ufeff").strip().lower()
                        for campo in registros.fieldnames or ()
                    ]
                    faltantes = [campo for campo in COLUMNAS_MONTERIA if campo not in encabezados]
                    if faltantes:
                        recibidos = ", ".join(encabezados) or "ninguno"
                        raise ErrorFuenteMonteria(
                            "El CSV de facturas cia 3 no incluye columnas requeridas "
                            f"({', '.join(faltantes)}). Encabezados recibidos: {recibidos}."
                        )
                    registros.fieldnames = encabezados
                    for numero, fila in enumerate(registros, start=2):
                        try:
                            nro_documento = normalizar_texto(fila["nro_documento"]) or ""
                            if centro_de_documento(nro_documento) != CENTRO_MONTERIA:
                                continue
                            fecha_documento = a_fecha(fila["fecha"])
                            cantidad = a_decimal(fila["cantidad"])
                            valor_neto = a_decimal(fila["valor_neto"])
                            if fecha_documento is None or cantidad is None or valor_neto is None:
                                raise ValueError("faltan fecha, cantidad o valor_neto")
                            yield LineaMonteria(
                                fecha_documento=fecha_documento,
                                nro_documento=nro_documento,
                                nit_cliente=normalizar_texto(fila["nit_cliente"]),
                                cliente=normalizar_texto(fila["cliente"]),
                                referencia=normalizar_texto(fila["referencia"]),
                                descripcion_item=normalizar_texto(fila["descripcion_item"]),
                                cantidad=cantidad,
                                peso_kilo=a_decimal(fila["peso_kilo"]),
                                valor_neto=valor_neto,
                                tipo_documento=normalizar_texto(fila["tipo_documento"]),
                            )
                        except (KeyError, ValueError, TypeError) as exc:
                            raise ErrorFuenteMonteria(
                                f"Fila {numero} de facturas cia 3 inválida: {exc}."
                            ) from exc
                except UnicodeDecodeError as exc:
                    raise ErrorFuenteMonteria(
                        "La respuesta de facturas cia 3 no está codificada como texto válido."
                    ) from exc
        except httpx.TimeoutException as exc:
            raise ErrorFuenteMonteria(
                "SIESA facturas cia 3 superó el tiempo de espera configurado."
            ) from exc
        except httpx.HTTPError as exc:
            raise ErrorFuenteMonteria(
                "No fue posible consultar las facturas de la compañía 3 en SIESA."
            ) from exc

    def cerrar(self) -> None:
        if self._propio:
            self._cliente.close()
