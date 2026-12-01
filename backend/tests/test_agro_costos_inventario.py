"""Foto de costos de inventario (Agropecuaria): captura, regla de bodega y cruce
con Costos y margen.

La fuente se sustituye por una falsa en memoria: lo que se prueba es la regla
—bodega preferida y respaldo, traducción referencia → código, servicios fuera,
costo ≤ 0 como «sin costo»— y cómo el reporte pone la cifra al lado del costo
de facturación, no la API de SIESA.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.agro_costos_service import AgroCostosService
from app.application.services.agro_reportes_service import AgroReportesService, FiltrosAgro
from app.application.services.periodos import obtener_o_crear_periodo
from app.core.config import obtener_settings
from app.domain.enums import Medida
from app.infrastructure.fuentes.agro_costos import (
    BodegaSiesa,
    DetalleItemSiesa,
    MovimientoInventario,
    ProductoSiesa,
)
from app.infrastructure.fuentes.agropecuaria import ErrorFuenteAgro
from app.infrastructure.models.agro_costos import (
    AgroCostoInventario,
    AgroItemSiesa,
    AgroUltimoCostoEntrada,
)
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension
from tests.conftest import PERIODO

ANIO, MES = (int(parte) for parte in PERIODO.split("-"))
DIA = date(ANIO, MES, 5)
#: detalle-item solo responde al corte de hoy: la foto siempre se toma hoy.
HOY = date.today()
PLANTA = "301"


@dataclass
class FuenteFalsa:
    """`detalle_item` responde según `(bodega, codigo)`; lo demás es fijo."""

    productos_por_ref: dict[str, ProductoSiesa]
    bodegas_por_co: dict[str, list[BodegaSiesa]]
    detalles: dict[tuple[str, str], DetalleItemSiesa]
    kardex: list[MovimientoInventario] = field(default_factory=list)
    llamadas: list[tuple[str, str, str]] = field(default_factory=list)
    fallar_detalle_de: set[str] = field(default_factory=set)
    fallar_kardex: bool = False

    def productos(self, consulta: str, fecha: date) -> list[ProductoSiesa]:
        # Como la API real: casa por subcadena, así que «1001» también trae «11001».
        return [p for p in self.productos_por_ref.values() if consulta in p.referencia]

    def bodegas(self, co: str) -> list[BodegaSiesa]:
        return self.bodegas_por_co.get(co, [])

    def movimientos(self, desde: date, hasta: date) -> list[MovimientoInventario]:
        if self.fallar_kardex:
            raise ErrorFuenteAgro("La API de SIESA respondió 503 en movimientos-inventario.")
        return [m for m in self.kardex if desde <= m.fecha <= hasta]

    def detalle_item(self, co: str, bodega: str, codigo: str, fecha: date) -> DetalleItemSiesa:
        self.llamadas.append((co, bodega, codigo))
        if codigo in self.fallar_detalle_de:
            raise ErrorFuenteAgro("La API de SIESA respondió 500 en detalle-item.")
        return self.detalles.get(
            (bodega, codigo),
            DetalleItemSiesa(
                codigo=codigo,
                bodega=bodega,
                existencia=Decimal("0"),
                costo_promedio=Decimal("0"),
                precio_venta=Decimal("58000"),
                tiene_costo=False,
                incluye_impuestos=False,
                avisos=("Sin registro de costo",),
            ),
        )


def _detalle(bodega: str, codigo: str, costo: str, precio: str = "58000") -> DetalleItemSiesa:
    return DetalleItemSiesa(
        codigo=codigo,
        bodega=bodega,
        existencia=Decimal("10"),
        costo_promedio=Decimal(costo),
        precio_venta=Decimal(precio),
        tiene_costo=True,
        incluye_impuestos=False,
        avisos=(),
    )


def _miembro(sesion: Session, tipo: TipoDimension, clave: str, nombre: str) -> AgroDimension:
    fila = AgroDimension(tipo=tipo.value, clave=clave, nombre=nombre)
    sesion.add(fila)
    sesion.flush()
    return fila


@pytest.fixture
def venta_agro(sesion: Session) -> dict[str, AgroDimension]:
    """Planta con tres líneas: LOMO FINO (bien), CANAL (bien) y un servicio."""
    periodo = obtener_o_crear_periodo(sesion, PERIODO)
    centro = _miembro(sesion, TipoDimension.CENTRO_OPERACION, PLANTA, "PLANTA")
    bienes = _miembro(sesion, TipoDimension.TIPO_ITEM, "BIENES", "BIENES")
    servicios = _miembro(sesion, TipoDimension.TIPO_ITEM, "SERVICIOS", "SERVICIOS")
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
    canal = _miembro(sesion, TipoDimension.ITEM, "2003", "CANAL DE CERDO")
    servicio = _miembro(sesion, TipoDimension.ITEM, "99007", "SERVICIO SACRIFICIO PORCINO")

    def linea(item: AgroDimension, tipo: AgroDimension, kilos: str, venta: str, costo: str) -> None:
        sesion.add(
            AgroVentaLinea(
                periodo_id=periodo.id,
                fecha=DIA,
                centro_id=centro.id,
                tipo_item_id=tipo.id,
                especie_id=comunes[TipoDimension.ESPECIE].id,
                tipo_comercial_id=comunes[TipoDimension.TIPO_COMERCIAL].id,
                grupo_id=comunes[TipoDimension.GRUPO].id,
                vendedor_id=comunes[TipoDimension.VENDEDOR].id,
                cliente_id=comunes[TipoDimension.CLIENTE].id,
                item_id=item.id,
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

    linea(lomo, bienes, "10", "540000", "283000")  # $28 300/kg de costo t470
    linea(canal, bienes, "100", "930000", "856000")
    linea(servicio, servicios, "50", "500000", "0")
    sesion.flush()
    return {"centro": centro, "lomo": lomo, "canal": canal, "servicio": servicio}


def _mov(
    fecha: date,
    tipo: str,
    nro: int,
    bodega: str,
    codigo: str,
    ref: str,
    naturaleza: str,
    cant: str,
    costo: str,
) -> MovimientoInventario:
    return MovimientoInventario(
        fecha=fecha,
        co=PLANTA,
        tipo_docto=tipo,
        nro_docto=nro,
        bodega=bodega,
        codigo=codigo,
        referencia=ref,
        descripcion="",
        naturaleza=naturaleza,
        cantidad=Decimal(cant),
        costo_total=Decimal(costo),
    )


def _fuente() -> FuenteFalsa:
    return FuenteFalsa(
        productos_por_ref={
            "1001": ProductoSiesa("1", "1001", "LOMO FINO", "KG"),
            "11001": ProductoSiesa("6205", "11001", "DELANTAL TPU AMARILLO", "UN"),
            "2003": ProductoSiesa("108", "2003", "CANAL DE CERDO", "KG"),
        },
        bodegas_por_co={
            PLANTA: [
                BodegaSiesa("30101", "CANALES", True),
                BodegaSiesa("30102", "PROCESO", False),
                BodegaSiesa("30103", "PLANTA TAT", False),
            ]
        },
        detalles={
            # LOMO FINO: la preferida (30103) lo tiene; las otras también pero no se miran.
            ("30103", "1"): _detalle("30103", "1", "51258.30"),
            ("30102", "1"): _detalle("30102", "1", "35000"),
            # CANAL: la preferida no registra costo y CANALES (la siguiente en
            # el orden de la API) sí; PROCESO trae un negativo que no se llega
            # a mirar.
            ("30102", "108"): _detalle("30102", "108", "-1300.18"),
            ("30101", "108"): _detalle("30101", "108", "8374"),
        },
        kardex=[
            # LOMO FINO: entrada real el 2, traslado el 4 (no cuenta aunque sea
            # posterior) y otra entrada real el 3 con número de documento mayor.
            _mov(date(ANIO, MES, 2), "EIN", 100, "30110", "1", "1001", "Entrada", "20", "800000"),
            _mov(
                date(ANIO, MES, 3), "EIN", 105, "30110", "1", "1001", "Entrada", "17.7", "815102.70"
            ),
            _mov(date(ANIO, MES, 4), "TRB", 900, "30103", "1", "1001", "Entrada", "17.7", "999999"),
            _mov(date(ANIO, MES, 4), "RMV", 901, "30103", "1", "1001", "Salida", "-4.4", "-199738"),
            # CANAL: dos entradas el mismo día; manda el número de documento mayor.
            _mov(
                date(ANIO, MES, 5), "EIN", 200, "30101", "108", "2003", "Entrada", "69.4", "610720"
            ),
            _mov(date(ANIO, MES, 5), "EIN", 201, "30101", "108", "2003", "Entrada", "80", "720000"),
            # Entrada con costo cero: no vale como último costo.
            _mov(date(ANIO, MES, 6), "EIN", 300, "30101", "108", "2003", "Entrada", "10", "0"),
        ],
    )


@pytest.fixture
def bodega_preferida(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Planta prefiere 30103, como en producción; se limpia la caché al salir."""
    monkeypatch.setenv("SIGREP_AGRO_COSTOS_BODEGAS", "301:30103")
    obtener_settings.cache_clear()
    yield
    obtener_settings.cache_clear()


