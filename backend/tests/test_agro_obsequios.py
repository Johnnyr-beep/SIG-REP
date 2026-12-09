"""Obsequios de Agropecuaria: fuente paginada y agregados gerenciales."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.services.agro_ingesta_service import AgroIngestaService
from app.application.services.agro_obsequios_service import AgroObsequiosService
from app.application.services.periodos import obtener_o_crear_periodo
from app.core.errors import ErrorValidacion
from app.domain.enums import Rol
from app.infrastructure.fuentes.agro_obsequios import (
    ConfiguracionObsequios,
    ErrorFuenteObsequios,
    FuenteObsequios,
    LineaObsequio,
    limpiar_cache_obsequios,
)
from app.infrastructure.fuentes.agropecuaria import LineaAgro
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_ingesta import AgroCorridaIngesta
from app.infrastructure.models.agro_venta import AgroVentaLinea, solo_venta
from app.infrastructure.models.agro_vocabulario import TipoDimension
from app.infrastructure.models.usuario import UsuarioPermiso
from tests.conftest import _crear_usuario, autenticar


@pytest.fixture(autouse=True)
def _sin_cache() -> None:
    limpiar_cache_obsequios()


def _fila(periodo: int, item: int, nit: str, cantidad: str, costo: str, co: str = "301") -> dict:
    return {
        "Periodo": periodo,
        "Item": item,
        "Desc_Item": f"ITEM {item}",
        "UM": "KG  " if item % 2 else "U   ",
        "Nit_Cliente": nit,
        "Cliente": f"CLIENTE {nit}",
        "CO": co,
        "Cantidad": float(cantidad),
        "Costo": float(costo),
    }


def _fuente(responder) -> FuenteObsequios:  # type: ignore[no-untyped-def]
    cliente = httpx.Client(transport=httpx.MockTransport(responder), base_url="https://test.local")
    return FuenteObsequios(
        ConfiguracionObsequios("https://test.local", SecretStr("1-secreto")), cliente=cliente
    )


def test_fuente_pagina_con_offset_y_envia_contrato_real() -> None:
    llamadas: list[httpx.Request] = []

    def responder(request: httpx.Request) -> httpx.Response:
        llamadas.append(request)
        offset = int(request.url.params["offset"])
        if offset == 0:
            return httpx.Response(
                200,
                json={
                    "total": 3,
                    "has_more": True,
                    "next_offset": 2,
                    "data": [_fila(202601, 1, "A", "10", "100"), _fila(202601, 2, "B", "3", "30")],
                },
            )
        return httpx.Response(
            200, json={"total": 3, "has_more": False, "data": [_fila(202602, 1, "A", "5", "50")]}
        )

    filas = _fuente(responder).obtener(202601, 202602)

    assert [f.costo for f in filas] == [Decimal("100"), Decimal("30"), Decimal("50")]
    assert filas[0].unidad == "KG"
    assert filas[1].unidad == "U"
    assert len(llamadas) == 2
    assert llamadas[0].url.path == "/ventas/obsequios"
    assert llamadas[0].url.params["cia"] == "3"
    assert llamadas[0].url.params["periodo_inicio"] == "202601"
    assert llamadas[0].url.params["periodo_fin"] == "202602"
    assert llamadas[0].headers["Authorization"] == "secreto"
    assert llamadas[1].url.params["offset"] == "2"


def test_fuente_traduce_401_a_error_de_fuente() -> None:
    def responder(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="unauthorized")

    with pytest.raises(ErrorFuenteObsequios, match="SIGREP_SIESA_TOKEN"):
        _fuente(responder).obtener(202601, 202601)


class _FuentePrueba:
    def __init__(self, filas: list[LineaObsequio]) -> None:
        self.filas = filas

    def obtener(self, inicio: int, fin: int, *, usar_cache: bool = True) -> list[LineaObsequio]:
        return self.filas

    def cerrar(self) -> None:
        pass


def _linea(periodo: int, item: str, unidad: str, nit: str, co: str, cantidad: str, costo: str):
    return LineaObsequio(
        periodo=periodo,
        item=item,
        descripcion=f"ITEM {item}",
        unidad=unidad,
        nit=nit,
        cliente=f"CLIENTE {nit}",
        centro=co,
        cantidad=Decimal(cantidad),
        costo=Decimal(costo),
    )


def _centro(sesion: Session, clave: str, nombre: str) -> AgroDimension:
    fila = AgroDimension(tipo=TipoDimension.CENTRO_OPERACION.value, clave=clave, nombre=nombre)
    sesion.add(fila)
    sesion.flush()
    return fila


def _venta(sesion: Session, dia: date, centro: AgroDimension, importe: str) -> None:
    periodo = obtener_o_crear_periodo(sesion, dia.strftime("%Y-%m"))
    accesorios = {}
    for tipo in (
        TipoDimension.TIPO_ITEM,
        TipoDimension.ESPECIE,
        TipoDimension.TIPO_COMERCIAL,
        TipoDimension.GRUPO,
        TipoDimension.VENDEDOR,
        TipoDimension.CLIENTE,
        TipoDimension.ITEM,
    ):
        dim = AgroDimension(tipo=tipo.value, clave=f"{tipo.value}-{dia}", nombre=tipo.value)
        sesion.add(dim)
        sesion.flush()
        accesorios[tipo] = dim.id
    sesion.add(
        AgroVentaLinea(
            periodo_id=periodo.id,
            fecha=dia,
            centro_id=centro.id,
            tipo_item_id=accesorios[TipoDimension.TIPO_ITEM],
            especie_id=accesorios[TipoDimension.ESPECIE],
            tipo_comercial_id=accesorios[TipoDimension.TIPO_COMERCIAL],
            grupo_id=accesorios[TipoDimension.GRUPO],
            vendedor_id=accesorios[TipoDimension.VENDEDOR],
            cliente_id=accesorios[TipoDimension.CLIENTE],
            item_id=accesorios[TipoDimension.ITEM],
            cantidad_inv=Decimal("1"),
            kilos_total=Decimal("1"),
            valor_bruto=Decimal(importe),
            descuentos=Decimal("0"),
            valor_subtotal=Decimal(importe),
            total_neto=Decimal(importe),
            lineas_facturadas=1,
            es_impuesto=False,
        )
    )


def test_resumen_agrega_por_mes_item_cliente_y_compara_con_venta(sesion: Session) -> None:
    planta = _centro(sesion, "301", "PLANTA")
    monteria = _centro(sesion, "302", "MONTERIA")
    _venta(sesion, date(2026, 1, 10), planta, "1000")
    _venta(sesion, date(2026, 2, 10), monteria, "4000")
    sesion.flush()
    fuente = _FuentePrueba(
        [
            _linea(202601, "131", "KG", "900", "301", "10", "100"),
            _linea(202601, "6364", "U", "900", "301", "3", "30"),
            _linea(202602, "131", "KG", "800", "302", "20", "200"),
            # Fuera del rango pedido: la fuente puede devolver de más y se descarta.
            _linea(202603, "131", "KG", "800", "302", "1", "999"),
        ]
    )

    resumen = AgroObsequiosService(sesion, fuente).resumen("2026-01", "2026-02")

    assert resumen.total_costo == Decimal("330")
    assert resumen.total_kilos == Decimal("30")
    assert resumen.total_unidades == Decimal("3")
    assert resumen.clientes == 2
    assert resumen.items == 2
    assert resumen.venta == Decimal("5000")
    assert resumen.porcentaje_venta == Decimal("0.0660")
    assert [m.periodo for m in resumen.por_mes] == ["2026-01", "2026-02"]
    assert resumen.por_mes[0].costo == Decimal("130")
    assert resumen.por_mes[0].porcentaje_venta == Decimal("0.1300")
    assert resumen.por_item[0].clave == "131"
    assert resumen.por_item[0].unidad == "KG"
    assert resumen.por_item[0].contrapartes == 2
    assert resumen.por_cliente[0].clave == "800"
    assert resumen.por_centro[0].nombre == "MONTERIA"
    assert resumen.detalle[0].costo == Decimal("200")
    assert resumen.detalle[0].centro_nombre == "MONTERIA"
    assert [c.clave for c in resumen.centros] == ["301", "302"]


def test_resumen_filtra_por_centro_tambien_en_la_venta(sesion: Session) -> None:
    planta = _centro(sesion, "301", "PLANTA")
    monteria = _centro(sesion, "302", "MONTERIA")
    _venta(sesion, date(2026, 1, 10), planta, "1000")
    _venta(sesion, date(2026, 1, 11), monteria, "9000")
    sesion.flush()
    fuente = _FuentePrueba(
        [
            _linea(202601, "131", "KG", "900", "301", "10", "100"),
            _linea(202601, "131", "KG", "800", "302", "20", "200"),
        ]
    )

    resumen = AgroObsequiosService(sesion, fuente).resumen("2026-01", "2026-01", centro="301")

    assert resumen.total_costo == Decimal("100")
    assert resumen.venta == Decimal("1000")
    assert resumen.porcentaje_venta == Decimal("0.1000")
    assert len(resumen.detalle) == 1


def test_porcentaje_total_solo_cuenta_meses_con_venta(sesion: Session) -> None:
    planta = _centro(sesion, "301", "PLANTA")
    _venta(sesion, date(2026, 1, 10), planta, "1000")
    sesion.flush()
    fuente = _FuentePrueba(
        [
            _linea(202601, "131", "KG", "900", "301", "10", "100"),
            # Febrero no tiene venta ingerida: su costo no debe inflar el porcentaje.
            _linea(202602, "131", "KG", "900", "301", "10", "900"),
        ]
    )

    resumen = AgroObsequiosService(sesion, fuente).resumen("2026-01", "2026-02")

    assert resumen.total_costo == Decimal("1000")
    assert resumen.venta == Decimal("1000")
    assert resumen.porcentaje_venta == Decimal("0.1000")
    assert resumen.meses_sin_venta == 1
    assert resumen.por_mes[1].porcentaje_venta is None


def test_resumen_rechaza_rango_invertido_y_meses_vacios_sin_venta(sesion: Session) -> None:
    _centro(sesion, "301", "PLANTA")
    sesion.flush()
    servicio = AgroObsequiosService(sesion, _FuentePrueba([]))

    with pytest.raises(ErrorValidacion):
        servicio.resumen("2026-03", "2026-01")

    resumen = servicio.resumen("2025-12", "2026-01")
    assert [m.periodo for m in resumen.por_mes] == ["2025-12", "2026-01"]
    assert resumen.venta is None
    assert resumen.porcentaje_venta is None


def test_endpoint_lee_ambos_periodos_y_exige_permiso(
    cliente_http: TestClient, sesion: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    _centro(sesion, "301", "PLANTA")
    sesion.commit()
    monkeypatch.setattr(
        "app.application.services.agro_obsequios_service.FuenteObsequios",
        lambda: _FuentePrueba([_linea(202602, "131", "KG", "900", "301", "1", "10")]),
    )
    usuario = _crear_usuario(sesion, "consulta_obsequios", Rol.CONSULTA)
    sesion.add(UsuarioPermiso(usuario_id=usuario.id, codigo="PERMISO_AGRO_CONSULTAR_OBSEQUIOS"))
    sesion.commit()
    cabeceras = autenticar(cliente_http, "consulta_obsequios")

    respuesta = cliente_http.get(
        "/api/v1/agro/obsequios?periodo_inicio=2026-01&periodo_fin=2026-03", headers=cabeceras
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["periodo_inicio"] == "2026-01"
    assert cuerpo["periodo_fin"] == "2026-03"
    assert [m["periodo"] for m in cuerpo["por_mes"]] == ["2026-01", "2026-02", "2026-03"]
    assert cuerpo["total_costo"] == "10"

    sin_permiso = _crear_usuario(sesion, "consulta_tat", Rol.CONSULTA)
    sesion.add(UsuarioPermiso(usuario_id=sin_permiso.id, codigo="PERMISO_AGRO_CONSULTAR_TAT"))
    sesion.commit()
    negado = cliente_http.get(
        "/api/v1/agro/obsequios?periodo_inicio=2026-01&periodo_fin=2026-03",
        headers=autenticar(cliente_http, "consulta_tat"),
    )
    assert negado.status_code == 403


def _linea_agro(valor: str, cantidad: str, kilos: str, costo: str) -> LineaAgro:
    return LineaAgro(
        fecha=date(2026, 12, 1),
        co_id="301",
        centro_operacion="PLANTA",
        tipo_item_id="0001",
        tipo_item="BIENES",
        especie_id="1",
        especie="CERDO",
        tipo_comercial_id="1",
        tipo_comercial="CORTE",
        grupo_id=None,
        grupo=None,
        item_ref="131",
        item_desc="FRIJOLADA",
        cliente="CARNES SANTACRUZ SAS",
        codigo_vendedor="V1",
        nombre_vendedor="VENDEDOR UNO",
        cantidad_inv=Decimal(cantidad),
        kilos_total=Decimal(kilos),
        valor_bruto=Decimal(valor),
        descuentos=Decimal(0),
        valor_subtotal=Decimal(valor),
        total_neto=Decimal(valor),
        total_costo=Decimal(costo),
        utilidad_bruta=None,
        lineas_facturadas=1,
    )


class _FuenteVentas:
    nombre = "fuente de prueba"

    def __init__(self, lineas: list[LineaAgro]) -> None:
        self._lineas = lineas

    def obtener_ventas(self, desde: date, hasta: date) -> list[LineaAgro]:
        return self._lineas


def test_la_ingesta_marca_el_obsequio_y_los_reportes_lo_dejan_fuera(sesion: Session) -> None:
    """Un obsequio llega como venta con valor cero, cantidad y costo. Sin la
    marca sumaba kilos y costo: 613 kg y 1,5 millones de costo sobre una venta
    de cero hundían el margen del producto que se regaló."""
    fuente = _FuenteVentas(
        [
            _linea_agro("1000", "10", "10", "600"),  # venta real
            _linea_agro("0", "613.4", "613.4", "1550675.2"),  # obsequio
            _linea_agro("0", "0", "0", "0"),  # ruido del origen: valor y cantidad cero
        ]
    )
    salida = AgroIngestaService(sesion).ejecutar(
        date(2026, 12, 1), date(2026, 12, 1), fuente=fuente
    )
    sesion.commit()

    assert salida.aceptadas == 3
    mensaje = sesion.execute(
        select(AgroCorridaIngesta.mensaje).order_by(AgroCorridaIngesta.id.desc()).limit(1)
    ).scalar_one()
    assert "1 filas de obsequio" in (mensaje or "")
    marcas = sesion.execute(
        select(AgroVentaLinea.valor_subtotal, AgroVentaLinea.es_obsequio).order_by(
            AgroVentaLinea.id
        )
    ).all()
    assert [bool(m[1]) for m in marcas] == [False, True, False]

    kilos, costo = sesion.execute(
        select(func.sum(AgroVentaLinea.kilos_total), func.sum(AgroVentaLinea.total_costo)).where(
            solo_venta()
        )
    ).one()
    assert Decimal(kilos) == Decimal("10")
    assert Decimal(costo) == Decimal("600")
