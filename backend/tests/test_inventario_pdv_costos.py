"""El inventario por punto de venta: costo promedio **del punto** y último costo.

SIESA entrega una fila por bodega con su propio costo promedio; el punto de
venta puede tener varias. La pantalla publica el promedio ponderado por
existencia de todas ellas —no el de una bodega cualquiera ni un blanco por
conflicto— y, al lado, el último costo de ingreso del kardex.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.infrastructure import precalentador_inventario as precalentador
from app.infrastructure.fuentes.inventario_siesa import InventarioPdvCrudo
from app.infrastructure.models.ultimo_costo import UltimoCostoEntrada
from tests.conftest import PUNTO_PROPIO, id_punto_venta

COLUMNAS = (
    "Compania",
    "CO_Codigo",
    "CO_Descripcion",
    "Bodega_Codigo",
    "Item_Codigo",
    "Item_Referencia",
    "Item_Descripcion",
    "UM",
    "Cant_Existencia",
    "Cant_Salida_Sin_Conf",
    "Existencia_Actual",
    "Costo_Prom_Unit",
    "Costo_Prom_Total",
    "Fecha_Ult_Salida",
)


def _fila(
    bodega: str,
    existencia: str,
    unit: str,
    total: str,
    referencia: str = "1001",
    sin_confirmar: str = "0.0000",
) -> dict:
    return {
        "Compania": "4",
        "CO_Codigo": PUNTO_PROPIO,
        "CO_Descripcion": "PDV MALAMBO",
        "Bodega_Codigo": bodega,
        "Item_Codigo": "3945",
        "Item_Referencia": referencia,
        "Item_Descripcion": "LOMO FINO",
        "UM": "KG",
        "Cant_Existencia": existencia,
        "Cant_Salida_Sin_Conf": sin_confirmar,
        "Existencia_Actual": str(Decimal(existencia) - Decimal(sin_confirmar)),
        "Costo_Prom_Unit": unit,
        "Costo_Prom_Total": total,
        "Fecha_Ult_Salida": "2026-08-14 00:00:00",
    }


@pytest.fixture(autouse=True)
def snapshot() -> None:
    precalentador.limpiar_cache_inventario()
    precalentador._cache = InventarioPdvCrudo(
        columnas=COLUMNAS,
        filas=(
            # Dos bodegas del mismo punto con costos distintos: 40 kg a $30.000 y
            # 10 kg a $40.000 → el punto tiene 50 kg a $32.000.
            # La vitrina ya vendió 12 kg que SIESA no ha acumulado.
            _fila("40201", "40.0000", "30000.0000", "1200000.0000", sin_confirmar="12.0000"),
            _fila("40202", "10.0000", "40000.0000", "400000.0000"),
            # Otra referencia sin costo en SIESA y sin entrada en el kardex.
            _fila("40201", "5.0000", "0.0000", "0.0000", referencia="1009"),
        ),
    )
    yield
    precalentador.limpiar_cache_inventario()


def test_el_punto_publica_el_costo_ponderado_y_el_ultimo_costo_del_kardex(
    sesion: Session, cliente_http: TestClient, admin: dict[str, str]
) -> None:
    sesion.add(
        UltimoCostoEntrada(
            punto_venta_id=id_punto_venta(sesion, PUNTO_PROPIO),
            referencia="1001",
            fecha=date(2026, 8, 12),
            bodega="40201",
            tipo_docto="EIN",
            nro_docto=77,
            cantidad=Decimal("100"),
            costo_total=Decimal("3300000"),
            costo_unitario=Decimal("33000"),
        )
    )
    sesion.commit()

    respuesta = cliente_http.get("/api/v1/inventario/pdv", headers=admin)

    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["actualizado_en"] is None  # el snapshot se inyectó sin descargar
    filas = {fila["referencia"]: fila for fila in cuerpo["filas"]}
    lomo = filas["1001"]
    assert lomo["existencia"] == "50.0000"
    assert lomo["salida_sin_confirmar"] == "12.0000"
    assert lomo["existencia_actual"] == "38.0000"
    # El costo promedio se pondera sobre la existencia acumulada, que es la que costeó SIESA.
    assert lomo["costo_promedio_instalacion"] == "32000.00"
    assert lomo["ultimo_costo_unitario"] == "33000.00"
    assert lomo["ultimo_costo_fecha"] == "2026-08-12"
    # Las dos columnas crudas de costo ya no viajan como atributos sueltos.
    assert "Costo_Prom_Unit" not in lomo["datos"]
    assert "Costo_Prom_Total" not in cuerpo["columnas"]
    otro = filas["1009"]
    # Costo cero en SIESA: existencia positiva pero costo total 0 → promedio 0.
    assert otro["costo_promedio_instalacion"] == "0.00"
    assert otro["ultimo_costo_unitario"] is None
