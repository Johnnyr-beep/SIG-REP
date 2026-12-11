"""Lista de precios por punto de venta: lectura de SIESA y recorte por alcance."""

from __future__ import annotations

from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.application.services.precios_pdv_service import armar_respuesta
from app.infrastructure.fuentes.precios_pdv import (
    ConfiguracionPreciosPdv,
    FuentePreciosPdv,
    ItemPrecios,
    limpiar_cache_precios_pdv,
)

FILA_SIESA = {
    "COMPANIA": 4,
    "REFERENCIA": "1979",
    "DESC_ITEM": "ANIVERSARIO COSTILLA   ",
    "UM": "KG  ",
    "PRECIO": None,
    "TPV_MALAMBO": 18500.0,
    "TPV_SOLEDAD": None,
    "PDV_LA93": 19000.0,
    "TPV_NUEVA": 17000.0,
    "CATEGORIA": "CERDO",
}


def test_fuente_pagina_y_descubre_columnas_de_lista() -> None:
    limpiar_cache_precios_pdv()
    llamadas: list[int] = []

    def responder(peticion: httpx.Request) -> httpx.Response:
        offset = int(peticion.url.params.get("offset", "0"))
        llamadas.append(offset)
        assert peticion.headers["Authorization"] == "abc"
        return httpx.Response(
            200,
            json={
                "data": [FILA_SIESA] if offset == 0 else [{**FILA_SIESA, "REFERENCIA": "2000"}],
                "has_more": offset == 0,
                "next_offset": 1 if offset == 0 else None,
            },
        )

    configuracion = ConfiguracionPreciosPdv(url_base="https://siesa.test", token=SecretStr("abc"))
    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        items, columnas = FuentePreciosPdv(configuracion, cliente).obtener(usar_cache=False)

    assert llamadas == [0, 1]
    assert columnas == ["TPV_MALAMBO", "TPV_SOLEDAD", "PDV_LA93", "TPV_NUEVA"]
    assert [i.referencia for i in items] == ["1979", "2000"]
    primero = items[0]
    assert primero.descripcion == "ANIVERSARIO COSTILLA"
    assert primero.unidad == "KG"
    assert primero.precio_base is None
    # Solo las listas con precio; la columna vacía no aparece en el ítem.
    assert primero.precios == {
        "TPV_MALAMBO": Decimal("18500.0"),
        "PDV_LA93": Decimal("19000.0"),
        "TPV_NUEVA": Decimal("17000.0"),
    }


def _item(referencia: str, compania: int = 4, **precios: str) -> ItemPrecios:
    return ItemPrecios(
        compania=compania,
        referencia=referencia,
        descripcion=f"ITEM {referencia}",
        unidad="KG",
        categoria="RES",
        precio_base=None,
        precios={k: Decimal(v) for k, v in precios.items()},
    )


def test_fusiona_la_misma_referencia_de_varias_companias() -> None:
    items = [
        _item("1", 6, TPV_CONCORD="300"),
        _item("1", 4, TPV_MALAMBO="100"),
        ItemPrecios(7, "1", "", "", "", None, {"TPV_OLAYA": Decimal("200")}),
    ]
    columnas = ["TPV_MALAMBO", "TPV_CONCORD", "TPV_OLAYA"]
    salida = armar_respuesta(items, columnas, {}, alcance=None, puntos_pedidos=None)
    assert len(salida.items) == 1
    unico = salida.items[0]
    assert unico.companias == [4, 6, 7]
    assert unico.descripcion == "ITEM 1"
    assert unico.precios == {
        "TPV_MALAMBO": Decimal("100"),
        "TPV_CONCORD": Decimal("300"),
        "TPV_OLAYA": Decimal("200"),
    }


def test_alcance_recorta_columnas_y_descarta_items_sin_precio_visible() -> None:
    items = [
        _item("1", TPV_MALAMBO="100", PDV_LA93="110"),
        _item("2", PDV_LA93="120"),
        _item("3", TPV_NUEVA="130"),
    ]
    columnas = ["TPV_MALAMBO", "PDV_LA93", "TPV_NUEVA"]
    nombres = {"402": "MALAMBO", "413": "LA93"}

    todo = armar_respuesta(items, columnas, nombres, alcance=None, puntos_pedidos=None)
    assert [lista.columna for lista in todo.listas] == columnas
    # Una columna desconocida se muestra con rótulo crudo y sin punto.
    assert todo.listas[2].etiqueta == "Tpv Nueva"
    assert todo.listas[2].codigo_co is None
    assert len(todo.items) == 3

    jefe = armar_respuesta(items, columnas, nombres, alcance={"402"}, puntos_pedidos=None)
    assert [lista.columna for lista in jefe.listas] == ["TPV_MALAMBO"]
    assert jefe.listas[0].punto_venta == "MALAMBO"
    assert [i.referencia for i in jefe.items] == ["1"]
    assert jefe.items[0].precios == {"TPV_MALAMBO": Decimal("100")}
    assert jefe.total_items_fuente == 3

    pedido = armar_respuesta(items, columnas, nombres, alcance=None, puntos_pedidos=["413"])
    assert [lista.columna for lista in pedido.listas] == ["PDV_LA93"]
    assert [i.referencia for i in pedido.items] == ["1", "2"]


def test_endpoint_respeta_alcance_del_jefe(
    cliente_http: TestClient, jefe_pdv: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [_item("1", TPV_MALAMBO="100", PDV_LA93="110"), _item("2", PDV_LA93="120")]

    class FuenteFalsa:
        def obtener(self, *, usar_cache: bool = True) -> tuple[list[ItemPrecios], list[str]]:
            return items, ["TPV_MALAMBO", "PDV_LA93"]

        def cerrar(self) -> None:
            pass

    monkeypatch.setattr("app.api.v1.reportes.FuentePreciosPdv", FuenteFalsa)
    respuesta = cliente_http.get("/api/v1/reportes/precios-pdv", headers=jefe_pdv)
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert [lista["codigo_co"] for lista in cuerpo["listas"]] == ["402"]
    assert [item["referencia"] for item in cuerpo["items"]] == ["1"]
    assert cuerpo["items"][0]["precios"] == {"TPV_MALAMBO": "100"}

    # Pedir un punto ajeno no amplía el alcance: queda sin columnas ni ítems.
    ajeno = cliente_http.get("/api/v1/reportes/precios-pdv?punto_venta=413", headers=jefe_pdv)
    assert ajeno.status_code == 200
    assert ajeno.json()["listas"] == [] and ajeno.json()["items"] == []
