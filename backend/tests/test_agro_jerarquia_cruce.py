"""Vendedor → cliente → producto: cada nivel suma sus hijos y nada se recorta."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.application.services.agro_reportes_service import AgroReportesService, FiltrosAgro
from app.application.services.periodos import obtener_o_crear_periodo
from app.domain.enums import Medida
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension
from tests.conftest import PERIODO

ANIO, MES = (int(parte) for parte in PERIODO.split("-"))


def _miembro(sesion: Session, tipo: TipoDimension, clave: str) -> AgroDimension:
    fila = AgroDimension(tipo=tipo.value, clave=clave, nombre=clave.upper())
    sesion.add(fila)
    sesion.flush()
    return fila


def _sembrar(sesion: Session) -> None:
    periodo = obtener_o_crear_periodo(sesion, PERIODO)
    fijas = {
        tipo: _miembro(sesion, tipo, "x")
        for tipo in (
            TipoDimension.CENTRO_OPERACION,
            TipoDimension.TIPO_ITEM,
            TipoDimension.ESPECIE,
            TipoDimension.TIPO_COMERCIAL,
            TipoDimension.GRUPO,
        )
    }
    vendedores = {c: _miembro(sesion, TipoDimension.VENDEDOR, c) for c in ("ana", "beto")}
    clientes = {c: _miembro(sesion, TipoDimension.CLIENTE, c) for c in ("c1", "c2")}
    items = {c: _miembro(sesion, TipoDimension.ITEM, c) for c in ("p1", "p2")}
    # (vendedor, cliente, producto, venta, kilos, costo): dos líneas de p1 para
    # la misma pareja comprueban que se agregan antes de armar el árbol.
    lineas = (
        ("ana", "c1", "p1", "100", "10", "60"),
        ("ana", "c1", "p1", "100", "10", "60"),
        ("ana", "c1", "p2", "200", "20", "100"),
        ("ana", "c2", "p1", "100", "5", "90"),
        ("beto", "c2", "p2", "600", "30", "300"),
    )
    for vendedor, cliente, item, venta, kilos, costo in lineas:
        sesion.add(
            AgroVentaLinea(
                periodo_id=periodo.id,
                fecha=date(ANIO, MES, 5),
                centro_id=fijas[TipoDimension.CENTRO_OPERACION].id,
                tipo_item_id=fijas[TipoDimension.TIPO_ITEM].id,
                especie_id=fijas[TipoDimension.ESPECIE].id,
                tipo_comercial_id=fijas[TipoDimension.TIPO_COMERCIAL].id,
                grupo_id=fijas[TipoDimension.GRUPO].id,
                vendedor_id=vendedores[vendedor].id,
                cliente_id=clientes[cliente].id,
                item_id=items[item].id,
                valor_bruto=Decimal(venta),
                descuentos=Decimal("0"),
                valor_subtotal=Decimal(venta),
                total_neto=Decimal(venta),
                total_costo=Decimal(costo),
                kilos_total=Decimal(kilos),
                cantidad_inv=Decimal(kilos),
                lineas_facturadas=1,
                es_impuesto=False,
            )
        )
    sesion.flush()


def test_jerarquia_suma_hacia_arriba_y_participa_sobre_el_corte(sesion: Session) -> None:
    _sembrar(sesion)
    filtros = FiltrosAgro(
        periodo=PERIODO, hasta=date(ANIO, MES, 28), centros=None, medida=Medida.VALOR
    )
    respuesta = AgroReportesService(sesion).jerarquia_cruce(filtros)

    assert respuesta.total.venta == Decimal("1100.00")
    assert respuesta.total.kilos == Decimal("75.000")
    assert respuesta.total.participacion == Decimal("1.0000")

    # Ordenados por venta: beto (600) antes que ana (500).
    assert [v.nombre for v in respuesta.vendedores] == ["BETO", "ANA"]
    ana = respuesta.vendedores[1]
    assert ana.venta == Decimal("500.00")
    assert ana.kilos == Decimal("45.000")
    # (500 − 310) / 500
    assert ana.margen_porcentaje == Decimal("0.3800")
    assert ana.participacion == Decimal("0.4545")

    assert [c.nombre for c in ana.hijos] == ["C1", "C2"]
    c1 = ana.hijos[0]
    assert c1.venta == Decimal("400.00")
    assert [(p.nombre, p.venta, p.kilos) for p in c1.hijos] == [
        ("P1", Decimal("200.00"), Decimal("20.000")),
        ("P2", Decimal("200.00"), Decimal("20.000")),
    ]
    # Los productos de un cliente suman la participación del cliente.
    assert sum(p.participacion or 0 for p in c1.hijos) == c1.participacion
    assert c1.hijos[0].hijos == []

    en_kilos = AgroReportesService(sesion).jerarquia_cruce(
        FiltrosAgro(periodo=PERIODO, hasta=date(ANIO, MES, 28), centros=None, medida=Medida.KILOS)
    )
    assert [v.nombre for v in en_kilos.vendedores] == ["ANA", "BETO"]
    assert en_kilos.vendedores[0].venta == Decimal("45.000")
    assert en_kilos.vendedores[0].participacion == Decimal("0.6000")
