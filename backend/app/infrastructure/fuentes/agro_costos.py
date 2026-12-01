"""Costo promedio de inventario y precio de lista desde la API de consulta.

Tres endpoints de la familia `/carnes-frias/*` que, pese al prefijo, responden
para cualquier compañía (`empresa=3` es Agropecuaria):

- `GET /carnes-frias/productos?empresa&q&fecha&lista`: búsqueda por texto, que
  también casa con la **referencia**. Devuelve `codigo`, `descripcion`,
  `referencia`, `um`, `maneja_lote`; máximo 40 filas y `q` no puede ir vacío.
  La venta identifica el producto por `Item_Ref` (`1001`) y `detalle-item`
  exige el `codigo` (`1`), así que este endpoint es la traducción.
- `GET /carnes-frias/bodegas?empresa&co`: las bodegas de un centro.
- `GET /carnes-frias/detalle-item?empresa&co&bodega&item&fecha&lista[&lote]`:
  existencia, `costo_promedio`, `precio_venta`, `tiene_costo`,
  `incluye_impuestos`, `avisos`. **`bodega` es obligatoria** (422 sin ella),
  no admite varios ítems por llamada, con `lote` la valoración pasa a ser
  por bodega y lote (vacía para este uso) y **solo responde con `fecha` igual
  a hoy**: una fecha pasada devuelve 400 «solo estan disponibles al corte de
  hoy».
- `GET /ventas/movimientos-inventario?fecha_inicio&fecha_fin&compania&format=csv`:
  el **kardex** (t470) de documentos aprobados, fila a fila: fecha, tipo de
  documento (`EIN` entrada de inventario, `EXC`/`EAC`/`DEV` otras entradas,
  `TRA`/`TRB` traslados entre bodegas, `RMV` remisión de venta, `SAL`
  salida…), bodega, ítem, naturaleza, cantidad y costo total con signo. Una
  descarga por mes (nov-2026: 47 085 filas, 19 s). De aquí sale el **último
  costo de ingreso** de cada producto: la última entrada real —no traslado—
  del centro, `costo_total ÷ cantidad`.

Medido el 30-nov-2026: ~100 ms `productos`, ~150 ms `detalle-item`; con ocho
llamadas simultáneas, 16 productos en 0,7 s. El costo **cambia con la bodega**
(LOMO FINO: $35 000 canales, $51 258 proceso, $70 517 planta TAT) y trae
valores absurdos en algunas —negativos de millones, ceros—, por eso quien lo
consume guarda la bodega usada y trata `costo <= 0` como «sin costo».

Autenticación y dirección son las de `/ventas/agropecuaria`
(`ConfiguracionAgro`); el token nunca aparece en mensajes ni trazas.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Protocol, runtime_checkable

import httpx

from app.infrastructure.fuentes.agropecuaria import (
    ESTADOS_REINTENTABLES,
    ConfiguracionAgro,
    ErrorFuenteAgro,
)

RUTA_PRODUCTOS = "/carnes-frias/productos"
RUTA_BODEGAS = "/carnes-frias/bodegas"
RUTA_DETALLE = "/carnes-frias/detalle-item"
RUTA_MOVIMIENTOS = "/ventas/movimientos-inventario"

#: Tipos de documento que son **traslados entre bodegas**: mueven el mismo
#: inventario de un sitio a otro y no son un ingreso con costo nuevo.
TIPOS_TRASLADO = frozenset({"TRA", "TRB", "TRE"})


@dataclass(frozen=True, slots=True)
class ProductoSiesa:
    codigo: str
    referencia: str
    descripcion: str
    unidad: str | None


@dataclass(frozen=True, slots=True)
class BodegaSiesa:
    codigo: str
    descripcion: str
    maneja_lotes: bool


@dataclass(frozen=True, slots=True)
class DetalleItemSiesa:
    codigo: str
    bodega: str
    existencia: Decimal | None
    costo_promedio: Decimal
    precio_venta: Decimal | None
    tiene_costo: bool
    incluye_impuestos: bool
    avisos: tuple[str, ...]

    @property
    def costo_valido(self) -> bool:
        """Un costo positivo que la API confirma como registrado."""
        return self.tiene_costo and self.costo_promedio > 0


@dataclass(frozen=True, slots=True)
class MovimientoInventario:
    """Una fila del kardex (t470): entrada o salida de un ítem en una bodega."""

    fecha: date
    co: str
    tipo_docto: str
    nro_docto: int
    bodega: str
    codigo: str
    referencia: str
    descripcion: str
    #: `Entrada` o `Salida`.
    naturaleza: str
    #: Con signo: negativa en las salidas.
    cantidad: Decimal
    costo_total: Decimal

    @property
    def es_ingreso_real(self) -> bool:
        """Entrada con cantidad positiva que no es un traslado entre bodegas."""
        return (
            self.naturaleza.lower() == "entrada"
            and self.cantidad > 0
            and self.tipo_docto.upper() not in TIPOS_TRASLADO
        )

    @property
    def costo_unitario(self) -> Decimal | None:
        if self.cantidad == 0:
            return None
        return self.costo_total / self.cantidad


@runtime_checkable
class FuenteCostosAgro(Protocol):
    """Lo que el servicio de costos necesita; la implementación real es HTTP."""

    def productos(self, consulta: str, fecha: date) -> list[ProductoSiesa]: ...

    def bodegas(self, co: str) -> list[BodegaSiesa]: ...

    def detalle_item(self, co: str, bodega: str, codigo: str, fecha: date) -> DetalleItemSiesa: ...

    def movimientos(
        self,
        desde: date,
        hasta: date,
        *,
        companias: Sequence[int] | None = None,
        tipo_docto: str | None = None,
    ) -> list[MovimientoInventario]: ...


def _decimal(valor: object) -> Decimal | None:
    if valor is None:
        return None
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError):
        return None


class FuenteCostosSiesa:
    """Implementación HTTP de `FuenteCostosAgro` contra la API de consulta.

    Un `httpx.Client` por instancia, apto para usarse desde varios hilos: el
    servicio reparte los productos entre hilos y todos comparten el pool.
    """

    def __init__(self, configuracion: ConfiguracionAgro, lista: str) -> None:
        self._configuracion = configuracion
        self._lista = lista
        self._cliente = httpx.Client(
            base_url=configuracion.url_base,
            timeout=httpx.Timeout(
                connect=configuracion.timeout_conexion_seg,
                read=60.0,
                write=configuracion.timeout_conexion_seg,
                pool=configuracion.timeout_conexion_seg,
            ),
            follow_redirects=True,
            limits=httpx.Limits(max_connections=32, max_keepalive_connections=32),
        )

    def cerrar(self) -> None:
        self._cliente.close()

    # ── Endpoints ─────────────────────────────────────────────────────────────

    def productos(self, consulta: str, fecha: date) -> list[ProductoSiesa]:
        datos = self._get(
            RUTA_PRODUCTOS,
            {
                "empresa": str(self._configuracion.compania),
                "q": consulta,
                "fecha": fecha.strftime("%Y%m%d"),
                "lista": self._lista,
            },
        )
        filas = datos.get("data") if isinstance(datos, dict) else None
        if not isinstance(filas, list):
            raise ErrorFuenteAgro(f"{RUTA_PRODUCTOS} devolvió una respuesta sin «data».")
        return [
            ProductoSiesa(
                codigo=str(fila.get("codigo", "")).strip(),
                referencia=str(fila.get("referencia", "")).strip(),
                descripcion=str(fila.get("descripcion", "")).strip(),
                unidad=(str(fila["um"]).strip() or None) if fila.get("um") is not None else None,
            )
            for fila in filas
            if isinstance(fila, dict) and fila.get("codigo") is not None
        ]

    def bodegas(self, co: str) -> list[BodegaSiesa]:
        datos = self._get(RUTA_BODEGAS, {"empresa": str(self._configuracion.compania), "co": co})
        filas = datos.get("data") if isinstance(datos, dict) else None
        if not isinstance(filas, list):
            raise ErrorFuenteAgro(f"{RUTA_BODEGAS} devolvió una respuesta sin «data».")
        return [
            BodegaSiesa(
                codigo=str(fila.get("codigo", "")).strip(),
                descripcion=str(fila.get("descripcion", "")).strip(),
                maneja_lotes=bool(fila.get("maneja_lotes", False)),
            )
            for fila in filas
            if isinstance(fila, dict) and fila.get("codigo") is not None
        ]

    def detalle_item(self, co: str, bodega: str, codigo: str, fecha: date) -> DetalleItemSiesa:
        datos = self._get(
            RUTA_DETALLE,
            {
                "empresa": str(self._configuracion.compania),
                "co": co,
                "bodega": bodega,
                "item": codigo,
                "fecha": fecha.strftime("%Y%m%d"),
                "lista": self._lista,
            },
        )
        if not isinstance(datos, dict) or "costo_promedio" not in datos:
            raise ErrorFuenteAgro(f"{RUTA_DETALLE} devolvió una respuesta sin «costo_promedio».")
        avisos = datos.get("avisos")
        return DetalleItemSiesa(
            codigo=str(datos.get("codigo", codigo)).strip(),
            bodega=str(datos.get("bodega", bodega)).strip(),
            existencia=_decimal(datos.get("existencia")),
            costo_promedio=_decimal(datos.get("costo_promedio")) or Decimal("0"),
            precio_venta=_decimal(datos.get("precio_venta")),
            tiene_costo=bool(datos.get("tiene_costo", False)),
            incluye_impuestos=bool(datos.get("incluye_impuestos", False)),
            avisos=tuple(str(a) for a in avisos) if isinstance(avisos, list) else (),
        )

    # ── HTTP ──────────────────────────────────────────────────────────────────

    def movimientos(
        self,
        desde: date,
        hasta: date,
        *,
        companias: Sequence[int] | None = None,
        tipo_docto: str | None = None,
    ) -> list[MovimientoInventario]:
        """El kardex en el rango, en una sola descarga CSV.

        `format=csv` devuelve el rango entero sin paginar (nov-2026, compañía
        3: 47 085 filas, 6,7 MB, 19 s). Por defecto es la compañía de la
        configuración; `companias` pide varias a la vez —el parámetro va
        repetido, la API no admite listas separadas por coma— y `tipo_docto`
        recorta a un solo tipo de documento en el origen, que es como Carnes
        baja solo las entradas (2,5 MB) en vez del kardex entero (63 MB). Las
        filas con cantidad o costo ilegibles se descartan: son el dato de
        otro, no el nuestro.
        """
        cabeceras = {
            "Authorization": self._configuracion.cabeceras()["Authorization"],
            "Accept": "text/csv",
        }
        parametros: list[tuple[str, str | int | float | bool | None]] = [
            ("fecha_inicio", desde.isoformat()),
            ("fecha_fin", hasta.isoformat()),
            *(
                ("compania", str(compania))
                for compania in (companias or (self._configuracion.compania,))
            ),
            ("format", "csv"),
        ]
        if tipo_docto:
            parametros.append(("tipo_docto", tipo_docto))
        try:
            respuesta = self._cliente.get(
                RUTA_MOVIMIENTOS, params=parametros, headers=cabeceras, timeout=600.0
            )
        except httpx.HTTPError as exc:
            raise ErrorFuenteAgro(
                f"No se pudo leer {RUTA_MOVIMIENTOS} de la API de SIESA ({type(exc).__name__}).",
                reintentable=True,
            ) from None
        if respuesta.status_code >= 400:
            detalle = " ".join(respuesta.text.split())[:200]
            raise ErrorFuenteAgro(
                f"La API de SIESA respondió {respuesta.status_code} en {RUTA_MOVIMIENTOS}."
                + (f" Respuesta: {detalle}" if detalle else ""),
                reintentable=respuesta.status_code in ESTADOS_REINTENTABLES,
            )
        lector = csv.DictReader(io.StringIO(respuesta.text))
        columnas = {str(c).strip().lower(): c for c in (lector.fieldnames or []) if c}
        obligatorias = (
            "fecha",
            "co_docto",
            "tipo_docto",
            "nro_docto",
            "bodega",
            "item",
            "referencia",
            "naturaleza",
            "cantidad",
            "costo_total",
        )
        faltantes = [c for c in obligatorias if c not in columnas]
        if faltantes:
            raise ErrorFuenteAgro(
                f"{RUTA_MOVIMIENTOS} no trae las columnas {', '.join(faltantes)}."
            )

        def celda(fila: dict[str, str], nombre: str) -> str:
            return (fila.get(columnas[nombre]) or "").strip() if nombre in columnas else ""

        salida: list[MovimientoInventario] = []
        for fila in lector:
            cantidad = _decimal(celda(fila, "cantidad"))
            costo = _decimal(celda(fila, "costo_total"))
            try:
                fecha_mov = date.fromisoformat(celda(fila, "fecha")[:10])
            except ValueError:
                continue
            if cantidad is None or costo is None:
                continue
            try:
                nro = int(float(celda(fila, "nro_docto") or "0"))
            except ValueError:
                nro = 0
            salida.append(
                MovimientoInventario(
                    fecha=fecha_mov,
                    co=celda(fila, "co_docto"),
                    tipo_docto=celda(fila, "tipo_docto").upper(),
                    nro_docto=nro,
                    bodega=celda(fila, "bodega"),
                    codigo=celda(fila, "item"),
                    referencia=celda(fila, "referencia"),
                    descripcion=celda(fila, "desc_item"),
                    naturaleza=celda(fila, "naturaleza"),
                    cantidad=cantidad,
                    costo_total=costo,
                )
            )
        return salida

    def _get(self, ruta: str, parametros: dict[str, str]) -> object:
        cabeceras = {
            "Authorization": self._configuracion.cabeceras()["Authorization"],
            "Accept": "application/json",
        }
        try:
            respuesta = self._cliente.get(ruta, params=parametros, headers=cabeceras)
        except httpx.HTTPError as exc:
            raise ErrorFuenteAgro(
                f"No se pudo leer {ruta} de la API de SIESA ({type(exc).__name__}).",
                reintentable=True,
            ) from None
        if respuesta.status_code >= 400:
            detalle = " ".join(respuesta.text.split())[:200]
            raise ErrorFuenteAgro(
                f"La API de SIESA respondió {respuesta.status_code} en {ruta}."
                + (f" Respuesta: {detalle}" if detalle else ""),
                reintentable=respuesta.status_code in ESTADOS_REINTENTABLES,
                detalles={"estado": respuesta.status_code, "ruta": ruta},
            )
        try:
            return respuesta.json()
        except ValueError:
            raise ErrorFuenteAgro(f"{ruta} no devolvió JSON.") from None
