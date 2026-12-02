"""Costo estimado para las ventas que SIESA todavía no acumuló (Carnes).

Medido el 2-dic-2026: `costos-razon-social` entrega `PrecioCosto = 0` en el
100 % de las filas `SIN ACUMULAR` (2 972 líneas del 1 y 2 de diciembre) y el
kardex de esos días no tiene salidas de venta: SIESA no les ha corrido el
costeo. Lo que sí existe es el costo promedio vigente del ítem en cada punto
(`inventario-pdv`) y el último costo de entrada del kardex. Con eso la ingesta
estima el costo, lo marca, y la reingesta del día ya acumulado lo reemplaza.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.costos_carnes_service import (
    FUENTE_PROMEDIO_INVENTARIO,
    FUENTE_ULTIMO_COSTO,
    CostoProvisionalCarnes,
)
from app.application.services.ingesta_service import IngestaService
from app.application.services.reportes_service import FiltrosReporte, ReportesService
from app.domain.enums import FuenteIngesta
from app.domain.puertos import LineaVenta
from app.infrastructure.fuentes.inventario_siesa import InventarioPdvCrudo
from app.infrastructure.models.mixins import ahora_utc
from app.infrastructure.models.ultimo_costo import UltimoCostoEntrada
from app.infrastructure.models.venta import VentaLinea
from tests.conftest import PERIODO, PUNTO_AJENO, PUNTO_PROPIO, id_punto_venta

D = Decimal
DIA = date(2026, 8, 10)

COLUMNAS_INVENTARIO = (
    "Compania",
    "CO_Codigo",
    "Bodega_Codigo",
    "Item_Referencia",
    "Cant_Existencia",
    "Costo_Prom_Unit",
    "Costo_Prom_Total",
)


def _inventario(*filas: tuple[str, str, str, str, str]) -> InventarioPdvCrudo:
    """`(co, bodega, referencia, existencia, costo_total)` por fila."""
    return InventarioPdvCrudo(
        columnas=COLUMNAS_INVENTARIO,
        filas=tuple(
            {
                "Compania": "4",
                "CO_Codigo": co,
                "Bodega_Codigo": bodega,
                "Item_Referencia": referencia,
                "Cant_Existencia": existencia,
                "Costo_Prom_Unit": "",
                "Costo_Prom_Total": costo_total,
            }
            for co, bodega, referencia, existencia, costo_total in filas
        ),
    )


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


def test_el_costo_vigente_sale_del_inventario_ponderado_y_si_no_del_ultimo_costo(
    sesion: Session, estructura: None
) -> None:
    inventario = _inventario(
        # Dos bodegas del mismo punto: (300.000 + 160.000) / (10 + 5) = 30.666,67
        (PUNTO_PROPIO, "40201", "1001", "10", "300000"),
        (PUNTO_PROPIO, "40202", "1001", "5", "160000"),
        # Existencia negativa con costo negativo: descuadre, no aporta.
        (PUNTO_PROPIO, "40203", "1001", "-2", "-50000"),
        # `CO_Codigo` de cinco posiciones también resuelve el punto.
        ("41301", "41301", "1001", "4", "100000"),
        # Sin existencia: no hay promedio para 1002 en el propio.
        (PUNTO_PROPIO, "40201", "1002", "0", "0"),
    )
    _guardar_ultimo_costo(sesion, PUNTO_PROPIO, "1002", "21000")
    proveedor = CostoProvisionalCarnes(sesion, lambda: inventario)
    propio = id_punto_venta(sesion, PUNTO_PROPIO)
    ajeno = id_punto_venta(sesion, PUNTO_AJENO)

    estimado = proveedor.costo_unitario(propio, "1001")
    assert estimado is not None
    assert estimado.unitario == D("30666.67")
    assert estimado.fuente == FUENTE_PROMEDIO_INVENTARIO

    assert proveedor.costo_unitario(ajeno, "1001") == proveedor.costo_unitario(ajeno, "1001 ")
    assert proveedor.costo_unitario(ajeno, "1001").unitario == D("25000.00")  # type: ignore[union-attr]

    respaldo = proveedor.costo_unitario(propio, "1002")
    assert respaldo is not None
    assert respaldo.unitario == D("21000.00")
    assert respaldo.fuente == FUENTE_ULTIMO_COSTO

    assert proveedor.costo_unitario(propio, "9999") is None


def test_si_el_inventario_falla_se_sigue_con_el_ultimo_costo(
    sesion: Session, estructura: None
) -> None:
    def explotar() -> InventarioPdvCrudo:
        raise RuntimeError("SIESA no responde")

    _guardar_ultimo_costo(sesion, PUNTO_PROPIO, "1001", "33000")
    proveedor = CostoProvisionalCarnes(sesion, explotar)

    estimado = proveedor.costo_unitario(id_punto_venta(sesion, PUNTO_PROPIO), "1001")
    assert estimado is not None and estimado.fuente == FUENTE_ULTIMO_COSTO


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


def _ingerir(sesion: Session, lineas: list[LineaVenta], inventario: InventarioPdvCrudo) -> None:
    servicio = IngestaService(
        sesion, "carnes", costo_provisional=CostoProvisionalCarnes(sesion, lambda: inventario)
    )
    servicio._correr(  # el motor, sin pasar por la API de SIESA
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


def test_la_linea_sin_acumular_entra_con_costo_estimado_y_marcado(
    sesion: Session, estructura: None, sin_documentos: None
) -> None:
    inventario = _inventario((PUNTO_PROPIO, "40201", "1001", "10", "300000"))  # $30.000/kg
    _ingerir(
        sesion,
        [
            _linea(PUNTO_PROPIO, "1001", "2.5", pendiente=True, fila=1),
            _linea(PUNTO_PROPIO, "1001", "1", costo="29000", fila=2),  # acumulada: manda SIESA
            _linea(PUNTO_PROPIO, "1001", "1", fila=3),  # acumulada sin costo: NULL
            _linea(PUNTO_PROPIO, "7777", "1", pendiente=True, fila=4),  # sin con qué estimar
        ],
        inventario,
    )

    lineas = list(sesion.scalars(select(VentaLinea).order_by(VentaLinea.id)))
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
    inventario = _inventario((PUNTO_PROPIO, "40201", "1001", "10", "300000"))
    _ingerir(sesion, [_linea(PUNTO_PROPIO, "1001", "2", pendiente=True)], inventario)
    _ingerir(sesion, [_linea(PUNTO_PROPIO, "1001", "2", costo="58000")], inventario)

    lineas = list(sesion.scalars(select(VentaLinea)))
    assert len(lineas) == 1
    assert lineas[0].costo_promedio == D("58000.00")
    assert lineas[0].costo_estimado is False


def test_el_reporte_de_costos_cuenta_las_lineas_estimadas_aparte(
    sesion: Session, estructura: None, sin_documentos: None
) -> None:
    inventario = _inventario((PUNTO_PROPIO, "40201", "1001", "10", "300000"))
    _ingerir(
        sesion,
        [
            _linea(PUNTO_PROPIO, "1001", "2", pendiente=True),
            _linea(PUNTO_PROPIO, "1001", "2", costo="58000"),
        ],
        inventario,
    )

    respuesta = ReportesService(sesion).costos(FiltrosReporte(periodo=PERIODO, hasta=DIA))

    assert respuesta.consolidado.lineas == 2
    assert respuesta.consolidado.lineas_con_costo == 2
    assert respuesta.consolidado.lineas_costo_estimado == 1
    # El estimado entra en el costo: 60.000 + 58.000 sobre 200.000 de venta.
    assert respuesta.consolidado.costo == D("118000.00")
    assert respuesta.consolidado.margen_porcentaje == D("0.4100")
    assert respuesta.productos[0].lineas_costo_estimado == 1
