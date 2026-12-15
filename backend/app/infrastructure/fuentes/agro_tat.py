from __future__ import annotations

import csv
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from time import monotonic

import httpx
from pydantic import SecretStr

from app.core.errors import ErrorSigrep, ErrorValidacion
from app.domain.normalizacion import a_decimal, a_fecha, normalizar_texto

RUTA_VENTAS_TAT = "/ventas/facturas-agropecuaria-tat"
COMPANIA_AGROPECUARIA = 3
LIMITE_TAT = 5000
COLUMNAS_TAT = (
    "fecha_documento",
    "nro_documento",
    "tipo_comercial",
    "cliente_factura",
    "razon_social_cliente",
    "codigo_sucursal",
    "descripcion_sucursal",
    "direccion_sucursal",
    "cantidad_inv",
    "valor_subtotal",
)
#: Columna opcional con el centro de operación del documento.
COL_CO_DOCTO = "fac_id_co_docto"


class ErrorFuenteTat(ErrorSigrep):
    codigo = "fuente_agro_tat"
    http_status = 502


@dataclass(frozen=True, slots=True)
class LineaTat:
    fecha_documento: date
    nro_documento: str
    #: SIESA rotula la columna `tipo_comercial`, pero lo que entrega es el ítem
    #: de la factura en la forma `1331 - LOMO FINO* SI - 71391`.
    tipo_comercial: str | None
    cliente_factura: str | None
    razon_social_cliente: str | None
    codigo_sucursal: str | None
    descripcion_sucursal: str | None
    direccion_sucursal: str | None
    cantidad_inv: Decimal
    valor_subtotal: Decimal
    hora_documento: time | None = None
    #: `fac_id_co_docto` del CSV: el centro de operación que emitió la factura
    #: (`301` Planta, `302` Montería). El consecutivo `1FE-…` se repite entre
    #: centros, así que sin él una línea no se puede atribuir a uno solo.
    co_id: str | None = None


_TTL_CACHE_SEG = 600.0
_cache: dict[tuple[date, date], tuple[float, list[LineaTat]]] = {}
_bloqueo = threading.Lock()


def limpiar_cache_tat() -> None:
    """Solo para pruebas."""
    _cache.clear()


def _parsear_hora_documento(hora: object, fecha: object) -> time | None:
    hora_texto = normalizar_texto(hora)
    fecha_texto = normalizar_texto(fecha)

    if hora_texto:
        try:
            return time.fromisoformat(hora_texto)
        except ValueError:
            for formato in ("%I:%M:%S %p", "%I:%M %p"):
                try:
                    return datetime.strptime(hora_texto, formato).time()
                except ValueError:
                    continue

    if not fecha_texto or len(fecha_texto) <= 10:
        return None
    try:
        return (
            datetime.fromisoformat(fecha_texto.replace("Z", "+00:00")).time().replace(tzinfo=None)
        )
    except ValueError:
        pass
    for formato in (
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
    ):
        try:
            return datetime.strptime(fecha_texto, formato).time()
        except ValueError:
            continue
    return None


@dataclass(frozen=True, slots=True)
class ConfiguracionTat:
    url_base: str
    token: SecretStr
    cia: int = COMPANIA_AGROPECUARIA
    timeout_conexion_seg: float = 15.0
    timeout_lectura_seg: float = 600.0

    @classmethod
    def desde_settings(cls, settings: object) -> ConfiguracionTat:
        token = settings.siesa_token.get_secret_value().strip()  # type: ignore[attr-defined]
        url = settings.siesa_url_base.strip().rstrip("/")  # type: ignore[attr-defined]
        if not token or not url:
            raise ErrorValidacion("Configure SIGREP_SIESA_TOKEN y SIGREP_SIESA_URL_BASE.")
        return cls(url_base=url, token=SecretStr(token))