def test_la_captura_usa_la_bodega_preferida_y_respalda_en_la_primera_con_costo(
    sesion: Session, venta_agro: dict[str, AgroDimension], bodega_preferida: None
) -> None:
    fuente = _fuente()

    resultado = AgroCostosService(sesion, fuente=fuente).capturar(HOY, DIA, DIA)

    assert resultado.productos == 2, "el servicio no tiene inventario y no se consulta"
    assert resultado.con_costo == 2
    assert resultado.sin_costo == 0
    assert resultado.sin_codigo == 0
    assert resultado.errores == 0
    assert resultado.bodegas == {"301": "30103"}

    filas = {fila.item_id: fila for fila in sesion.execute(select(AgroCostoInventario)).scalars()}
    lomo = filas[venta_agro["lomo"].id]
    assert (lomo.bodega, lomo.costo_promedio, lomo.tiene_costo) == (
        "30103",
        Decimal("51258.30"),
        True,
    )
    canal = filas[venta_agro["canal"].id]
    assert (canal.bodega, canal.costo_promedio) == ("30101", Decimal("8374.00"))
    assert venta_agro["servicio"].id not in filas

    # Referencia «1001» → código «1», no «6205» (que casa por subcadena en «11001»).
    codigos = {f.item_id: f.codigo for f in sesion.execute(select(AgroItemSiesa)).scalars()}
    assert codigos[venta_agro["lomo"].id] == "1"
    # La preferida primero; CANAL recorre 30103 → 30101 y para en la primera con costo.
    assert [b for co, b, c in fuente.llamadas if c == "1"] == ["30103"]
    assert [b for co, b, c in fuente.llamadas if c == "108"] == ["30103", "30101"]


