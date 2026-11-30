"""Lector de la exportación contable de Avansat para Transantacruz.

Avansat exporta el movimiento de la cuenta 41450501 (*Servicio de transporte*)
como un libro con **una línea por remesa facturada**. La hoja empieza con un
encabezado libre de varias filas —título, fuente, totales de control— y en
algún punto aparece la fila de cabecera real:

    Fecha | Cliente | NIT | Tipo comprobante | Comprobante | Agencia |
    Tipo documento | Documento | Detalle | Saldo anterior | Débito | Crédito

La remesa **no tiene columna propia**: va dentro de `Detalle` con la forma
`FACTURA NRO. FE342, REMESA NRO. REM2910`. Y el centro de costo (la placa) no
viene en absoluto; esa asignación vive en SIGREP.

El lector no sabe de base de datos: entrega `LineaAvansat` ya tipadas y deja
las filas que no puede interpretar en `rechazos`, con fila, campo, valor y
motivo, para que la ingesta las apunte en la bitácora sin perder ninguna.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.errors import ErrorValidacion

#: Cabeceras que identifican la fila de títulos, normalizadas sin tildes ni
#: mayúsculas. Basta con que estén las obligatorias; el orden lo da el archivo.
_COLUMNAS_OBLIGATORIAS = ("fecha", "cliente", "nit", "tipo comprobante", "documento", "detalle")
_COLUMNAS_IMPORTE = ("debito", "credito")

_PATRON_REMESA = re.compile(r"REMESA\s+NRO\.?\s*([A-Z]*\s?\d+)", re.IGNORECASE)
_PATRON_CONSECUTIVO = re.compile(r"(\d+)\s*$")
_REVERSION = "REVERSION"


@dataclass(frozen=True, slots=True)
class LineaAvansat:
    """Una remesa dentro de una factura, tal como la contabilizó Avansat."""

    fila: int
    fecha: date
    cliente: str
    nit: str
    factura: str
    consecutivo: int | None
    remesa: str
    es_reversion: bool
    debito: Decimal
    credito: Decimal

    @property
    def neto(self) -> Decimal:
        return self.credito - self.debito


@dataclass(frozen=True, slots=True)
class RechazoAvansat:
    fila: int
    campo: str | None
    valor: object
    motivo: str


@dataclass(slots=True)
class LecturaAvansat:
    """Lo que salió de un archivo: líneas válidas y filas que no entraron."""

    lineas: list[LineaAvansat] = field(default_factory=list)
    rechazos: list[RechazoAvansat] = field(default_factory=list)
    #: Filas con algún contenido debajo de la cabecera, entren o no.
    leidas: int = 0


def leer_avansat(contenido: bytes) -> LecturaAvansat:
    """Lee el `.xlsx` completo. Lanza `ErrorValidacion` si no tiene la forma esperada."""
    from openpyxl import load_workbook

    try:
        libro = load_workbook(io.BytesIO(contenido), data_only=True, read_only=True)
    except Exception as exc:
        raise ErrorValidacion(
            "No se pudo abrir el libro: está dañado o incompleto. Vuelva a "
            "exportarlo desde Avansat y súbalo de nuevo."
        ) from exc

    try:
        hoja, fila_cabecera, columnas = _localizar_cabecera(libro)
        lectura = LecturaAvansat()
        for numero, fila in enumerate(
            hoja.iter_rows(min_row=fila_cabecera + 1, values_only=True), start=fila_cabecera + 1
        ):
            if not any(valor is not None and str(valor).strip() for valor in fila):
                continue
            lectura.leidas += 1
            _procesar(numero, fila, columnas, lectura)
        return lectura
    finally:
        libro.close()


# ── Interno ───────────────────────────────────────────────────────────────────


def _normalizar(texto: object) -> str:
    crudo = str(texto or "").strip().lower()
    for con, sin in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n")):
        crudo = crudo.replace(con, sin)
    return " ".join(crudo.split())


def _localizar_cabecera(libro: Any) -> tuple[Any, int, dict[str, int]]:
    """Busca, en cualquier hoja, la primera fila que tenga las columnas obligatorias."""
    for nombre in libro.sheetnames:
        hoja = libro[nombre]
        for numero, fila in enumerate(hoja.iter_rows(min_row=1, max_row=40, values_only=True), 1):
            columnas = {
                _normalizar(valor): indice
                for indice, valor in enumerate(fila)
                if valor is not None and str(valor).strip()
            }
            if all(col in columnas for col in _COLUMNAS_OBLIGATORIAS) and any(
                col in columnas for col in _COLUMNAS_IMPORTE
            ):
                return hoja, numero, columnas
    raise ErrorValidacion(
        "El libro no tiene la forma de la exportación de Avansat: no se encontró "
        "una fila de cabecera con Fecha, Cliente, NIT, Tipo comprobante, Documento, "
        "Detalle y Débito/Crédito."
    )


def _procesar(
    numero: int, fila: tuple[Any, ...], columnas: dict[str, int], lectura: LecturaAvansat
) -> None:
    def celda(nombre: str) -> Any:
        indice = columnas.get(nombre)
        return fila[indice] if indice is not None and indice < len(fila) else None

    def rechazar(campo: str | None, valor: object, motivo: str) -> None:
        lectura.rechazos.append(RechazoAvansat(numero, campo, valor, motivo))

    fecha = _a_fecha(celda("fecha"))
    if fecha is None:
        rechazar("fecha", celda("fecha"), "Fecha ilegible o vacía.")
        return

    cliente = " ".join(str(celda("cliente") or "").split()).upper()
    if not cliente:
        rechazar("cliente", None, "Cliente vacío.")
        return

    nit = re.sub(r"\D", "", str(celda("nit") or ""))
    if not nit:
        rechazar("nit", celda("nit"), "NIT vacío o sin dígitos.")
        return

    factura = " ".join(str(celda("documento") or "").split()).upper().replace(" ", "")
    if not factura:
        rechazar("documento", None, "Documento (número de factura) vacío.")
        return
    consecutivo_match = _PATRON_CONSECUTIVO.search(factura)
    consecutivo = int(consecutivo_match.group(1)) if consecutivo_match else None

    detalle = str(celda("detalle") or "")
    remesa_match = _PATRON_REMESA.search(detalle)
    if not remesa_match:
        rechazar("detalle", detalle[:120], "El detalle no indica el número de remesa.")
        return
    remesa = remesa_match.group(1).replace(" ", "").upper()

    debito = _a_decimal(celda("debito"))
    credito = _a_decimal(celda("credito"))
    if debito is None:
        rechazar("debito", celda("debito"), "Débito no numérico.")
        return
    if credito is None:
        rechazar("credito", celda("credito"), "Crédito no numérico.")
        return
    if debito == 0 and credito == 0:
        rechazar("credito", None, "Línea sin importe: débito y crédito en cero.")
        return

    tipo = _normalizar(celda("tipo comprobante")).upper()
    es_reversion = _REVERSION in tipo

    lectura.lineas.append(
        LineaAvansat(
            fila=numero,
            fecha=fecha,
            cliente=cliente,
            nit=nit,
            factura=factura,
            consecutivo=consecutivo,
            remesa=remesa,
            es_reversion=es_reversion,
            debito=debito,
            credito=credito,
        )
    )


def _a_fecha(valor: object) -> date | None:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor or "").strip()
    if not texto:
        return None
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto[:19], formato).date()
        except ValueError:
            continue
    return None


def _a_decimal(valor: object) -> Decimal | None:
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return Decimal(0)
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int | float | Decimal):
        return Decimal(str(valor))
    texto = str(valor).strip().replace("$", "").replace(" ", "")
    # Formato colombiano «1.234.567,89» o anglosajón «1,234,567.89».
    if "," in texto and "." in texto:
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".") if texto.count(",") == 1 else texto.replace(",", "")
    try:
        return Decimal(texto)
    except InvalidOperation:
        return None


def iterar_lineas(lectura: LecturaAvansat) -> Iterator[LineaAvansat]:
    yield from lectura.lineas
