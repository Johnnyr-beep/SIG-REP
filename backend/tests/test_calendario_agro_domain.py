"""Festivos de Colombia y días hábiles sugeridos por centro agropecuario."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.domain.calendario_agro import dias_habiles_sugeridos, festivos_colombia, pascua


def test_festivos_2026_incluyen_fijos_trasladados_y_de_pascua() -> None:
    festivos = festivos_colombia(2026)
    assert pascua(2026) == date(2026, 4, 5)
    # Fijos
    assert {date(2026, 1, 1), date(2026, 12, 8), date(2026, 12, 25)} <= festivos
    # Trasladados al lunes: Reyes (6 ene, martes) → 12 ene; San José (19 mar, jueves) → 23 mar.
    assert date(2026, 1, 12) in festivos and date(2026, 1, 6) not in festivos
    assert date(2026, 3, 23) in festivos
    # Semana Santa y los de Pascua trasladados: Ascensión (+43 → lunes 18 may).
    assert {date(2026, 4, 2), date(2026, 4, 3), date(2026, 5, 18)} <= festivos
    assert len(festivos) == 18


def test_dias_habiles_sugeridos_segun_patron_del_centro() -> None:
    # Diciembre 2026: 31 días; festivos 8 (martes) y 25 (viernes); domingos 6, 13, 20, 27.
    assert dias_habiles_sugeridos("301", 2026, 12) == Decimal("29")
    assert dias_habiles_sugeridos("302", 2026, 12) == Decimal("25")
    # Un centro desconocido abre toda la semana.
    assert dias_habiles_sugeridos("999", 2026, 12) == Decimal("29")