def test_un_error_de_la_api_en_un_producto_no_tumba_la_captura(
    sesion: Session, venta_agro: dict[str, AgroDimension], bodega_preferida: None
) -> None:
    fuente = _fuente()
    fuente.fallar_detalle_de.add("108")

    resultado = AgroCostosService(sesion, fuente=fuente).capturar(HOY, DIA, DIA)

    assert resultado.con_costo == 1
    assert resultado.errores == 1
    assert "2003" in resultado.detalle_errores[0]


def test_repetir_la_captura_del_mismo_dia_reemplaza_la_foto_sin_duplicar(
    sesion: Session, venta_agro: dict[str, AgroDimension], bodega_preferida: None
) -> None:
    # LOMO FINO también vendido en Montería: dos filas de foto, un solo producto.
    monteria = _miembro(sesion, TipoDimension.CENTRO_OPERACION, "302", "MONTERIA")
    plantilla = sesion.execute(select(AgroVentaLinea)).scalars().first()
    assert plantilla is not None
    sesion.add(
        AgroVentaLinea(
            periodo_id=plantilla.periodo_id,
            fecha=DIA,
            centro_id=monteria.id,
            tipo_item_id=plantilla.tipo_item_id,
            especie_id=plantilla.especie_id,
            tipo_comercial_id=plantilla.tipo_comercial_id,
            grupo_id=plantilla.grupo_id,
            vendedor_id=plantilla.vendedor_id,
            cliente_id=plantilla.cliente_id,
            item_id=venta_agro["lomo"].id,
            valor_bruto=Decimal("100"),
            descuentos=Decimal("0"),
            valor_subtotal=Decimal("100"),
            total_neto=Decimal("100"),
            total_costo=Decimal("50"),
            kilos_total=Decimal("1"),
            cantidad_inv=Decimal("1"),
            lineas_facturadas=1,
            es_impuesto=False,
        )
    )
    sesion.flush()
    fuente = _fuente()
    fuente.bodegas_por_co["302"] = [BodegaSiesa("30202", "MONTERIA TAT", False)]
    fuente.detalles[("30202", "1")] = _detalle("30202", "1", "47891.46")

    servicio = AgroCostosService(sesion, fuente=fuente)
    primera = servicio.capturar(HOY, DIA, DIA)
    servicio.capturar(HOY, DIA, DIA)

    assert (primera.productos, primera.con_costo, primera.sin_costo) == (2, 2, 0)
    assert len(sesion.execute(select(AgroCostoInventario)).scalars().all()) == 3
    estado = servicio.estado()
    assert (estado.fecha, estado.productos, estado.con_costo) == (HOY, 2, 2)


