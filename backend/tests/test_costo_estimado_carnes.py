"""Costo estimado para las ventas que SIESA todavía no acumuló (Carnes).

Medido el 2-dic-2026: `costos-razon-social` entrega `PrecioCosto = 0` en el
100 % de las filas `SIN ACUMULAR` (2 972 líneas del 1 y 2 de diciembre) y el
kardex de esos días no tiene salidas de venta: SIESA no les ha corrido el
costeo. Lo que sí existe es el costo que SIESA asignó la última vez que costeó
esa referencia en ese punto, y el último costo de entrada del kardex. Con eso
la ingesta estima el costo, lo marca, y la reingesta del día ya acumulado lo
reemplaza.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.costos_carnes_service import (
    FUENTE_FACTURACION_RECIENTE,
    FUENTE_ULTIMO_COSTO,
    CostoProvisionalCarnes,
)
from app.application.services.ingesta_service import IngestaService
from app.application.services.reportes_service import FiltrosReporte, ReportesService
from app.domain.enums import FuenteIngesta
from app.domain.puertos import LineaVenta
from app.infrastructure.models.mixins import ahora_utc
from app.infrastructure.models.ultimo_costo import UltimoCostoEntrada
from app.infrastructure.models.venta import VentaLinea
from tests.conftest import PERIODO, PUNTO_AJENO, PUNTO_PROPIO, dar_venta, id_punto_venta

D = Decimal
DIA = date(2026, 8, 10)


def _guardar_ultimo_costo(sesion: Session, co: str, referencia: str, unitario: str) -> None:
    sesion.add(
        UltimoCostoEntrada(
            punto_venta_id=id_punto_venta(sesion, co),
            referencia=referencia,
            fecha=date(2026, 8, 1),
            bodega=f"{co}01",
            tipo_docto="EIN",
            nro_docto=1,
            cantidad=D("10"),
            costo_total=D(unitario) * 10,
            costo_unitario=D(unitario),
            actualizado_en=ahora_utc(),
        )
    )
    sesion.commit()


def test_el_costo_vigente_es_el_ultimo_que_siesa_asigno_al_par_y_si_no_el_ultimo_costo(
    sesion: Session, estructura: None
) -> None:
    # Propio, 1001: el día 3 costó $30.000/kg; el día 8 (dos líneas) $32.000/kg → gana el 8.
    dar_venta(
        sesion, PUNTO_PROPIO, "RES", 3, "500000", costo="300000", kilos="10", referencia="1001"
    )
    dar_venta(sesion, PUNTO_PROPIO, "RES", 8, "200000", costo="96000", kilos="3", referencia="1001")
    dar_venta(sesion, PUNTO_PROPIO, "RES", 8, "100000", costo="64000", kilos="2", referencia="1001")
    # Ajeno, 1001: otro costo en otro punto; no se mezclan.
    dar_venta(
        sesion, PUNTO_AJENO, "RES", 5, "400000", costo="250000", kilos="10", referencia="1001"
    )
    # Propio, 1002: solo una línea sin costo → no cuenta; queda el último costo de entrada.
    dar_venta(sesion, PUNTO_PROPIO, "RES", 6, "100000", costo=None, kilos="4", referencia="1002")
    _guardar_ultimo_costo(sesion, PUNTO_PROPIO, "1002", "21000")
    # Propio, 1003: costo cero afirmado por SIESA (DOMICILIO, servicios) → se estima en cero.
    dar_venta(sesion, PUNTO_PROPIO, "RES", 6, "100000", costo="0", kilos="4", referencia="1003")
    _guardar_ultimo_costo(sesion, PUNTO_PROPIO, "1003", "12000")  # un kardex suelto no lo pisa
    proveedor = CostoProvisionalCarnes(sesion)
    propio = id_punto_venta(sesion, PUNTO_PROPIO)
    ajeno = id_punto_venta(sesion, PUNTO_AJENO)

    estimado = proveedor.costo_unitario(propio, "1001", DIA)
    assert estimado is not None
    assert estimado.unitario == D("32000.00")
    assert estimado.fuente == FUENTE_FACTURACION_RECIENTE

    assert proveedor.costo_unitario(ajeno, "1001 ", DIA) == proveedor.costo_unitario(
        ajeno, "1001", DIA
    )
    assert proveedor.costo_unitario(ajeno, "1001", DIA).unitario == D("25000.00")  # type: ignore[union-attr]

    respaldo = proveedor.costo_unitario(propio, "1002", DIA)
    assert respaldo is not None
    assert respaldo.unitario == D("21000.00")
    assert respaldo.fuente == FUENTE_ULTIMO_COSTO

    cero = proveedor.costo_unitario(propio, "1003", DIA)
    assert cero is not None
    assert cero.unitario == D("0.00") and cero.fuente == FUENTE_FACTURACION_RECIENTE
    assert proveedor.costo_unitario(propio, "9999", DIA) is None


def test_una_venta_costeada_fuera_de_la_ventana_no_cuenta(
    sesion: Session, estructura: None
) -> None:
    dar_venta(
        sesion, PUNTO_PROPIO, "RES", 1, "500000", costo="300000", kilos="10", referencia="1001"
    )

    proveedor = CostoProvisionalCarnes(sesion)
    assert proveedor.costo_unitario(id_punto_venta(sesion, PUNTO_PROPIO), "1001", DIA) is not None
    # 46 días después del 1 de agosto ya quedó fuera de la ventana de 45.
    proveedor = CostoProvisionalCarnes(sesion)
    assert (
        proveedor.costo_unitario(id_punto_venta(sesion, PUNTO_PROPIO), "1001", date(2026, 9, 16))
        is None
    )


class FuenteFalsa:
    """Una fuente de venta en memoria con las líneas que se le den."""

    nombre = "fuente falsa"

    def __init__(self, lineas: list[LineaVenta]) -> None:
        self._lineas = lineas

    def obtener_ventas(self, desde: date, hasta: date) -> Iterator[LineaVenta]:
        yield from self._lineas


def _linea(
    co: str,
    referencia: str,
    kilos: str,
    *,
    costo: str | None = None,
    pendiente: bool = False,
    fila: int = 1,
) -> LineaVenta:
    return LineaVenta(
        centro_operacion=co,
        fecha=DIA,
        valor_subtotal=D("100000"),
        costo_promedio=D(costo) if costo is not None else None,
        costo_pendiente=pendiente,
        cantidad_inv=D(kilos),
        categoria_siesa="0001 - RES",
        margen_siesa=D("100"),
        referencia=referencia,
        desc_item="LOMO",
        fila_origen=fila,
    )


def _ingerir(sesion: Session, lineas: list[LineaVenta]) -> None:
    IngestaService(sesion, "carnes")._correr(  # el motor, sin pasar por la API de SIESA
        FuenteFalsa(lineas),
        fuente=FuenteIngesta.SIESA,
        desde=DIA,
        hasta=DIA,
        origen="prueba",
        usuario=None,
    )
    sesion.commit()


@pytest.fixture
def sin_documentos(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.application.services import ingesta_service

    monkeypatch.setattr(ingesta_service, "sincronizar_documentos_diarios", lambda *_a, **_k: None)


def _historia(sesion: Session) -> None:
    """El día 3, SIESA costeó 1001 en el propio a $30.000/kg."""
    dar_venta(
        sesion, PUNTO_PROPIO, "RES", 3, "500000", costo="300000", kilos="10", referencia="1001"
    )


def _lineas_del_dia(sesion: Session) -> list[VentaLinea]:
    return list(
        sesion.scalars(select(VentaLinea).where(VentaLinea.fecha == DIA).order_by(VentaLinea.id))
    )


def test_la_linea_sin_acumular_entra_con_costo_estimado_y_marcado(
    sesion: Session, estructura: None, sin_documentos: None
) -> None:
    _historia(sesion)
    _ingerir(
        sesion,
        [
            _linea(PUNTO_PROPIO, "1001", "2.5", pendiente=True, fila=1),
            _linea(PUNTO_PROPIO, "1001", "1", costo="29000", fila=2),  # acumulada: manda SIESA
            _linea(PUNTO_PROPIO, "1001", "1", fila=3),  # acumulada sin costo: NULL
            _linea(PUNTO_PROPIO, "7777", "1", pendiente=True, fila=4),  # sin con qué estimar
        ],
    )

    lineas = _lineas_del_dia(sesion)
    assert [(fila.costo_promedio, fila.costo_estimado) for fila in lineas] == [
        (D("75000.00"), True),
        (D("29000.00"), False),
        (None, False),
        (None, False),
    ]
    assert lineas[0].margen_siesa is None, "el 100 % de SIESA sin costo no se conserva"
    assert lineas[1].margen_siesa == D("100.00")

    corrida = IngestaService(sesion).listar_corridas(1)[0]
    assert corrida.mensaje is not None and "1 líneas sin acumular" in corrida.mensaje
    rechazos = IngestaService(sesion).rechazos(corrida.id)
    assert any("sin costo con qué estimar" in r.motivo and r.valor == "7777" for r in rechazos)


def test_reingerir_el_dia_acumulado_reemplaza_el_estimado_por_el_real(
    sesion: Session, estructura: None, sin_documentos: None
) -> None:
    _historia(sesion)
    _ingerir(sesion, [_linea(PUNTO_PROPIO, "1001", "2", pendiente=True)])
    _ingerir(sesion, [_linea(PUNTO_PROPIO, "1001", "2", costo="58000")])

    lineas = _lineas_del_dia(sesion)
    assert len(lineas) == 1
    assert lineas[0].costo_promedio == D("58000.00")
    assert lineas[0].costo_estimado is False


def test_un_estimado_previo_no_sirve_de_historia_para_estimar(
    sesion: Session, estructura: None, sin_documentos: None
) -> None:
    """Estimar sobre estimados encadenaría el error sin que nadie lo note."""
    _historia(sesion)
    _ingerir(sesion, [_linea(PUNTO_PROPIO, "1001", "2", pendiente=True)])
    # Se borra la historia real: la única línea con costo que queda es la estimada.
    for fila in sesion.scalars(select(VentaLinea).where(VentaLinea.fecha != DIA)):
        sesion.delete(fila)
    sesion.commit()

    assert (
        CostoProvisionalCarnes(sesion).costo_unitario(
            id_punto_venta(sesion, PUNTO_PROPIO), "1001", DIA
        )
        is None
    )


def test_el_reporte_de_costos_cuenta_las_lineas_estimadas_aparte(
    sesion: Session, estructura: None, sin_documentos: None
) -> None:
    _historia(sesion)
    _ingerir(
        sesion,
        [
            _linea(PUNTO_PROPIO, "1001", "2", pendiente=True),
            _linea(PUNTO_PROPIO, "1001", "2", costo="58000"),
        ],
    )

    respuesta = ReportesService(sesion).costos(FiltrosReporte(periodo=PERIODO, hasta=DIA))

    # Día 3 (historia) + las dos del día 10.
    assert respuesta.consolidado.lineas == 3
    assert respuesta.consolidado.lineas_con_costo == 3
    assert respuesta.consolidado.lineas_costo_estimado == 1
    # El estimado entra en el costo: 300.000 + 60.000 + 58.000 sobre 700.000 de venta.
    assert respuesta.consolidado.costo == D("418000.00")
    assert respuesta.consolidado.margen_porcentaje == D("0.4029")
    assert respuesta.productos[0].lineas_costo_estimado == 1
