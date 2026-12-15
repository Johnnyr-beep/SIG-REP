"""Días hábiles sugeridos por centro de operación de Agropecuaria.

Cada centro abre con un patrón distinto, y los datos lo dicen antes que
nadie: **Planta (301) factura de lunes a domingo**; **Montería (302) de lunes a
sábado**. Ninguno factura los festivos nacionales. Con eso, los días hábiles de
un mes se pueden proponer sin que alguien los cuente a mano cada vez:

    hábiles = días del mes que caen en el patrón del centro − festivos de Colombia

Es una **sugerencia**: la captura del usuario manda, porque el negocio sabe
cuándo cerró por inventario o abrió un festivo. Pero reemplaza al «28 fijo»
que se mostraba a un centro sin calendario, que no era de nadie.

Los festivos son los de la Ley 51 de 1983 (Ley Emiliani): fijos, los que se
trasladan al lunes siguiente y los que dependen de la Pascua. Se calculan,
no se tabulan, para que enero de cualquier año salga bien sin tocar código.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal

#: isoweekday de los días que abre cada centro; lo que no esté aquí abre toda la semana.
PATRON_SEMANAL: dict[str, frozenset[int]] = {
    "301": frozenset({1, 2, 3, 4, 5, 6, 7}),
    "302": frozenset({1, 2, 3, 4, 5, 6}),
}
TODA_LA_SEMANA = frozenset({1, 2, 3, 4, 5, 6, 7})


def pascua(anio: int) -> date:
    """Domingo de Pascua (algoritmo de Meeus/Jones/Butcher)."""
    a = anio % 19
    b, c = divmod(anio, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mes, dia = divmod(h + l_ - 7 * m + 114, 31)
    return date(anio, mes, dia + 1)


def _al_lunes(fecha: date) -> date:
    """Ley Emiliani: si no cae en lunes, se traslada al lunes siguiente."""
    return fecha + timedelta(days=(7 - fecha.isoweekday() + 1) % 7)


def festivos_colombia(anio: int) -> set[date]:
    fijos = {
        date(anio, 1, 1),
        date(anio, 5, 1),
        date(anio, 7, 20),
        date(anio, 8, 7),
        date(anio, 12, 8),
        date(anio, 12, 25),
    }
    trasladables = {
        date(anio, 1, 6),
        date(anio, 3, 19),
        date(anio, 6, 29),
        date(anio, 8, 15),
        date(anio, 10, 12),
        date(anio, 11, 1),
        date(anio, 11, 11),
    }
    p = pascua(anio)
    relativos_fijos = {p - timedelta(days=3), p - timedelta(days=2)}  # Jueves y Viernes Santo
    relativos_lunes = {p + timedelta(days=43), p + timedelta(days=64), p + timedelta(days=71)}
    return (
        fijos
        | {_al_lunes(f) for f in trasladables}
        | relativos_fijos
        | {_al_lunes(f) for f in relativos_lunes}
    )


def abre(centro: str, fecha: date) -> bool:
    """¿El centro abre ese día según su patrón y los festivos?"""
    patron = PATRON_SEMANAL.get(centro, TODA_LA_SEMANA)
    return fecha.isoweekday() in patron and fecha not in festivos_colombia(fecha.year)


def dias_habiles_sugeridos(centro: str, anio: int, mes: int) -> Decimal:
    total = monthrange(anio, mes)[1]
    return Decimal(sum(1 for d in range(1, total + 1) if abre(centro, date(anio, mes, d))))
