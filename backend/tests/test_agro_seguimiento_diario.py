"""Seguimiento de la venta diaria: canales, cortes, servicios y documentos por día."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.application.services.agro_reportes_service import AgroReportesService, FiltrosAgro
from app.application.services.periodos import obtener_o_crear_periodo
from app.domain.enums import Medida
from app.infrastructure.fuentes.agro_documentos import contar_documentos
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension
from tests.conftest import PERIODO

ANIO, MES = (int(parte) for parte in PERIODO.split("-"))


def test_cuenta_facturas_distintas_por_centro_y_dia_sin_traslados() -> None:
    filas = [
        {"Fecha": "2026-12-10T00:00:00", "Nro_documento": "301-1FE-1", "Tipo_documento": "FACTURA"},
        {"Fecha": "2026-12-10T00:00:00", "Nro_documento": "301-1FE-1", "Tipo_documento": "FACTURA"},
        {"Fecha": "2026-12-10T00:00:00", "Nro_documento": "301-1FE-2", "Tipo_documento": "FACTURA"},
        {"Fecha": "2026-12-10T00:00:00", "Nro_documento": "302-1FE-9", "Tipo_documento": "FACTURA"},
        {
            "Fecha": "2026-12-10T00:00:00",
            "Nro_documento": "301-TRB-5",
            "Tipo_documento": "TRASLADO",
        },
        {"Fecha": "2026-12-11T00:00:00", "Nro_documento": "301-1FE-3", "Tipo_documento": "FACTURA"},
        {"Fecha": "", "Nro_documento": "301-1FE-4", "Tipo_documento": "FACTURA"},
    ]
    assert contar_documentos(filas) == {
        ("301", date(2026, 12, 10)): 2,
        ("302", date(2026, 12, 10)): 1,
        ("301", date(2026, 12, 11)): 1,
    }


def _miembro(sesion: Session, tipo: TipoDimension, clave: str, nombre: str) -> AgroDimension:
    fila = AgroDimension(tipo=tipo.value, clave=clave, nombre=nombre)
    sesion.add(fila)
    sesion.flush()
    return fila


def test_seguimiento_reparte_el_dia_en_cuatro_clases_que_suman_el_total(sesion: Session) -> None:
    periodo = obtener_o_crear_periodo(sesion, PERIODO)
    fijas = {
        tipo: _miembro(sesion, tipo, "x", "X")
        for tipo in (
            TipoDimension.ESPECIE,
            TipoDimension.GRUPO,
            TipoDimension.VENDEDOR,
            TipoDimension.CLIENTE,
            TipoDimension.ITEM,
        )
    }
    planta = _miembro(sesion, TipoDimension.CENTRO_OPERACION, "301", "PLANTA")
    monteria = _miembro(sesion, TipoDimension.CENTRO_OPERACION, "302", "MONTERIA")
    bienes = _miembro(sesion, TipoDimension.TIPO_ITEM, "0001", "BIENES")
    servicios = _miembro(sesion, TipoDimension.TIPO_ITEM, "0002", "SERVICIOS")
    corte = _miembro(sesion, TipoDimension.TIPO_COMERCIAL, "0001", "CORTE")
    canal = _miembro(sesion, TipoDimension.TIPO_COMERCIAL, "0002", "CANAL")
    sacrificio = _miembro(sesion, TipoDimension.TIPO_COMERCIAL, "0004", "SACRIFICIO")
    subproducto = _miembro(sesion, TipoDimension.TIPO_COMERCIAL, "0003", "SUBPRODUCTO")

    lineas = (
        (planta, bienes, corte, 5, "100"),
        (planta, bienes, canal, 5, "200"),
        (planta, servicios, sacrificio, 5, "50"),
        # Un subproducto facturado como servicio cuenta como servicio.
        (planta, servicios, subproducto, 5, "10"),
        (planta, bienes, subproducto, 5, "40"),
        (planta, bienes, corte, 6, "300"),
        (monteria, bienes, corte, 5, "70"),
    )
    for centro, tipo_item, tipo_comercial, dia, venta in lineas:
        sesion.add(
            AgroVentaLinea(
                periodo_id=periodo.id,
                fecha=date(ANIO, MES, dia),
                centro_id=centro.id,
                tipo_item_id=tipo_item.id,
                especie_id=fijas[TipoDimension.ESPECIE].id,
                tipo_comercial_id=tipo_comercial.id,
                grupo_id=fijas[TipoDimension.GRUPO].id,
                vendedor_id=fijas[TipoDimension.VENDEDOR].id,
                cliente_id=fijas[TipoDimension.CLIENTE].id,
                item_id=fijas[TipoDimension.ITEM].id,
                valor_bruto=Decimal(venta),
                descuentos=Decimal("0"),
                valor_subtotal=Decimal(venta),
                total_neto=Decimal(venta),
                total_costo=Decimal("0"),
                kilos_total=Decimal("1"),
                cantidad_inv=Decimal("1"),
                lineas_facturadas=1,
                es_impuesto=False,
            )
        )
    sesion.flush()

    filtros = FiltrosAgro(
        periodo=PERIODO,
        desde=date(ANIO, MES, 5),
        hasta=date(ANIO, MES, 6),
        centros=None,
        medida=Medida.VALOR,
    )
    conteo = {("301", date(ANIO, MES, 5)): 7, ("302", date(ANIO, MES, 5)): 2}
    respuesta = AgroReportesService(sesion).seguimiento_diario(filtros, conteo)

    assert [c.centro for c in respuesta.centros] == ["301", "302"]
    dia5 = respuesta.centros[0].dias[0]
    assert (dia5.canales, dia5.cortes, dia5.servicios, dia5.otros, dia5.total) == (
        Decimal("200.00"),
        Decimal("100.00"),
        Decimal("60.00"),
        Decimal("40.00"),
        Decimal("400.00"),
    )
    assert dia5.documentos == 7
    dia6 = respuesta.centros[0].dias[1]
    assert (dia6.total, dia6.documentos) == (Decimal("300.00"), 0)
    assert respuesta.centros[0].acumulado.total == Decimal("700.00")
    assert respuesta.centros[0].acumulado.documentos == 7
    assert respuesta.centros[1].dias[0].total == Decimal("70.00")

    total5 = respuesta.total.dias[0]
    assert (total5.total, total5.documentos) == (Decimal("470.00"), 9)
    assert respuesta.total.acumulado.total == Decimal("770.00")

    sin_documentos = AgroReportesService(sesion).seguimiento_diario(filtros, None)
    assert sin_documentos.centros[0].dias[0].documentos is None
    assert sin_documentos.total.acumulado.documentos is None
