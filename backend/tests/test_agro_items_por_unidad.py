"""Ítems de Agropecuaria vendidos por unidad: kilos que no cuentan y precio por unidad.

SIESA mueve las vísceras completas en `U` y les asigna a `KilosTotal` un peso
nominal por unidad (23 kg la de res). El negocio las vende por unidad, así que
en SIGREP esos kilos no suman y su precio y costo se publican por unidad.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.application.services.agro_costos_service import AgroCostosService
from app.application.services.agro_reportes_service import AgroReportesService, FiltrosAgro
from app.application.services.inteligencia_gerencial_service import InteligenciaGerencialService
from app.application.services.periodos import obtener_o_crear_periodo
from app.domain.enums import Medida
from app.infrastructure.models.agro_costos import AgroItemSiesa, AgroUltimoCostoEntrada
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import EjeResumen, TipoDimension
from app.infrastructure.models.mixins import ahora_utc
from tests.conftest import PERIODO

D = Decimal
ANIO, MES = (int(parte) for parte in PERIODO.split("-"))
DIA = date(ANIO, MES, 5)
PLANTA = "301"


def _miembro(sesion: Session, tipo: TipoDimension, clave: str, nombre: str) -> AgroDimension:
    fila = AgroDimension(tipo=tipo.value, clave=clave, nombre=nombre)
    sesion.add(fila)
    sesion.flush()
    return fila


@pytest.fixture
def escenario(sesion: Session) -> dict[str, AgroDimension]:
    """Planta vende 10 kg de LOMO y 2 vísceras de res (SIESA: 23 kg cada una)."""
    periodo = obtener_o_crear_periodo(sesion, PERIODO)
    centro = _miembro(sesion, TipoDimension.CENTRO_OPERACION, PLANTA, "PLANTA")
    bienes = _miembro(sesion, TipoDimension.TIPO_ITEM, "BIENES", "BIENES")
    comunes = {
        tipo: _miembro(sesion, tipo, "SIN_DATO", "SIN DATO")
        for tipo in (
            TipoDimension.ESPECIE,
            TipoDimension.TIPO_COMERCIAL,
            TipoDimension.GRUPO,
            TipoDimension.VENDEDOR,
            TipoDimension.CLIENTE,
        )
    }
    lomo = _miembro(sesion, TipoDimension.ITEM, "1001", "LOMO FINO")
    viscera = _miembro(sesion, TipoDimension.ITEM, "1618", "VISCERA ROJA DE RES COMPLETA")
    viscera.vendido_por_unidad = True
    sesion.add_all(
        [
            AgroItemSiesa(item_id=lomo.id, codigo="1", descripcion="LOMO FINO", unidad="KG"),
            AgroItemSiesa(item_id=viscera.id, codigo="42", descripcion="VISCERA", unidad="U"),
        ]
    )

    def linea(item: AgroDimension, cantidad: str, kilos: str, venta: str, costo: str) -> None:
        sesion.add(
            AgroVentaLinea(
                periodo_id=periodo.id,
                fecha=DIA,
                centro_id=centro.id,
                tipo_item_id=bienes.id,
                especie_id=comunes[TipoDimension.ESPECIE].id,
                tipo_comercial_id=comunes[TipoDimension.TIPO_COMERCIAL].id,
                grupo_id=comunes[TipoDimension.GRUPO].id,
                vendedor_id=comunes[TipoDimension.VENDEDOR].id,
                cliente_id=comunes[TipoDimension.CLIENTE].id,
                item_id=item.id,
                valor_bruto=D(venta),
                descuentos=D("0"),
                valor_subtotal=D(venta),
                total_neto=D(venta),
                total_costo=D(costo),
                kilos_total=D(kilos),
                cantidad_inv=D(cantidad),
                lineas_facturadas=1,
                es_impuesto=False,
            )
        )

    linea(lomo, "10", "10", "540000", "283000")
    linea(viscera, "2", "46", "460000", "356000")  # $230.000 la unidad, costo $178.000
    sesion.add(
        AgroUltimoCostoEntrada(
            item_id=viscera.id,
            centro_id=centro.id,
            fecha=DIA,
            bodega="30101",
            tipo_docto="EIN",
            nro_docto=1,
            cantidad=D("10"),
            costo_total=D("1900000"),
            costo_unitario=D("190000"),  # por unidad: el kardex la mueve en U
            actualizado_en=ahora_utc(),
        )
    )
    sesion.commit()
    return {"centro": centro, "lomo": lomo, "viscera": viscera}


def _filtros(**extra: object) -> FiltrosAgro:
    return FiltrosAgro(periodo=PERIODO, hasta=DIA, **extra)  # type: ignore[arg-type]


def test_los_kilos_nominales_de_la_viscera_no_cuentan_y_su_precio_va_por_unidad(
    sesion: Session, escenario: dict[str, AgroDimension]
) -> None:
    reportes = AgroReportesService(sesion)

    costos = reportes.costos_margen(_filtros())
    por_clave = {f.clave: f for f in costos.productos}
    viscera = por_clave["1618"]
    assert viscera.unidad_medida == "UND"
    assert viscera.kilos == D("0.000"), "los 46 kg nominales de SIESA no son kilos pesados"
    assert viscera.cantidad == D("2.000")
    assert viscera.venta_por_kilo == D("230000.00"), "por unidad"
    assert viscera.costo_por_kilo == D("178000.00")
    assert viscera.ultimo_costo_kilo == D("190000.00"), "el kardex ya viene por unidad"
    lomo = por_clave["1001"]
    assert (lomo.unidad_medida, lomo.kilos, lomo.venta_por_kilo) == (
        "KG",
        D("10.000"),
        D("54000.00"),
    )
    # El consolidado solo tiene los kilos del lomo; la venta sí suma las dos.
    assert costos.consolidado.kilos == D("10.000")
    assert costos.consolidado.venta == D("1000000.00")
    assert costos.consolidado.unidad_medida == "KG"

    en_kilos = reportes.resumen(_filtros(medida=Medida.KILOS), EjeResumen.CENTRO_OPERACION)
    assert en_kilos.filas[0].venta == D("10.000")
    assert en_kilos.filas[0].kilos == D("10.000")


def test_la_alerta_de_precio_de_un_item_por_unidad_habla_en_unidades(
    sesion: Session, escenario: dict[str, AgroDimension]
) -> None:
    # A $230.000 la unidad deja 21 % sobre el último costo de $190.000: no hay
    # alerta. Se baja el precio a $180.000 para venderla por debajo del costo.
    linea = sesion.query(AgroVentaLinea).filter_by(item_id=escenario["viscera"].id).one()
    linea.valor_subtotal = linea.valor_bruto = linea.total_neto = D("360000")  # $180.000/und
    sesion.commit()

    respuesta = InteligenciaGerencialService(sesion).analizar(_filtros())

    alerta = next(a for a in respuesta.alertas.precio_costo if a.clave == "1618")
    assert alerta.unidad == "und"
    assert "/und" in alerta.detalle
    assert alerta.valor == D("180000.00") and alerta.referencia == D("190000.00")
    assert alerta.impacto == D("20000.00"), "(190.000 − 180.000) × 2 unidades"
    ranking = next(r for r in respuesta.rentabilidad if r.eje == "producto")
    fila = next(f for f in ranking.mejores + ranking.peores if f.clave == "1618")
    assert (fila.unidad_medida, fila.cantidad) == ("UND", D("2.000"))


def test_el_catalogo_de_items_por_unidad_y_su_interruptor(
    sesion: Session,
    escenario: dict[str, AgroDimension],
    cliente_http: TestClient,
    admin: dict[str, str],
) -> None:
    respuesta = cliente_http.get(
        "/api/v1/agro/items-por-unidad",
        params={"desde": str(DIA), "hasta": str(DIA)},
        headers={**admin, "X-SIGREP-Unidad": "agropecuaria"},
    )
    assert respuesta.status_code == 200, respuesta.text
    filas = {f["clave"]: f for f in respuesta.json()}
    assert "1001" not in filas, "un ítem en KG no es candidato"
    viscera = filas["1618"]
    assert viscera["unidad_siesa"] == "U"
    assert viscera["vendido_por_unidad"] is True
    assert viscera["kilos_por_unidad"] == "23.000"

    apagado = cliente_http.put(
        "/api/v1/agro/items-por-unidad/1618",
        json={"vendido_por_unidad": False},
        headers={**admin, "X-SIGREP-Unidad": "agropecuaria"},
    )
    assert apagado.status_code == 200, apagado.text
    assert apagado.json()["vendido_por_unidad"] is False
    sesion.expire_all()
    costos = AgroReportesService(sesion).costos_margen(_filtros())
    assert costos.consolidado.kilos == D("56.000"), "desmarcado, vuelven los kilos de SIESA"

    assert AgroCostosService(sesion).items_por_unidad(DIA, DIA)[0].clave == "1618"
    inexistente = cliente_http.put(
        "/api/v1/agro/items-por-unidad/9999",
        json={"vendido_por_unidad": True},
        headers={**admin, "X-SIGREP-Unidad": "agropecuaria"},
    )
    assert inexistente.status_code == 404