def test_costos_margen_pone_el_costo_de_inventario_al_lado_del_de_facturacion(
    sesion: Session, venta_agro: dict[str, AgroDimension], bodega_preferida: None
) -> None:
    AgroCostosService(sesion, fuente=_fuente()).capturar(HOY, DIA, DIA)

    respuesta = AgroReportesService(sesion).costos_margen(
        FiltrosAgro(periodo=PERIODO, hasta=date(ANIO, MES, 28), medida=Medida.VALOR)
    )

    assert respuesta.costo_inventario is not None
    assert respuesta.costo_inventario.fecha == HOY
    assert respuesta.costo_inventario.productos_con_costo == 2
    por_clave = {fila.clave: fila for fila in respuesta.productos}

    lomo = por_clave["1001"]
    assert lomo.costo == Decimal("283000.00")
    assert lomo.costo_por_kilo == Decimal("28300.00")  # 283 000 ÷ 10 kg
    assert lomo.venta_por_kilo == Decimal("54000.00")
    assert lomo.costo_inventario_kilo == Decimal("51258.30")
    assert lomo.costo_inventario == Decimal("512583.00")  # 10 kg × 51 258,30
    assert lomo.precio_lista_kilo == Decimal("58000.00")
    assert lomo.diferencia_costo == Decimal("0.8112")  # +81 % frente a t470
    assert lomo.alerta_costo is True
    # Último ingreso real: la EIN del día 3 (815 102,70 ÷ 17,7 kg); el traslado
    # TRB del día 4, aunque posterior, no cuenta.
    assert lomo.ultimo_costo_kilo == Decimal("46051.00")
    assert lomo.ultimo_costo_fecha == date(ANIO, MES, 3)

    canal = por_clave["2003"]
    assert canal.costo_inventario_kilo == Decimal("8374.00")
    assert canal.diferencia_costo == Decimal("-0.0217")  # −2,2 %: dentro del umbral
    assert canal.alerta_costo is False
    # Dos EIN el mismo día: manda el documento 201 (720 000 ÷ 80 = 9 000); la
    # del día 6 con costo cero no vale.
    assert canal.ultimo_costo_kilo == Decimal("9000.00")
    assert canal.ultimo_costo_fecha == date(ANIO, MES, 5)

    servicio = por_clave["99007"]
    assert servicio.costo_inventario_kilo is None
    assert servicio.ultimo_costo_kilo is None
    assert servicio.alerta_costo is False

    # Los ejes que no son producto no llevan la columna.
    assert respuesta.consolidado.costo_inventario_kilo is None
    assert respuesta.consolidado.ultimo_costo_kilo is None
    assert all(c.costo_inventario_kilo is None for c in respuesta.centros)
    # Los productos anidados en su categoría sí.
    bienes = next(c for c in respuesta.categorias if c.clave == "BIENES")
    assert {p.clave: p.ultimo_costo_kilo for p in bienes.productos} == {
        "1001": Decimal("46051.00"),
        "2003": Decimal("9000.00"),
    }


