"""El último costo de ingreso de Carnes: del kardex al reporte de costos.

Se comprueba lo propio de Carnes: la clave `(punto de venta, referencia)` sin
traducción de códigos, que solo cuentan las entradas de ingreso (no los
traslados), que una recaptura vieja no retrocede el costo vigente y que el
reporte lo pondera por kilos en el producto, el punto, el grupo y el
consolidado.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.application.services.costos_carnes_service import UltimoCostoCarnesService
from app.application.services.reportes_service import FiltrosReporte, ReportesService
from app.infrastructure.fuentes.agro_costos import MovimientoInventario
from tests.conftest import PERIODO, PUNTO_AJENO, PUNTO_PROPIO, dar_venta, id_punto_venta

D = Decimal
CORTE = date(2026, 8, 15)


def _mov(
    co: str,
    referencia: str,
    dia: date,
    cantidad: str,
    costo_total: str,
    *,
    tipo: str = "EIN",
    nro: int = 1,
    naturaleza: str = "Entrada",
) -> MovimientoInventario:
    return MovimientoInventario(
        fecha=dia,
        co=co,
        tipo_docto=tipo,
        nro_docto=nro,
        bodega=f"{co}01",
        codigo="1",
        referencia=referencia,
        descripcion=referencia,
        naturaleza=naturaleza,
        cantidad=D(cantidad),
        costo_total=D(costo_total),
    )


class FuenteFalsa:
    def __init__(self, kardex: list[MovimientoInventario]) -> None:
        self.kardex = kardex
        self.peticiones: list[tuple[date, date, tuple[int, ...], str | None]] = []

    def productos(self, consulta: str, fecha: date):  # type: ignore[no-untyped-def]
        return []

    def bodegas(self, co: str):  # type: ignore[no-untyped-def]
        return []

    def detalle_item(self, co: str, bodega: str, codigo: str, fecha: date):  # type: ignore[no-untyped-def]
        raise AssertionError("no se usa en carnes")

    def movimientos(
        self,
        desde: date,
        hasta: date,
        *,
        companias: Sequence[int] | None = None,
        tipo_docto: str | None = None,
    ) -> list[MovimientoInventario]:
        self.peticiones.append((desde, hasta, tuple(companias or ()), tipo_docto))
        return [m for m in self.kardex if m.tipo_docto == tipo_docto and desde <= m.fecha <= hasta]


def test_guarda_la_ultima_entrada_por_punto_y_referencia_y_solo_avanza(
    sesion: Session, estructura: None
) -> None:
    dar_venta(
        sesion, PUNTO_PROPIO, "RES", 10, "100000", kilos="10", referencia="1001", producto="LOMO"
    )
    dar_venta(
        sesion, PUNTO_AJENO, "RES", 10, "100000", kilos="10", referencia="1001", producto="LOMO"
    )
    kardex = [
        _mov(PUNTO_PROPIO, "1001", date(2026, 7, 20), "100", "3000000", nro=5),  # $30.000
        _mov(PUNTO_PROPIO, "1001", date(2026, 8, 3), "50", "1750000", nro=9),  # $35.000, la última
        _mov(PUNTO_PROPIO, "1001", date(2026, 8, 12), "20", "900000", tipo="TRE"),  # traslado: no
        _mov(PUNTO_AJENO, "1001", date(2026, 8, 5), "40", "1280000", tipo="EXC"),  # $32.000
    ]
    fuente = FuenteFalsa(kardex)
    servicio = UltimoCostoCarnesService(sesion, fuente)

    resultado = servicio.actualizar(date(2026, 8, 1), CORTE)

    # Tres tipos de ingreso, desde un mes antes del rango, con las compañías de carnes.
    assert [p[3] for p in fuente.peticiones] == ["EIN", "EXC", "EAC"]
    assert fuente.peticiones[0][0] == date(2026, 7, 1)
    assert fuente.peticiones[0][2] == (4, 6, 7)
    assert resultado.pares_con_costo == 2
    assert resultado.pares_actualizados == 2
    guardados = servicio.ultimos_costos()
    propio = guardados[(id_punto_venta(sesion, PUNTO_PROPIO), "1001")]
    assert propio.costo_unitario == D("35000.00")
    assert propio.fecha == date(2026, 8, 3)
    assert propio.tipo_docto == "EIN"

    # Recapturar julio no retrocede a los $30.000.
    servicio.actualizar(date(2026, 7, 1), date(2026, 7, 31))
    assert servicio.ultimos_costos()[(propio.punto_venta_id, "1001")].costo_unitario == D(
        "35000.00"
    )


def test_el_reporte_de_costos_pondera_el_ultimo_costo_por_kilos(
    sesion: Session, estructura: None
) -> None:
    # Propio: 10 kg de LOMO (último $35.000) y 30 kg de BOTA (último $20.000).
    # Ajeno: 10 kg de LOMO (último $31.000). CARNE sin entrada registrada.
    dar_venta(
        sesion,
        PUNTO_PROPIO,
        "RES",
        10,
        "500000",
        costo="350000",
        kilos="10",
        referencia="1001",
        producto="LOMO",
    )
    dar_venta(
        sesion,
        PUNTO_PROPIO,
        "RES",
        11,
        "750000",
        costo="600000",
        kilos="30",
        referencia="1003",
        producto="BOTA",
    )
    dar_venta(
        sesion,
        PUNTO_AJENO,
        "RES",
        10,
        "480000",
        costo="310000",
        kilos="10",
        referencia="1001",
        producto="LOMO",
    )
    dar_venta(
        sesion,
        PUNTO_AJENO,
        "RES",
        12,
        "220000",
        costo="180000",
        kilos="10",
        referencia="1004",
        producto="CARNE",
    )
    fuente = FuenteFalsa(
        [
            _mov(PUNTO_PROPIO, "1001", date(2026, 8, 3), "50", "1750000"),
            _mov(PUNTO_PROPIO, "1003", date(2026, 8, 6), "100", "2000000", tipo="EXC"),
            _mov(PUNTO_AJENO, "1001", date(2026, 8, 1), "10", "310000"),
        ]
    )
    UltimoCostoCarnesService(sesion, fuente).actualizar(date(2026, 8, 1), CORTE)
    sesion.commit()

    respuesta = ReportesService(sesion).costos(FiltrosReporte(periodo=PERIODO, hasta=CORTE))

    assert respuesta.ultimo_costo_actualizado_en is not None
    lomo = next(f for f in respuesta.productos if f.referencia == "1001")
    # (10 × 35.000 + 10 × 31.000) / 20
    assert lomo.ultimo_costo_kilo == D("33000.00")
    assert lomo.ultimo_costo_fecha == date(2026, 8, 3)
    assert lomo.ultimo_costo_cobertura == D("1.0000")
    assert lomo.costo_por_kilo == D("33000.00")  # (350.000 + 310.000) / 20
    carne = next(f for f in respuesta.productos if f.referencia == "1004")
    assert carne.ultimo_costo_kilo is None
    assert carne.ultimo_costo_cobertura == D("0.0000")

    propio = next(f for f in respuesta.puntos_venta if f.punto_venta == PUNTO_PROPIO)
    # (10 × 35.000 + 30 × 20.000) / 40
    assert propio.ultimo_costo_kilo == D("23750.00")
    ajeno = next(f for f in respuesta.puntos_venta if f.punto_venta == PUNTO_AJENO)
    assert ajeno.ultimo_costo_kilo == D("31000.00")
    assert ajeno.ultimo_costo_cobertura == D("0.5000")
    # Consolidado: (350.000 + 600.000 + 310.000) / 50 kg con costo; 60 kg en total.
    assert respuesta.consolidado.ultimo_costo_kilo == D("25200.00")
    assert respuesta.consolidado.ultimo_costo_cobertura == D("0.8333")


def test_sin_captura_las_columnas_de_ultimo_costo_van_vacias(
    sesion: Session, estructura: None
) -> None:
    dar_venta(
        sesion,
        PUNTO_PROPIO,
        "RES",
        10,
        "500000",
        costo="350000",
        kilos="10",
        referencia="1001",
        producto="LOMO",
    )

    respuesta = ReportesService(sesion).costos(FiltrosReporte(periodo=PERIODO, hasta=CORTE))

    assert respuesta.ultimo_costo_actualizado_en is None
    assert respuesta.productos[0].ultimo_costo_kilo is None
    assert respuesta.productos[0].ultimo_costo_cobertura is None
    assert respuesta.consolidado.costo_por_kilo == D("35000.00")
