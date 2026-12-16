"""Cumplimiento por línea de negocio: la tabla ejecutiva del negocio en vivo."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.application.services.agro_lineas_service import (
    AgroLineasNegocioService,
    coincide_vendedor,
)
from app.application.services.periodos import obtener_o_crear_periodo
from app.infrastructure.models.agro_dimensiones import AgroDimension
from app.infrastructure.models.agro_presupuesto import AgroCalendario
from app.infrastructure.models.agro_presupuesto_mensual import AgroPptoMensualEjecutivo
from app.infrastructure.models.agro_venta import AgroVentaLinea
from app.infrastructure.models.agro_vocabulario import TipoDimension

PERIODO = "2026-12"
CORTE = date(2026, 12, 16)


def _dim(sesion, tipo: TipoDimension, clave: str, nombre: str) -> AgroDimension:
    miembro = AgroDimension(tipo=tipo.value, clave=clave, nombre=nombre)
    sesion.add(miembro)
    sesion.flush()
    return miembro


def _escenario(sesion) -> dict[str, AgroDimension]:
    """Dos centros, tres tipos de ítem y cuatro vendedores con nombres reales."""
    periodo = obtener_o_crear_periodo(sesion, PERIODO)
    d = {
        "planta": _dim(
            sesion, TipoDimension.CENTRO_OPERACION, "301", "AGROPECUARIA SANTACRUZ LTDA"
        ),
        "monteria": _dim(
            sesion, TipoDimension.CENTRO_OPERACION, "302", "DISTRIBUCION SANTACRUZ MONTERIA"
        ),
        "bienes": _dim(sesion, TipoDimension.TIPO_ITEM, "0001", "BIENES"),
        "servicios": _dim(sesion, TipoDimension.TIPO_ITEM, "0002", "SERVICIOS"),
        "sin_clasificar": _dim(sesion, TipoDimension.TIPO_ITEM, "SIN_DATO", "SIN CLASIFICAR"),
        "sierra": _dim(sesion, TipoDimension.VENDEDOR, "72004911", "SIERRA GONZALEZ JUAN FERNANDO"),
        "agro": _dim(sesion, TipoDimension.VENDEDOR, "830505537", "AGROPECUARIA SANTACRUZ LTDA"),
        "belkys": _dim(
            sesion, TipoDimension.VENDEDOR, "1129536792", "BURGOS BORRERO BELKYS DAYANA"
        ),
        "leon": _dim(sesion, TipoDimension.VENDEDOR, "1", "GUTIERREZ BOLIVAR LEON FELIPE"),
    }
    for tipo in (
        TipoDimension.ESPECIE,
        TipoDimension.TIPO_COMERCIAL,
        TipoDimension.GRUPO,
        TipoDimension.CLIENTE,
        TipoDimension.ITEM,
    ):
        d[tipo.value] = _dim(sesion, tipo, tipo.value.upper(), tipo.value.upper())

    def venta(centro: str, tipo_item: str, vendedor: str, dia: int, valor: str) -> None:
        sesion.add(
            AgroVentaLinea(
                periodo_id=periodo.id,
                fecha=date(2026, 12, dia),
                centro_id=d[centro].id,
                tipo_item_id=d[tipo_item].id,
                especie_id=d["especie"].id,
                tipo_comercial_id=d["tipo_comercial"].id,
                grupo_id=d["grupo"].id,
                vendedor_id=d[vendedor].id,
                cliente_id=d["cliente"].id,
                item_id=d["item"].id,
                valor_bruto=Decimal(valor),
                descuentos=Decimal("0"),
                valor_subtotal=Decimal(valor),
                total_neto=Decimal(valor),
                total_costo=None,
                utilidad_bruta=None,
                kilos_total=Decimal("1"),
                cantidad_inv=Decimal("1"),
                lineas_facturadas=1,
            )
        )

    # Planta, bienes: León (gerencia) 3 000, Sierra (especiales) 1 200, Agropecuaria y
    # Belkys (oficina) 100 + 60. Servicios de Planta de cualquier vendedor: 500 + 700.
    venta("planta", "bienes", "leon", 1, "3000")
    venta("planta", "bienes", "sierra", 1, "1200")
    venta("planta", "bienes", "agro", 2, "100")
    venta("planta", "bienes", "belkys", 2, "60")
    venta("planta", "servicios", "agro", 1, "500")
    venta("planta", "servicios", "sierra", 2, "700")
    # Sin tipo de ítem (una caja de cartón): cuenta como bien de su vendedor.
    venta("planta", "sin_clasificar", "leon", 2, "9")
    # Montería se lleva todo lo suyo, bienes y servicios, de cualquier vendedor.
    venta("monteria", "bienes", "leon", 1, "600")
    venta("monteria", "servicios", "agro", 1, "20")
    # Fuera del corte: no cuenta.
    venta("planta", "bienes", "leon", 20, "99999")

    sesion.add_all(
        [
            AgroCalendario(
                periodo_id=periodo.id,
                centro_id=d["planta"].id,
                dias_habiles=Decimal("22"),
                dias_trabajados=Decimal("11"),
            ),
            AgroCalendario(
                periodo_id=periodo.id,
                centro_id=d["monteria"].id,
                dias_habiles=Decimal("20"),
                dias_trabajados=Decimal("10"),
            ),
            AgroPptoMensualEjecutivo(
                periodo_id=periodo.id,
                gerencia_comercial=Decimal("7000"),
                oficina=Decimal("400"),
                servicios=Decimal("2400"),
                negocios_especiales=Decimal("4000"),
                monteria=Decimal("1500"),
            ),
        ]
    )
    sesion.flush()
    return d


def test_coincide_vendedor_por_palabras_sin_orden_ni_tildes() -> None:
    patrones = ({"JUAN", "SIERRA"}, {"BELKYS"})
    assert coincide_vendedor("SIERRA GONZALEZ JUAN FERNANDO", tuple(map(frozenset, patrones)))
    assert coincide_vendedor("Burgos Borrero Belkys Dayana", tuple(map(frozenset, patrones)))
    assert not coincide_vendedor("SIERRA PEREZ ANA", tuple(map(frozenset, patrones)))
    assert not coincide_vendedor(None, tuple(map(frozenset, patrones)))


def test_cumplimiento_lineas_clasifica_venta_y_proyecta_por_centro(sesion) -> None:
    _escenario(sesion)

    salida = AgroLineasNegocioService(sesion).cumplimiento(PERIODO, CORTE)
    por_clave = {linea.clave: linea for linea in salida.lineas}

    assert [linea.clave for linea in salida.lineas] == [
        "gerencia_comercial",
        "oficina",
        "distribucion",
        "servicios",
        "gran_total",
        "negocios_especiales",
        "total_planta",
        "monteria",
        "gran_total_compania",
    ]
    assert salida.dias_habiles == Decimal("22")
    assert salida.dias_trabajados == Decimal("11")
    assert salida.ideal == Decimal("0.5000")
    assert salida.dias_habiles_monteria == Decimal("20")

    gerencia = por_clave["gerencia_comercial"]
    assert gerencia.venta == Decimal("3009.00")
    assert gerencia.presupuesto == Decimal("7000.00")
    assert gerencia.cumplimiento == Decimal("0.4299")
    # 3009 / 11 × 22 = 6018 → 86 % del presupuesto: en riesgo.
    assert gerencia.proyeccion == Decimal("6018.00")
    assert gerencia.proyeccion_porcentaje == Decimal("0.8597")
    assert gerencia.estado == "en_riesgo"
    assert gerencia.enlace == "/agro?por=vendedor"

    assert por_clave["oficina"].venta == Decimal("160.00")
    assert por_clave["oficina"].estado == "en_riesgo"  # 320 / 400 = 80 %
    assert por_clave["servicios"].venta == Decimal("1200.00")
    assert por_clave["servicios"].estado == "en_meta"  # 2400 / 2400
    assert por_clave["negocios_especiales"].venta == Decimal("1200.00")
    assert por_clave["negocios_especiales"].estado == "atrasado"  # 2400 / 4000 = 60 %

    # Montería: 620 con su propio calendario (10 de 20 días) → 1240 / 1500 = 82,7 %.
    monteria = por_clave["monteria"]
    assert monteria.venta == Decimal("620.00")
    assert monteria.proyeccion == Decimal("1240.00")
    assert monteria.proyeccion_porcentaje == Decimal("0.8267")

    # Los totales suman componentes, incluida la proyección.
    distribucion = por_clave["distribucion"]
    assert distribucion.es_total is True
    assert distribucion.presupuesto == Decimal("7400.00")
    assert distribucion.venta == Decimal("3169.00")
    assert distribucion.proyeccion == Decimal("6338.00")
    assert por_clave["gran_total"].venta == Decimal("4369.00")
    assert por_clave["total_planta"].venta == Decimal("5569.00")
    compania = por_clave["gran_total_compania"]
    assert compania.presupuesto == Decimal("15300.00")
    # Toda la venta del corte cae en una línea: la compañía es la venta acumulada.
    assert compania.venta == Decimal("6189.00")
    assert compania.proyeccion == Decimal("12378.00")
    assert compania.cumplimiento == Decimal("0.4045")


def test_cumplimiento_lineas_sin_presupuesto_ni_calendario(sesion) -> None:
    periodo = obtener_o_crear_periodo(sesion, PERIODO)
    assert periodo.id is not None

    salida = AgroLineasNegocioService(sesion).cumplimiento(PERIODO, CORTE)

    assert salida.dias_habiles is None
    assert all(linea.estado == "sin_presupuesto" for linea in salida.lineas)
    assert all(linea.proyeccion is None for linea in salida.lineas)
    assert all(linea.venta == Decimal("0.00") for linea in salida.lineas)


def test_api_cumplimiento_lineas_y_exportacion(cliente_http, admin, sesion) -> None:
    _escenario(sesion)
    sesion.commit()

    respuesta = cliente_http.get(
        "/api/v1/agro/cumplimiento-lineas",
        params={"periodo": PERIODO, "hasta": CORTE.isoformat()},
        headers=admin,
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert cuerpo["periodo"] == PERIODO
    assert cuerpo["umbral_meta"] == "0.95"
    assert cuerpo["lineas"][-1]["clave"] == "gran_total_compania"
    assert cuerpo["lineas"][-1]["venta"] == "6189.00"

    excel = cliente_http.get(
        "/api/v1/agro/exportar/cumplimiento-lineas",
        params={"periodo": PERIODO, "hasta": CORTE.isoformat()},
        headers=admin,
    )
    assert excel.status_code == 200, excel.text
    assert excel.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "cumplimiento-lineas" in excel.headers["content-disposition"]


def test_presupuesto_ejecutivo_guarda_monteria_y_la_suma(cliente_http, admin, sesion) -> None:
    respuesta = cliente_http.put(
        "/api/v1/agro/presupuesto-mensual/ejecutivo",
        params={"periodo": PERIODO},
        json={
            "gerencia_comercial": "100",
            "oficina": "50",
            "servicios": "30",
            "negocios_especiales": "20",
            "monteria": "10",
        },
        headers=admin,
    )
    assert respuesta.status_code == 200, respuesta.text
    cuerpo = respuesta.json()
    assert Decimal(cuerpo["monteria"]) == Decimal("10")
    assert Decimal(cuerpo["total_planta"]) == Decimal("200")
    assert Decimal(cuerpo["gran_total_compania"]) == Decimal("210")
    assert Decimal(cuerpo["total_ppto_anual"]) == Decimal("210")