def test_el_ultimo_costo_solo_avanza_y_un_kardex_caido_no_tumba_la_captura(
    sesion: Session, venta_agro: dict[str, AgroDimension], bodega_preferida: None
) -> None:
    fuente = _fuente()
    servicio = AgroCostosService(sesion, fuente=fuente)
    primera = servicio.capturar(HOY, DIA, DIA)
    assert primera.ultimo_costo == 2
    assert primera.errores == 0

    # Recapturar un rango anterior con un ingreso más viejo no retrocede el costo.
    fuente.kardex = [
        _mov(date(ANIO, MES, 1), "EIN", 50, "30110", "1", "1001", "Entrada", "10", "100000")
    ]
    servicio.capturar(HOY, date(ANIO, MES, 1), date(ANIO, MES, 1))
    fila = sesion.execute(
        select(AgroUltimoCostoEntrada).where(
            AgroUltimoCostoEntrada.item_id == venta_agro["lomo"].id
        )
    ).scalar_one()
    assert (fila.fecha, fila.nro_docto, fila.costo_unitario) == (
        date(ANIO, MES, 3),
        105,
        Decimal("46051.00"),
    )

    # Si el kardex falla, la foto se toma igual y el motivo queda anotado.
    fuente.fallar_kardex = True
    resultado = servicio.capturar(HOY, DIA, DIA)
    assert resultado.con_costo == 2
    assert resultado.errores == 1
    assert "kardex" in resultado.detalle_errores[0]


def test_una_foto_pedida_para_una_fecha_pasada_no_se_toma_pero_el_kardex_si(
    sesion: Session, venta_agro: dict[str, AgroDimension], bodega_preferida: None
) -> None:
    resultado = AgroCostosService(sesion, fuente=_fuente()).capturar(DIA, DIA, DIA)
    assert resultado.con_costo == 0
    assert resultado.ultimo_costo == 2
    assert resultado.errores == 1
    assert "solo responde al corte de hoy" in resultado.detalle_errores[0]
    assert sesion.execute(select(AgroCostoInventario)).scalars().all() == []


def test_sin_foto_el_reporte_sigue_igual_y_declara_que_no_hay_costo_de_inventario(
    sesion: Session, venta_agro: dict[str, AgroDimension]
) -> None:
    respuesta = AgroReportesService(sesion).costos_margen(
        FiltrosAgro(periodo=PERIODO, hasta=date(ANIO, MES, 28), medida=Medida.VALOR)
    )
    assert respuesta.costo_inventario is None
    assert all(p.costo_inventario_kilo is None for p in respuesta.productos)


def test_para_un_corte_manda_la_ultima_foto_anterior_o_la_primera_si_no_hay(
    sesion: Session, venta_agro: dict[str, AgroDimension]
) -> None:
    """Lectura pura de base: las fotos se siembran directamente porque la API
    solo deja tomarlas al corte de hoy."""
    for dia in (10, 20):
        sesion.add(
            AgroCostoInventario(
                fecha=date(ANIO, MES, dia),
                item_id=venta_agro["lomo"].id,
                centro_id=venta_agro["centro"].id,
                bodega="30103",
                tiene_costo=True,
                costo_promedio=Decimal("50000"),
                precio_lista=None,
                existencia=None,
                lista="001",
            )
        )
    sesion.flush()
    servicio = AgroCostosService(sesion, fuente=_fuente())

    assert servicio.fecha_foto(date(ANIO, MES, 15)) == date(ANIO, MES, 10)
    assert servicio.fecha_foto(date(ANIO, MES, 25)) == date(ANIO, MES, 20)
    assert servicio.fecha_foto(date(ANIO, MES, 1)) == date(ANIO, MES, 10)