class FuenteVentasTat:
    def __init__(
        self,
        configuracion: ConfiguracionTat | None = None,
        cliente: httpx.Client | None = None,
    ) -> None:
        if configuracion is None:
            from app.core.config import obtener_settings

            configuracion = ConfiguracionTat.desde_settings(obtener_settings())
        self.configuracion = configuracion
        self._cliente = cliente or httpx.Client(
            timeout=httpx.Timeout(
                configuracion.timeout_lectura_seg,
                connect=configuracion.timeout_conexion_seg,
            )
        )
        self._propio = cliente is None

    def obtener_ventas(self, desde: date, hasta: date) -> list[LineaTat]:
        """Las líneas del rango, con caché de diez minutos por `(desde, hasta)`.

        El CSV de SIESA es una descarga completa (ignora `limit`) y una sola
        solicitud por rango tarda la mitad que pedir día por día; la caché deja
        cambiar el filtro de ítem en pantalla sin volver a SIESA.
        """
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

    def _descargar(self, desde: date, hasta: date) -> Iterator[LineaTat]:
        try:
            with self._cliente.stream(
                "GET",
                f"{self.configuracion.url_base}{RUTA_VENTAS_TAT}",
                headers={
                    "Authorization": self.configuracion.token.get_secret_value().removeprefix("1-")
                },
                params={
                    "fecha_inicio": desde.isoformat(),
                    "fecha_fin": hasta.isoformat(),
                    "cia": self.configuracion.cia,
                    "limit": LIMITE_TAT,
                    "format": "csv",
                },
            ) as respuesta:
                if respuesta.is_error:
                    raise ErrorFuenteTat(f"SIESA TAT respondió HTTP {respuesta.status_code}.")
                try:
                    registros = csv.DictReader(respuesta.iter_lines())
                    encabezados = [
                        (campo or "").lstrip("\ufeff").strip().lower()
                        for campo in registros.fieldnames or ()
                    ]
                    faltantes = [campo for campo in COLUMNAS_TAT if campo not in encabezados]
                    if faltantes:
                        recibidos = ", ".join(encabezados) or "ninguno"
                        raise ErrorFuenteTat(
                            "El CSV TAT no incluye columnas requeridas "
                            f"({', '.join(faltantes)}). Encabezados recibidos: {recibidos}."
                        )
                    registros.fieldnames = encabezados
                    for numero, fila in enumerate(registros, start=2):
                        try:
                            fecha_documento = a_fecha(fila["fecha_documento"])
                            cantidad_inv = a_decimal(fila["cantidad_inv"])
                            valor_subtotal = a_decimal(fila["valor_subtotal"])
                            if (
                                fecha_documento is None
                                or cantidad_inv is None
                                or valor_subtotal is None
                            ):
                                raise ValueError(
                                    "faltan fecha_documento, cantidad_inv o valor_subtotal"
                                )
                            yield LineaTat(
                                fecha_documento=fecha_documento,
                                hora_documento=_parsear_hora_documento(
                                    fila.get("hora_documento"), fila["fecha_documento"]
                                ),
                                nro_documento=normalizar_texto(fila["nro_documento"]) or "",
                                tipo_comercial=normalizar_texto(fila["tipo_comercial"]),
                                cliente_factura=normalizar_texto(fila["cliente_factura"]),
                                razon_social_cliente=normalizar_texto(fila["razon_social_cliente"]),
                                codigo_sucursal=normalizar_texto(fila["codigo_sucursal"]),
                                descripcion_sucursal=normalizar_texto(fila["descripcion_sucursal"]),
                                direccion_sucursal=normalizar_texto(fila["direccion_sucursal"]),
                                cantidad_inv=cantidad_inv,
                                valor_subtotal=valor_subtotal,
                                co_id=normalizar_texto(fila.get(COL_CO_DOCTO)),
                            )
                        except (KeyError, ValueError, TypeError) as exc:
                            raise ErrorFuenteTat(f"Fila TAT {numero} inválida: {exc}.") from exc
                except UnicodeDecodeError as exc:
                    raise ErrorFuenteTat(
                        "La respuesta TAT no está codificada como texto válido."
                    ) from exc
        except httpx.TimeoutException as exc:
            raise ErrorFuenteTat("SIESA TAT superó el tiempo de espera configurado.") from exc
        except httpx.HTTPError as exc:
            raise ErrorFuenteTat("No fue posible consultar las facturas TAT en SIESA.") from exc

    def cerrar(self) -> None:
        if self._propio:
            self._cliente.close()
